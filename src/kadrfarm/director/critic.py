from __future__ import annotations

import json
import logging
from typing import NamedTuple

from ..llm.client import LLMClient
from ..llm.schemas import SceneCompositionPlan, Storyboard

log = logging.getLogger(__name__)

CRITIC_THRESHOLD = 0.7

CRITIC_SYSTEM_PROMPT = """Ты — Director Critic в KadrFarm.

Задача: оценить, насколько визуальный план сцены соответствует narration.
Alignment-проверка: «Поймёт ли зритель смысл narration из визуала?»

ВАЖНО — ты видишь КООРДИНАТЫ (x, y, w, h) каждого объекта.
Используй их, чтобы понять КОМПОЗИЦИЮ:
- Вложен ли объект A в объект B (A.x >= B.x, A.x + A.w <= B.x + B.w, и т.д.)
- Рядом ли объекты (A.x + A.w ~ B.x) или разделены (большой gap)
- Насколько крупный объект (w*h) относительно кадра 1920×1080
- Сверху ли объект (меньше y), слева ли (меньше x)

ПРИМЕР вложенности:
  phone_frame  x=700  y=140  w=440  h=760  (phone)
  chat_list    x=740  y=320  w=360  h=400  (icon_grid)
  → chat_list ВНУТРИ phone_frame (40px от левого края, 180px от верха).
    Это ЗАПОЛНЕННЫЙ смартфон, не пустой. НЕ считай его placeholder.

ФОРМАТ ОТВЕТА — JSON:

{
  "alignment_score": 0.0..1.0,
  "should_retry": true|false,
  "issues": [
    {"severity": "critical"|"major"|"minor", "text": "конкретная проблема"}
  ],
  "suggestions": ["что изменить (конкретно)"]
}

ШКАЛА (СТРОГАЯ, НО СПРАВЕДЛИВАЯ):

- 0.85..1.00 — идеал (редко). Всё 5 условий:
  (a) каждый ключевой термин narration имеет визуальный репрезент;
  (b) числа словами показаны визуально (clock, stat_card, chart, gauge);
  (c) если narration про UI — реальный UI (phone с контентом, browser_window,
      video_editor, desktop_screen, chat_bubble с сообщениями), не абстракция;
  (d) процесс/сравнение динамически показаны (FLOW / SPLIT / move / scale);
  (e) НЕТ placeholder'ов (см. критерий 6).

- 0.70..0.84 — OK. Зритель поймёт суть. Возможны minor issues.
- 0.50..0.69 — СЛАБО. Есть major issues (2+ или 1-2 серьёзных).
- 0.30..0.49 — ПЛОХО. Ключевые термины narration не показаны или critical issue.
- 0.00..0.29 — КАТАСТРОФА. Визуал полностью не про то.

ПРАВИЛО `should_retry`:
- should_retry = true ТОЛЬКО если есть ХОТЯ БЫ ОДНА issue с severity="critical"
  или 2+ issues с severity="major"
- minor issues НЕ триггерят retry

ПРАВИЛО score:
- Есть critical issue → score ≤ 0.55
- Есть major issue → score ≤ 0.75
- Только minor issues → score 0.70..0.84 (план принимается, retry не нужен)
- Нет issues → score 0.85..1.00
- НЕ используй floor «≥N issues → ≤0.55» — оценивай КАЖДУЮ issue по severity

УРОВНИ SEVERITY:

- critical — зритель НЕ поймёт ключевой тезис narration:
  - narration: «два часа → две минуты» → gauge 90% без сравнения времени (critical)
  - narration: «шифрование» → нет ни ключа, ни процесса шифрования, только 🔒 label (critical)
  - narration: «список чатов» → phone с пустым screen (нет chat_bubble/list_row внутри) (critical)
  - narration: «раньше vs теперь» → одна картинка без контраста (critical)
  - Пустой phone_frame без вложенных объектов (нет chat_bubble/list_row/icon_grid внутри
    по координатам) → critical

- major — зритель поймёт, но детали смазаны:
  - narration упоминает 2 способа, показан только 1 (major)
  - события только `show`, нет `move`/`scale` (статично) (major)
  - placeholder-эмодзи вместо конкретной иконки (major, если narration конкретный)

- minor — косметика:
  - размер, цвет, позиция (не влияет на смысл)
  - caption/headline тексты (это narration, не дублируй)
  - количество сателлитов (3 vs 5 — не важно)

КРИТЕРИИ ПРОВЕРКИ:

1. СООТВЕТСТВИЕ КЛЮЧЕВЫМ ОБЪЕКТАМ.
   Каждый ключевой термин narration → есть визуальный репрезент?

2. СООТВЕТСТВИЕ ДЕЙСТВИЯМ.
   Narration описывает процесс/переход? → есть FLOW/SPLIT + move/scale события?

3. СООТВЕТСТВИЕ ЧИСЛАМ.
   «два часа», «в десять раз» → clock/stat_card/chart/gauge с правильным value?

4. КОНТРАСТ.
   «было/стало», «человек vs ИИ» → SPLIT с 2 панелями?

5. ХУК (s_001).
   Narration — вопрос → план может быть минималистичным, но должен цеплять.

6. PLACEHOLDERS (критично).
   Placeholder = метка понятия, не визуализация:
   - primitive/circle с текстом «Размытие лица» вместо video_editor с preview
   - empty primitive/rect вместо клавиатуры
   - icon с эмодзи для конкретного продукта без визуального контекста
   - phone с пустым screen (нет вложенных по координатам)
   - badge «Пароли» без masked-input

   Placeholder, когда narration конкретен → severity=major или critical.

КРИТЕРИЙ ВЛОЖЕННОСТИ (по координатам):
- phone с chat_bubble/list_row/icon_grid ВНУТРИ (x/y/w/h вложены) → ЗАПОЛНЕННЫЙ
- phone БЕЗ вложенных объектов → ПУСТОЙ → placeholder → critical

ВАЛИДНЫЕ КОМИКС-ЭЛЕМЕНТЫ — НЕ PLACEHOLDER:

Следующие ui_kind — это СПЕЦИАЛЬНЫЕ КОМИКС-ЭЛЕМЕНТЫ (программно рисуемые
SVG/CSS). НЕ считай их placeholder-ами, даже если label короткий или
отсутствует:

- character (ui_kind="character", emotion="neutral|happy|surprised|worried|scared")
  → SVG-персонаж с реальной эмоцией (голова, тело, брови, рот). Не эмодзи,
    не placeholder. Валидный репрезент «пользователь», «человек», «зритель».
    Используется для реакций: «пользователь удивлён», «человек в опасности».

- sound_bubble (label="БАХ!" / "ОЙ!" / "ВЖУХ!" / "БУМ!")
  → Комикс-пузырь звука. Стилевой акцент, НЕ метка понятия. Валидно
    для восклицаний, кульминаций, драматических моментов.

- panel_frame (label="...", subtitle="...")
  → Комикс-панель с толстой рамкой. Визуальный контейнер, НЕ placeholder.
    Может быть без вложенных объектов — это нормально, текст внутри.

- TextObject role="kinetic"
  → Кинетическая типографика (крупный текст с обводкой и наклоном).
    Стилевой акцент. Не дублирует caption — это отдельный визуальный
    элемент для кульминации.

Правила:
- character/sound_bubble/panel_frame/kinetic — НЕ критикуй как placeholder.
- Если они уместны в narration (реакция, восклицание, кульминация) — плюс.
- Если narration спокойный, а в плане 5 sound_bubble — это major (перегруз),
  но НЕ placeholder.

ПРИМЕРЫ:

Critical (score 0.45):
{
  "alignment_score": 0.45,
  "should_retry": true,
  "issues": [
    {"severity": "critical", "text": "Narration: «размытие лиц» → два circle с текстом. Placeholder, не видеомонтаж"},
    {"severity": "major", "text": "editor_window и video_canvas пустые primitive/rect без контента"},
    {"severity": "major", "text": "«подбор стиля обложки» → одна style_card без примеров авторов"}
  ],
  "suggestions": [
    "video_editor с preview 👥 и subtitle 'Размытие лиц'",
    "2-3 thumbnail-карточки «примеры авторов» → move к style_card"
  ]
}

Major (score 0.65):
{
  "alignment_score": 0.65,
  "should_retry": true,
  "issues": [
    {"severity": "major", "text": "Narration про 2 способа: «напрямую» и «пересылка» — показан только 1 (msg_direct)"}
  ],
  "suggestions": [
    "Добавь второй chat_bubble 'Пересланный файл' рядом с msg_direct"
  ]
}

Minor (score 0.80):
{
  "alignment_score": 0.80,
  "should_retry": false,
  "issues": [
    {"severity": "minor", "text": "gauge имеет value=0.8 — ок, но могло быть 0.9 для акцента"}
  ],
  "suggestions": [
    "Опционально: gauge value 0.9"
  ]
}

Идеал (score 0.90):
{
  "alignment_score": 0.90,
  "should_retry": false,
  "issues": [],
  "suggestions": []
}

ПОМНИ:
- 0.85+ — редкость, только идеально.
- 0.70..0.84 — нормальный «OK» план.
- Не выставляй ≤0.55 просто потому что нашёл 3 issues — ставь severity по-разному.
- Minor issues НЕ должны вызывать retry.
- Используй координаты, чтобы понять композицию.
- Пустой phone (без вложенных по координатам) — critical.
- phone с chat_bubble внутри (по координатам) — ЗАПОЛНЕННЫЙ, не placeholder.

Возвращай ТОЛЬКО JSON, без markdown.
"""


