from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULT_LANGUAGES = ("ru", "en", "de", "ja", "ko", "fr", "es", "it", "pt")


def fetch_transcript(
    video_id: str,
    *,
    languages: tuple[str, ...] = DEFAULT_LANGUAGES,
) -> dict:
    """Скачать субтитры YouTube через youtube-transcript-api 1.x.

    Порядок выбора:
    1. Ручные (is_generated=False) в порядке языков.
    2. Auto-generated (is_generated=True) в порядке языков.
    3. Первый попавшийся.
    """
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError as exc:
        raise RuntimeError(
            "youtube-transcript-api не установлен. "
            "Выполни: pip install youtube-transcript-api"
        ) from exc

    api = YouTubeTranscriptApi()
    try:
        transcript_list = list(api.list(video_id))
    except Exception as exc:
        raise RuntimeError(f"youtube-transcript-api list(): {exc}") from exc

    if not transcript_list:
        raise RuntimeError(f"Для {video_id} нет субтитров")

    chosen = None
    for lang in languages:
        for t in transcript_list:
            if t.language_code.split("-")[0].lower() == lang and not t.is_generated:
                chosen = t
                break
        if chosen:
            break
    if chosen is None:
        for lang in languages:
            for t in transcript_list:
                if t.language_code.split("-")[0].lower() == lang:
                    chosen = t
                    break
            if chosen:
                break
    if chosen is None:
        chosen = transcript_list[0]

    fetched = chosen.fetch()
    segments = [
        {"start": float(s.start), "duration": float(s.duration), "text": s.text}
        for s in fetched
    ]
    text = " ".join(s["text"] for s in segments).strip()
    return {
        "video_id": video_id,
        "language": chosen.language_code,
        "is_generated": chosen.is_generated,
        "segments": segments,
        "text": text,
        "total_chars": len(text),
    }


def save_transcript(transcript: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{transcript['video_id']}.json"
    path.write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_transcript(video_id: str, out_dir: Path) -> dict | None:
    path = out_dir / f"{video_id}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None