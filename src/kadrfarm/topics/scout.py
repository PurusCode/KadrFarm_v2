from __future__ import annotations

import logging
import re

from ..history.db import HistoryDB

log = logging.getLogger(__name__)

YT_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

# Регионы для mostPopular.
DEFAULT_REGIONS = ("US", "GB", "DE", "FR", "ES", "JP", "KR", "IN", "BR", "RU")

# Образовательные/объясняющие категории:
# 27 Education, 28 Science & Technology, 26 Howto & Style
DEFAULT_CATEGORIES = (27, 28, 26)

_BAD_TITLE_PATTERNS = [
    r"#shorts?\b", r"\bshorts?\b",
    r"\bstream\b", r"\bvod\b", r"\bстрим\b",
    r"\blet'?s\s+play\b", r"\bgameplay\b", r"\bпрохождени",
    r"\bofficial\s+video\b", r"\blyrics?\b",
    r"\breaction\b", r"\bреакция\b",
    r"\bprank\b", r"\bпранк\b",
    r"\btrailer\w*", r"\bтрейлер\w*", r"\bteaser\w*",
    r"\bbande[-\s]?annonce\b", r"\banuncio\b",
    r"\b予告\b", r"\b예고편\b",
    r"\bmusic\s+video\b", r"\bofficial\s+mv\b", r"\bofficial\s+music\b",
    r"\bvideo\s+oficial\b", r"\bклип\b",
    r"[!?]{3,}",
    r"\bepisode\s+\d+\b", r"\bpart\s+\d+\b",
]
_BAD_TITLE_RX = re.compile("|".join(_BAD_TITLE_PATTERNS), re.IGNORECASE)


def parse_iso_duration(iso: str) -> int:
    if not iso:
        return 0
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso)
    if not m:
        return 0
    h = int(m.group(1) or 0); mi = int(m.group(2) or 0); s = int(m.group(3) or 0)
    return h * 3600 + mi * 60 + s


def _extract_api_key(env_key: str) -> str:
    if not env_key:
        raise SystemExit(
            "YOUTUBE_API_KEY не задан. Добавь в .env:\n  YOUTUBE_API_KEY=AIza..."
        )
    return env_key


def _query_most_popular(
    api_key: str, region: str, category_id: int, max_results: int = 50
) -> list[dict]:
    import httpx
    params = {
        "part": "snippet,statistics,contentDetails,status",
        "chart": "mostPopular",
        "regionCode": region,
        "videoCategoryId": category_id,
        "maxResults": max_results,
        "key": api_key,
    }
    r = httpx.get(YT_VIDEOS_URL, params=params, timeout=30.0)
    if r.status_code == 404:
        log.warning(
            "region=%s category=%s: no chart (404) — skip",
            region, category_id,
        )
        return []
    if r.status_code == 403:
        try:
            err = r.json().get("error", {})
            reason = err.get("errors", [{}])[0].get("reason", "?")
            msg = err.get("message", r.text[:300])
        except Exception:
            reason, msg = "?", r.text[:300]
        raise RuntimeError(f"YouTube API 403 (reason={reason}): {msg}")
    r.raise_for_status()
    return r.json().get("items", []) or []


def _is_suitable(
    item: dict, *, min_duration: int, max_duration: int
) -> tuple[bool, str]:
    snippet = item.get("snippet") or {}
    content = item.get("contentDetails") or {}
    status = item.get("status") or {}
    title = snippet.get("title") or ""
    duration = parse_iso_duration(content.get("duration", ""))

    if snippet.get("liveBroadcastContent") in ("live", "upcoming"):
        return False, "live"
    if status.get("embeddable") is False:
        return False, "non-embeddable"
    if duration <= 0:
        return False, "no-duration"
    if duration < min_duration:
        return False, f"too-short ({duration}s)"
    if duration > max_duration:
        return False, f"too-long ({duration}s)"
    if _BAD_TITLE_RX.search(title):
        return False, "bad-title-marker"
    return True, ""


def scout_into_db(
    db: HistoryDB,
    *,
    api_key: str,
    regions: tuple[str, ...] = DEFAULT_REGIONS,
    categories: tuple[int, ...] = DEFAULT_CATEGORIES,
    min_duration: int = 180,
    max_duration: int = 1200,
    max_results: int = 50,
    dry_run: bool = False,
) -> dict[str, int]:
    stats = {
        "requests": 0,
        "fetched": 0,
        "unique": 0,
        "added_new": 0,
        "updated_existing": 0,
        "skipped": 0,
    }
    seen_ids: set[str] = set()
    all_items: list[dict] = []

    _errors: list[str] = []
    for region in regions:
        for cat in categories:
            log.info("mostPopular region=%s category=%s", region, cat)
            try:
                items = _query_most_popular(api_key, region, cat, max_results)
            except Exception as exc:
                _errors.append(f"{region}/{cat}: {exc}")
                log.warning("region=%s category=%s failed: %s — skip",
                            region, cat, exc)
                continue
            stats["requests"] += 1
            stats["fetched"] += len(items)
            for item in items:
                vid = item.get("id") or ""
                if vid and vid not in seen_ids:
                    seen_ids.add(vid)
                    all_items.append(item)

    if stats["requests"] == 0 and _errors:
        raise RuntimeError(
            f"YouTube API: все {len(_errors)} запросов упали. "
            f"Первые ошибки: {_errors[:3]}"
        )
    
    stats["unique"] = len(seen_ids)

    for item in all_items:
        vid = item.get("id") or ""
        if not vid:
            continue

        ok, why = _is_suitable(item, min_duration=min_duration, max_duration=max_duration)
        if not ok:
            stats["skipped"] += 1
            log.debug("skip %s: %s — %r",
                      vid, why, (item.get("snippet") or {}).get("title"))
            continue

        snippet = item.get("snippet") or {}
        stats_v = item.get("statistics") or {}
        content = item.get("contentDetails") or {}
        title = snippet.get("title") or ""
        channel = snippet.get("channelTitle") or ""
        views = int(stats_v.get("viewCount") or 0) or None
        duration_sec = parse_iso_duration(content.get("duration", ""))
        published = snippet.get("publishedAt")
        description = (snippet.get("description") or "")[:2000]
        url = f"https://www.youtube.com/watch?v={vid}"

        existing = db.get_video(vid)
        if existing:
            stats["updated_existing"] += 1
            if dry_run:
                log.info("[DRY] update %s — %r", vid, title)
                continue
            db.upsert_video(
                video_id=vid, title=existing["title"], channel=channel, views=views,
                duration_sec=duration_sec, published_at=published,
                category=str(snippet.get("categoryId") or ""),
                description=description, url=url, status=existing["status"],
            )
        else:
            stats["added_new"] += 1
            if dry_run:
                log.info("[DRY] add %s — %r (views=%s, dur=%ss, cat=%s)",
                         vid, title, views, duration_sec,
                         snippet.get("categoryId") or "?")
                continue
            db.upsert_video(
                video_id=vid, title=title, channel=channel, views=views,
                duration_sec=duration_sec, published_at=published,
                category=str(snippet.get("categoryId") or ""),
                description=description, url=url, status="pending",
            )

    return stats


def require_api_key() -> str:
    from ..config import get_settings
    s = get_settings()
    return _extract_api_key(getattr(s, "youtube_api_key", "") or "")