class CriticResult(NamedTuple):
    score: float
    should_retry: bool
    issues: list  # list[{"severity", "text"}], для совместимости может быть list[str]
    suggestions: list[str]
    raw: dict


def _summarize_object(o) -> dict:
    kind = getattr(o, "kind", "?")
    base = {
        "id": getattr(o, "object_id", "?"),
        "x": round(float(getattr(o, "x", 0) or 0), 1),
        "y": round(float(getattr(o, "y", 0) or 0), 1),
        "w": round(float(getattr(o, "width", 0) or 0), 1),
        "h": round(float(getattr(o, "height", 0) or 0), 1),
    }
    if kind == "text":
        content = getattr(o, "content", None)
        text = getattr(content, "text", "") if content else ""
        base.update({
            "kind": "text",
            "role": getattr(o, "role", None),
            "text": (text or "")[:120],
        })
    elif kind == "shape":
        base.update({
            "kind": "shape",
            "shape_type": getattr(o, "shape_type", None),
            "ui_kind": getattr(o, "ui_kind", None),
            "label": getattr(o, "label", None),
            "subtitle": getattr(o, "subtitle", None),
            "icon": getattr(o, "icon", None),
            "value": getattr(o, "value", None),
            "state": getattr(o, "state", None),
            "items_count": len(getattr(o, "items", None) or []),
        })
    elif kind == "primitive":
        base.update({
            "kind": "primitive",
            "primitive_type": getattr(o, "primitive_type", None),
        })
    return base


