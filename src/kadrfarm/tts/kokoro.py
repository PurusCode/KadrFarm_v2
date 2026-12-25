import logging
import os
import shutil
from pathlib import Path
from ..config import Settings

log = logging.getLogger(__name__)


class KokoroTTS:
    """Адаптер к Kokoro-ru v2 (голос Dima), бэкенд из kokoro_engine.py."""

    def __init__(self, settings: Settings):
        self.s = settings

    def synthesize(self, text: str, out_wav: Path) -> Path:
        from .kokoro_engine import synthesize_kokoro
        from .text_normalization import normalize_for_speech

        out_wav = Path(out_wav)
        out_wav.parent.mkdir(parents=True, exist_ok=True)

        # KOKORO_THREADS читается из os.environ внутри kokoro_engine — прокидываем
        os.environ["KOKORO_THREADS"] = str(self.s.kokoro_threads)

        normalized = normalize_for_speech(text)
        if not normalized:
            raise ValueError(f"Empty text after normalization: {text!r}")

        # Рабочая подпапка на каждый WAV — даёт независимый кэш на каждый шот
        work_dir = out_wav.parent / f".kokoro_work_{out_wav.stem}"
        work_dir.mkdir(parents=True, exist_ok=True)

        prepared = [
            ("block_1", {"heading": ""}, text, normalized),
        ]

        manifest = synthesize_kokoro(
            self.s, prepared, work_dir, float(self.s.tts_speed)
        )
        if manifest.get("status") != "complete":
            raise RuntimeError(
                f"Kokoro synthesis failed: {manifest.get('error', 'unknown error')}"
            )

        row = manifest["blocks"][0]
        generated = work_dir / row["file"]
        if not generated.is_file():
            raise RuntimeError(f"Kokoro produced no WAV at {generated}")

        shutil.copy2(generated, out_wav)
        log.info(
            "Kokoro: %r -> %s (%.2fs, RTF %.3f)",
            text[:60], out_wav,
            float(row["duration_seconds"]),
            float(row.get("real_time_factor", 0.0)),
        )
        return out_wav