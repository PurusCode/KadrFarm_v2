import logging
import subprocess
from pathlib import Path
from ..config import Settings

log = logging.getLogger(__name__)


def _ffmpeg(settings: Settings, args: list[str]) -> None:
    cmd = [settings.ffmpeg_path, "-y"] + args
    log.info("ffmpeg: %s", " ".join(cmd))
    subprocess.run(cmd, check=True)


def concat_scenes(scene_mp4s: list[Path], out_mp4: Path) -> Path:
    list_file = out_mp4.parent / "concat.txt"
    list_file.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in scene_mp4s), encoding="utf-8")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    from ..config import get_settings
    s = get_settings()
    subprocess.run([s.ffmpeg_path, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out_mp4)], check=True)
    return out_mp4


def pad_wav_to_duration(wav_in: Path, duration_ms: int, wav_out: Path, settings: Settings) -> Path:
    wav_out.parent.mkdir(parents=True, exist_ok=True)
    target_s = max(0.05, duration_ms / 1000.0)
    _ffmpeg(settings, ["-i", str(wav_in), "-af", f"apad=whole_dur={target_s:.3f}",
                       "-c:a", "pcm_s16le", "-ar", "24000", "-ac", "1", str(wav_out)])
    return wav_out


def mux_audio(video_mp4: Path, voice_wav: Path, out_mp4: Path, settings: Settings) -> Path:
    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")
    if tmp_mp4.exists():
        try:
            tmp_mp4.unlink()
        except OSError:
            pass
    _ffmpeg(settings, ["-i", str(video_mp4), "-i", str(voice_wav),
                       "-c:v", "copy",
                       "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                       "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
                       "-map", "0:v:0", "-map", "1:a:0", "-shortest", str(tmp_mp4)])
    if not tmp_mp4.is_file():
        raise RuntimeError(f"ffmpeg mux produced no output at {tmp_mp4}")
    try:
        tmp_mp4.replace(out_mp4)
    except PermissionError as exc:
        raise RuntimeError(f"Не могу перезаписать {out_mp4} — файл открыт в плеере. Закрой его. Временный файл: {tmp_mp4}") from exc
    return out_mp4