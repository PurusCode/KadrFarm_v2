from __future__ import annotations

import json
import logging

from ..history.db import HistoryDB
from ..llm.client import LLMClient

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """Ты — Topic Picker в конвейере KadrFarm.
Тебе дают список популярных видео YouTube (pending-кандидаты) и правила.
Выбери ОДНО видео, по которому мы можем сделать качественный
русскоязычный объясняющий ролик (explainer, 5–10 минут).

КРИТЕРИИ «ПОДХОДИТ»:
+ Тема объяснимая: явление, технология, событие, факт, «почему/как работает».
+ Есть что рассказать: можно сделать 4–10 смысловых сцен.
+ Есть факты: не «я купил», а «что это и как работает».
+ Тема актуальна для русскоязычного зрителя (или мировой тренд, интересный и у нас).
+ Есть «новый угол»: что мы можем добавить к оригиналу — свой взгляд,
  свои примеры, свои акценты. Мы НЕ пересказываем оригинал.

КРИТЕРИИ «НЕ ПОДХОДИТ» (отклоняй и объясняй почему):
- Обзоры личных покупок («я купил X, вот мои впечатления»).
- Рецепты, шоппинг-гайды, топ-5 товаров, «что купить».
- Трейлеры, спойлеры к фильмам, «что будет в новом сезоне».
- Влоги «мой день», «путешествие в …», «как я …».
- Личные реакции, драмы, скандалы.
- Игры-обзоры, летсплеи, «что нового в патче X» (если это не объяснение механики).
- Музыка, клипы, «официальное видео».
- Новости «политик X сказал Y» без объяснения сути.
- Контент на не-русском, но популярный — норм, если тема универсально объяснима
  (что такое X, как работает Y).

ПРИОРИТЕТ:
1. Свежие технологии, релизы, апдейты, которые можно объяснить «что нового
   и зачем это пользователю» — iOS 27.3, Android 16, ChatGPT, Windows 12,
   новый сервис/продукт.
2. Научные объяснения («почему небо голубое», «как работает X»).
3. Разборы явлений, трендов, «что такое …».

ФОРМАТ ОТВЕТА — строго JSON, без markdown:

{
  "chosen_video_id": "abc123",
  "topic_ru": "Заголовок ролика на русском (до 60 символов)",
  "angle_ru": "Один абзац: какой угол мы берём и чем он отличается от оригинала",
  "rationale": "Коротко (1–2 предложения): почему именно эта тема",
  "rejected": [
    {"video_id": "xyz", "reason": "обзор покупки — не объяснение"},
    {"video_id": "uvw", "reason": "трейлер фильма — не наша тема"}
  ]
}

В rejected — ТОЛЬКО те, кто ЯВНО НЕПРИГОДЕН (обзоры покупок,
рецепты, трейлеры, спойлеры, влоги, музыка, игры-прохождения,
«мой день», шоппинг-гайды, реакции, «канал закрывается»).

ЗАПРЕЩЕНО включать в rejected:
- другие видео про ту же тему (iOS 27.3, ChatGPT, Android 16 и т.п.),
  даже если они похожи на chosen_video_id — это КОНКУРЕНТЫ по теме,
  а не мусор. Они остаются в pending для следующих циклов.
- свежие технологии, релизы, апдейты, научпоп, объяснения —
  даже если они «не победили» сейчас. Они тоже остаются в pending.

Правило: rejected = «это видео никогда не пойдёт в дело». Если есть
хоть малейшее сомнение, что видео пригодится в будущем — НЕ включай
в rejected, оставь в pending.

Если сомневаешься — не указывай в rejected вообще.
"""


def _build_user_prompt(candidates: list[dict], history: list[dict]) -> str:
    lines = ["КАНДИДАТЫ (pending):", ""]
    for c in candidates:
        lines.append(
            f"- id={c['video_id']}  title={c['title']!r}  "
            f"channel={c.get('channel') or '?'}  "
            f"views={c.get('views') or '?'}  "
            f"dur={c.get('duration_sec') or '?'}s  "
            f"cat={c.get('category') or '?'}"
        )
    if history:
        lines.append("")
        lines.append("УЖЕ СДЕЛАНО (accepted) — НЕ ВЫБИРАТЬ похожие:")
        for h in history:
            lines.append(f"- {h['title']!r}")
    lines.append("")
    lines.append(f"Всего кандидатов: {len(candidates)}")
    lines.append("Выбери ОДНО видео и верни JSON.")
    return "\n".join(lines)


def pick_topic(
    llm: LLMClient,
    db: HistoryDB,
    *,
    max_candidates: int = 30,
    min_views: int = 0,
) -> dict | None:
    """LLM смотрит pending-кандидаты, выбирает одну тему, ставит статус picked.

    Возвращает dict выбранного видео (с полями picked_*), или None если
    нечего выбирать.
    """
    pending = db.list_videos(status="pending", limit=max_candidates)
    if min_views:
        pending = [p for p in pending if (p.get("views") or 0) >= min_views]
    if not pending:
        log.warning("нет pending-кандидатов")
        return None

    accepted = db.list_videos(status="accepted", limit=200)
    log.info("picker: %d pending, %d accepted в истории", len(pending), len(accepted))

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": _build_user_prompt(pending, accepted)},
    ]

    data = llm.creative_json(messages)
    if not isinstance(data, dict):
        raise RuntimeError(f"picker: unexpected response type {type(data)}")

    chosen_id = data.get("chosen_video_id")
    if not chosen_id:
        raise RuntimeError(f"picker: no chosen_video_id in response: {data}")

    # проверяем, что выбранное есть в pending
    pending_ids = {c["video_id"] for c in pending}
    if chosen_id not in pending_ids:
        raise RuntimeError(
            f"picker: chosen_video_id={chosen_id!r} not in pending set"
        )

    topic_ru = str(data.get("topic_ru") or "").strip()
    angle_ru = str(data.get("angle_ru") or "").strip()
    rationale = str(data.get("rationale") or "").strip()
    if not topic_ru:
        raise RuntimeError("picker: empty topic_ru")

    # отклонённые — помечаем rejected_filter
    rejected = data.get("rejected") or []
    for r in rejected:
        if not isinstance(r, dict):
            continue
        rid = r.get("video_id")
        reason = str(r.get("reason") or "")
        if rid and rid in pending_ids and rid != chosen_id:
            db.set_video_status(rid, "rejected_filter", notes=reason[:300])

    db.set_video_pick(chosen_id, topic_ru, angle_ru, rationale)

    # Возвращаем актуальную строку
    row = db.get_video(chosen_id) or {}
    return row