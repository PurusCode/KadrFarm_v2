import json
import logging
import subprocess
import wave as _wave
from pathlib import Path
from .config import Settings, get_settings
from .llm.client import LLMClient
from .llm.schemas import SceneCompositionPlan, Storyboard, TextObject
from .director.global_director import make_storyboard
from .director.scene_director import make_scene_plan, SceneDirectorError
from .tts.kokoro import KokoroTTS
from .render.hyperframes import HyperFramesRenderer
from .audio.mixer import concat_scenes, mux_audio, pad_wav_to_duration

log = logging.getLogger(__name__)


def _atomic_write_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _wav_duration_ms(path: Path) -> int:
    with _wave.open(str(path), "rb") as w:
        return int(round(w.getnframes() / w.getframerate() * 1000))


def _shot_narration(shot) -> str:
    if shot.narration_text and shot.narration_text.strip():
        return shot.narration_text.strip()
    captions = [o.content.text for o in shot.composition.objects
                if isinstance(o, TextObject) and o.role in ("caption", "badge") and o.content.text.strip()]
    if captions:
        return " ".join(captions).strip()
    texts = [o.content.text for o in shot.composition.objects
             if isinstance(o, TextObject) and o.role not in ("label", "headline", "title") and o.content.text.strip()]
    return " ".join(texts).strip() or shot.shot_id