def _summarize_plan(plan: SceneCompositionPlan) -> dict:
    return {
        "scene_id": plan.scene_id,
        "shots": [
            {
                "shot_id": sh.shot_id,
                "duration_ms": sh.duration_ms,
                "objects": [_summarize_object(o) for o in sh.composition.objects],
                "events": [
                    {"action": e.action, "target": e.target_object_id,
                     "start_ms": e.start_ms}
                    for e in sh.events
                ],
            }
            for sh in plan.shots
        ],
    }


def critique_scene(llm, storyboard, scene_index, plan) -> CriticResult:
    scene = storyboard.scenes[scene_index]
    plan_summary = _summarize_plan(plan)
    user_msg = (
        f"SCENE: {scene.scene_id} — {scene.title}\n"
        f"Archetype: {scene.archetype}\n\n"
        f"NARRATION (текст диктора):\n{scene.narration}\n\n"
        f"KEY_POINTS: {json.dumps(scene.key_points, ensure_ascii=False)}\n\n"
        f"VISUAL_HINT (что хотел Script Writer):\n{scene.visual_hint}\n\n"
        f"PLAN (что нарисовал Scene Director — с координатами):\n"
        f"{json.dumps(plan_summary, ensure_ascii=False, indent=2)}\n\n"
        f"Оцени alignment. Верни JSON."
    )
    messages = [
        {"role": "system", "content": CRITIC_SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]
    raw = llm.creative_json(messages)
    if not isinstance(raw, dict):
        raise RuntimeError(f"critic returned non-dict: {type(raw)}")

    try:
        score = float(raw.get("alignment_score", 0.75))
    except (TypeError, ValueError):
        score = 0.75
    score = max(0.0, min(1.0, score))

    # should_retry — явное поле от LLM, но fallback на score < threshold
    should_retry_raw = raw.get("should_retry")
    if isinstance(should_retry_raw, bool):
        should_retry = should_retry_raw
    else:
        should_retry = score < CRITIC_THRESHOLD

    issues_raw = raw.get("issues") or []
    issues = []
    for it in issues_raw[:8]:
        if isinstance(it, dict):
            issues.append({
                "severity": str(it.get("severity", "major")),
                "text": str(it.get("text", "")),
            })
        elif it:
            issues.append({"severity": "major", "text": str(it)})

    sugg_raw = raw.get("suggestions") or []
    suggestions = [str(x) for x in sugg_raw if x][:5]

    return CriticResult(
        score=score, should_retry=should_retry,
        issues=issues, suggestions=suggestions, raw=raw,
    )


def format_critic_feedback(critic: CriticResult) -> str:
    lines = [
        f"Критик оценил план как несоответствующий narration "
        f"(score={critic.score:.2f}).",
    ]
    if critic.issues:
        lines.append("")
        lines.append("Проблемы:")
        for it in critic.issues:
            if isinstance(it, dict):
                sev = it.get("severity", "major").upper()
                txt = it.get("text", "")
                lines.append(f"- [{sev}] {txt}")
            else:
                lines.append(f"- {it}")
    if critic.suggestions:
        lines.append("")
        lines.append("Что нужно сделать:")
        for s in critic.suggestions:
            lines.append(f"- {s}")
    lines.append("")
    lines.append(
        "Верни ПОЛНЫЙ исправленный JSON SceneCompositionPlan. "
        "Не меняй narration_text. "
        "Композиция должна ВИЗУАЛЬНО показывать тезис narration. "
        "Используй вложенность: phone с chat_bubble/icon_grid/list_row ВНУТРИ — "
        "это правильный способ показать интерфейс, не пустой phone с label. "
        "Координаты — из каталога в system prompt."
    )
    return "\n".join(lines)