class Pipeline:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.llm = LLMClient(self.s)
        self.tts = KokoroTTS(self.s)
        self.renderer = HyperFramesRenderer(self.s)

    def _critic_retries(self) -> int:
        """P1a: сколько retry при низком score Critic.
        Critic всегда через primary MWS (creative_json, no fallback).
        'secondary' — артефакт старой конфигурации → warning + primary.
        """
        provider = (self.s.director_critic_provider or "primary").strip().lower()
        if provider == "none":
            return 0
        if provider == "secondary":
            log.warning(
                "P1a: director_critic_provider='secondary' is deprecated — "
                "critic uses primary MWS only (creative_json). "
                "Treating as 'primary'. Set 'none' to disable."
            )
            return 1
        return 1  # primary (default)
    
    def run(self, topic: str, run_dir: Path, target_scenes: int | None = None,
            storyboard_path: Path | None = None, video_id: str | None = None) -> Path:
        import re as _re
        run_dir.mkdir(parents=True, exist_ok=True)
        state_path = run_dir / "run.json"

        # P0: записать run в БД истории (не критично — при ошибке продолжаем)
        run_id: int | None = None
        try:
            from .history.db import HistoryDB
            _db = HistoryDB(self.s.db_path)
            if state_path.exists():
                try:
                    _existing = json.loads(state_path.read_text(encoding="utf-8"))
                    run_id = _existing.get("run_id")
                except Exception:
                    run_id = None
            if run_id is None:
                run_id = _db.create_run(str(run_dir), video_id, topic or "")
        except Exception as _exc:
            log.warning("create_run failed: %s (continuing)", _exc)

        if video_id is None and storyboard_path:
            try:
                maybe = storyboard_path.parent.name
                if maybe and maybe != "scripts" and _re.fullmatch(r"[A-Za-z0-9_-]{11}", maybe):
                    video_id = maybe
            except Exception:
                pass

        if state_path.exists():
            state = json.loads(state_path.read_text(encoding="utf-8"))
            storyboard = Storyboard.model_validate(state["storyboard"])
            if video_id and "video_id" not in state:
                state["video_id"] = video_id
                _atomic_write_json(state_path, state)
        elif storyboard_path and storyboard_path.is_file():
            storyboard = Storyboard.model_validate(
                json.loads(storyboard_path.read_text(encoding="utf-8"))
            )
            state = {"storyboard": storyboard.model_dump(mode="json"), "scenes": {}}
            if video_id:
                state["video_id"] = video_id
            _atomic_write_json(state_path, state)
            log.info("storyboard loaded from %s", storyboard_path)
        else:
            storyboard = make_storyboard(self.llm, topic, target_scenes)
            state = {"storyboard": storyboard.model_dump(mode="json"), "scenes": {}}
            if video_id:
                state["video_id"] = video_id
            _atomic_write_json(state_path, state)
        if run_id is not None and "run_id" not in state:
            state["run_id"] = run_id
            _atomic_write_json(state_path, state)

        completed: list[SceneCompositionPlan] = []
        plans: list[SceneCompositionPlan] = []
        for idx, scene in enumerate(storyboard.scenes):
            if scene.scene_id in state["scenes"] and state["scenes"][scene.scene_id].get("status") == "ok":
                plan = SceneCompositionPlan.model_validate(state["scenes"][scene.scene_id]["plan"])
                plans.append(plan); completed.append(plan); continue
            try:
                plan = make_scene_plan(
                    self.llm, storyboard, idx, completed,
                    max_critic_retries=self._critic_retries(),
                    dump_dir=run_dir / "recovery" / "scene_director",
                )
            except SceneDirectorError as exc:
                state["scenes"][scene.scene_id] = {"status": "rejected", "error": str(exc)}
                _atomic_write_json(state_path, state)
                raise
            state["scenes"][scene.scene_id] = {"status": "ok", "plan": plan.model_dump(mode="json")}
            _atomic_write_json(state_path, state)
            plans.append(plan); completed.append(plan)

        scene_mp4s: list[Path] = []
        voice_parts: list[Path] = []
        frame_ms = 1000.0 / self.s.video_fps

        for plan in plans:
            sdir = run_dir / "scenes" / plan.scene_id
            sdir.mkdir(parents=True, exist_ok=True)
            wavs: list[Path] = []
            for shot in plan.shots:
                text = _shot_narration(shot)
                wav = sdir / f"{shot.shot_id}.wav"
                if not wav.exists():
                    self.tts.synthesize(text, wav)
                audio_ms = _wav_duration_ms(wav)
                raw_dur = audio_ms + 300
                new_duration = int(((raw_dur + frame_ms - 1) // frame_ms) * frame_ms)

                # === P0.1: rescale events + anchors под фактическую длительность ===
                old_duration = shot.duration_ms or 0
                if old_duration > 0 and new_duration > 0 and old_duration != new_duration:
                    ratio = new_duration / old_duration
                    n_ev = 0
                    for ev in shot.events:
                        ev.start_ms = int(ev.start_ms * ratio)
                        ev.duration_ms = max(50, int(ev.duration_ms * ratio))
                        if ev.start_ms + ev.duration_ms > new_duration:
                            ev.duration_ms = max(50, new_duration - ev.start_ms)
                        n_ev += 1
                    for anchor in shot.speech_anchors:
                        anchor.start_ms = int(anchor.start_ms * ratio)
                        anchor.end_ms = int(anchor.end_ms * ratio)
                    log.info(
                        "P0.1: shot %s rescale %d→%d ms (ratio %.2f), "
                        "%d events + %d anchors rescaled",
                        shot.shot_id, old_duration, new_duration, ratio,
                        n_ev, len(shot.speech_anchors),
                    )
                shot.duration_ms = new_duration

                padded = sdir / f"{shot.shot_id}_padded.wav"
                pad_wav_to_duration(wav, shot.duration_ms, padded, self.s)
                wavs.append(padded)

            # === P0.1: persist updated plan (actual durations + rescaled events) ===
            if plan.scene_id in state["scenes"]:
                state["scenes"][plan.scene_id]["plan"] = plan.model_dump(mode="json")
                _atomic_write_json(state_path, state)

            mp4 = self.renderer.render_scene(plan, sdir / "render")
            scene_mp4s.append(mp4)
            voice_parts.extend(wavs)

        silent_mp4 = run_dir / "silent.mp4"
        concat_scenes(scene_mp4s, silent_mp4)

        voice_list = run_dir / "voice_concat.txt"
        voice_list.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in voice_parts), encoding="utf-8")
        voice_wav = run_dir / "voice.wav"
        subprocess.run([self.s.ffmpeg_path, "-y", "-f", "concat", "-safe", "0",
                        "-i", str(voice_list), "-c:a", "pcm_s16le", str(voice_wav)], check=True)

        final_mp4 = run_dir / "final.mp4"
        mux_audio(silent_mp4, voice_wav, final_mp4, self.s)
        return final_mp4