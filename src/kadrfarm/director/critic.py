from __future__ import annotations

import json
import logging
from typing import NamedTuple

from ..llm.client import LLMClient
from ..llm.schemas import SceneCompositionPlan, Storyboard
from ..render.hybrid_layers import empty_panel_frame_ids
from ..config import get_settings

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
  - narration спокойный, а в плане 5+ звуковых/взрывных элементов (перегруз) (major)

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

ВАЛИДНЫЕ КОМИКС-ЭЛЕМЕНТЫ — НЕ PLACEHOLDER (P1f + P1f2):

Следующие ui_kind — СПЕЦИАЛЬНЫЕ КОМИКС-ЭЛЕМЕНТЫ (программно рисуемые
SVG/CSS). НЕ считай их placeholder-ами, даже если label короткий или
отсутствует. Это стилевые акценты Comic Engine v1/v2 — их наличие в
плане это ПЛЮС для alignment, если они уместны в narration.

- character (ui_kind="character",
  emotion="neutral|happy|surprised|worried|scared|angry|thinking",
  pose="stand|pointing|hands_up|crossed|working")
  → SVG-персонаж (голова, тело, брови, рот, руки). 7 эмоций × 5 поз = 35
    комбинаций. НЕ эмодзи, НЕ placeholder. Валидный репрезент «пользователь»,
    «человек», «зритель». Используется для реакций и действий:
    - emotion=surprised → «удивлён»
    - pose=pointing → «указывает на проблему»
    - pose=working → «работает за ПК»
    - emotion=angry → «злится», emotion=thinking → «думает»

- speech_balloon (ui_kind="speech_balloon", label="Не могу помочь!")
  → Классический речевой пузырь с хвостом (кремовый фон #f2eadb, толстая
    чёрная рамка, треугольник-хвост внизу слева). Валидно когда персонаж
    говорит. Не placeholder. Используй для реплик персонажа.

- sfx_burst (ui_kind="sfx_burst", label="БАМ!" / "БУМ!" / "ВЖУХ!", color="#ff5f56")
  → Взрывная звезда (16 зубьев, радиальные лучи) + текст поверх с наклоном.
    Стилевой акцент. Мощнее sound_bubble. Для кульминаций и сильных звуков.

- narration_box (ui_kind="narration_box", label="...", subtitle="...")
  → Комикс-плашка диктора (comic caption box): кремовый прямоугольник с
    толстой рамкой и жёсткой тенью. Визуальный контейнер, не placeholder.
    Альтернатива TextObject role="caption" в editorial_tech_comic стиле.

- speed_lines (ui_kind="speed_lines", direction="horizontal|vertical|diagonal",
  color="#329cff" или "#050a15")
  → Параллельные штрихи движения (фон сцены). Стилевой элемент, не placeholder.
    Для динамичных моментов (whoosh, rush, motion).

- halftone_bg (ui_kind="halftone_bg", color="#329cff", value=0.3..1.0)
  → Точечный Ben-Day паттерн (фон сцены). Стилевой элемент, не placeholder.
    Для фактуры комиксной страницы.

- sound_bubble (ui_kind="sound_bubble", label="БАХ!" / "ОЙ!" / "ВЖУХ!")
  → Комикс-пузырь звука (органическая форма, наклон, жёсткая тень).
    Стилевой акцент. Младший брат sfx_burst.

- panel_frame (ui_kind="panel_frame", label="...", subtitle="...")
  → Комикс-панель с толстой рамкой (8px + тень 6px). Визуальный контейнер,
    НЕ placeholder. Может быть без вложенных объектов — это нормально,
    текст внутри. В bg-layer (дети сверху).

- TextObject role="kinetic"
  → Кинетическая типографика: жирный текст с толстой чёрной обводкой
    (-webkit-text-stroke 6px), uppercase, наклон -3deg, default color
    #ffdd55. Стилевой акцент. Не дублирует caption — отдельный визуальный
    элемент для кульминации.

Правила:
- character / speech_balloon / sfx_burst / narration_box / speed_lines /
  halftone_bg / sound_bubble / panel_frame / kinetic — НЕ критикуй как
  placeholder. Это стилевые акценты Comic Engine.
- Если они уместны в narration (реакция, реплика, кульминация, действие) —
  это плюс, не минус.
- Если narration спокойный, а в плане 5 sound_bubble / 3 sfx_burst — это
  major (перегруз), но НЕ placeholder.
- Если в STYLE_BIBLE style_profile="editorial_tech_comic" — наличие
  character (с pose+emotion), speech_balloon, narration_box, sfx_burst
  считается ПЛЮСОМ для alignment, даже если narration про них прямо не
  говорит (визуальный стиль требует).
- Если narration про человека/пользователя/зрителя и в плане НЕТ character
  при style_profile="editorial_tech_comic" → minor (можно было добавить
  для эмоционального отклика), но не critical.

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

ГИБРИДНЫЕ СЛОИ SKETCH И PEEPS (критично):

Если в user prompt указано «SKETCH: YES»:
- Схема (узлы, стрелки, цепочка) уже будет нарисована hand-drawn
  слоем фона (Mermaid).
- НЕ считай ошибкой отсутствие в плане flow_node, card-узлов, стрелок,
  повторяющих sketch.nodes/edges.
- Оценивай заголовок, caption и 1–2 акцента, ДОПОЛНЯЮЩИХ схему.

Если в user prompt указано «PEEPS: YES»:
- Персонаж Open Peeps уже будет в кадре в координатах из storyboard.
- НЕ считай ошибкой отсутствие ui_kind="character" или эмодзи-человека.
- НЕ требуй character даже при style_profile="editorial_tech_comic",
  если peeps уже есть.

При наличии sketch/peeps фокусируйся на читаемости, отсутствии
перекрытий и соответствии narration, а не на дублировании слоёв.

ПОМНИ:
- 0.85+ — редкость, только идеально.
- 0.70..0.84 — нормальный «OK» план.
- Не выставляй ≤0.55 просто потому что нашёл 3 issues — ставь severity по-разному.
- Minor issues НЕ должны вызывать retry.
- Используй координаты, чтобы понять композицию.
- Пустой phone (без вложенных по координатам) — critical.
- phone с chat_bubble внутри (по координатам) — ЗАПОЛНЕННЫЙ, не placeholder.
- character / speech_balloon / sfx_burst / narration_box / speed_lines /
  halftone_bg / sound_bubble / panel_frame / kinetic — НЕ placeholder.
  Это Comic Engine. Их наличие — плюс.
- Если style_profile="editorial_tech_comic" и narration про человека, а
  character НЕТ — minor (не critical).
- Перегруз комикс-элементов (5+ звуковых в спокойной сцене) — major, но
  не placeholder.


ВАЖНО ПРО КОННЕКТОРЫ (arrow / line / connector):

У коннекторов x/y/w/h = 80/80/0/0 — это НОРМАЛЬНО. В summary они
помечены connector_from / connector_to (id объектов, которые они
соединяют). Реальные координаты вычисляются рендерером из центров
этих объектов. НЕ считай коннекторы "невидимыми" или "x=80 y=80" —
это не placeholder, это коннектор. Если arrow_1 имеет
connector_from="iphone" и connector_to="watch" — он соединяет
iPhone и Watch, всё в порядке.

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
        shape_type = getattr(o, "shape_type", None)
        info = {
            "kind": "shape",
            "shape_type": shape_type,
            "ui_kind": getattr(o, "ui_kind", None),
            "label": getattr(o, "label", None),
            "subtitle": getattr(o, "subtitle", None),
            "icon": getattr(o, "icon", None),
            "value": getattr(o, "value", None),
            "state": getattr(o, "state", None),
            "items_count": len(getattr(o, "items", None) or []),
        }
        # Connectors (arrow/line/connector): x/y/w/h = 80/80/0/0 в плане.
        # Рендерер строит линию из центров start_object_id/end_object_id.
        # НЕ считать "невидимым" — реальные координаты вычисляются.
        if shape_type in ("arrow", "line", "connector"):
            info["x"] = None
            info["y"] = None
            info["w"] = None
            info["h"] = None
            info["connector_from"] = getattr(o, "start_object_id", None)
            info["connector_to"] = getattr(o, "end_object_id", None)
            info["_note"] = "connector: line from start/end centers; x/y/w/h not used"
        base.update(info)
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
    sketch = getattr(scene, "sketch", None)
    peeps = getattr(scene, "peeps", None) or []
    hybrid_lines = []
    if sketch and getattr(plan, "render_sketch", None) is not False:
        hybrid_lines.append(
            "SKETCH: YES — схема будет на hand-drawn слое; "
            "не требуй повторять её узлы/стрелки native-объектами."
        )
        hybrid_lines.append(
            "SKETCH SPEC (сверяй с native plan и отмечай только недостающие детали): "
            + json.dumps(sketch, ensure_ascii=False)
        )
    elif sketch:
        hybrid_lines.append(
            "SKETCH: NO — для этой сцены выбран native UI flow, потому что "
            "карточки содержат важные вложенные детали. Не проси Mermaid-слой "
            "и оценивай именно карточки, их содержимое и переходы."
        )
    if peeps:
        hybrid_lines.append(
            f"PEEPS: YES — персонажи Open Peeps уже в кадре "
            f"({len(peeps)} шт.); не требуй character."
        )
    hybrid_block = ("\n".join(hybrid_lines) + "\n\n") if hybrid_lines else ""    
    user_msg = (
        f"SCENE: {scene.scene_id} — {scene.title}\n"
        f"Archetype: {scene.archetype}\n\n"
        f"NARRATION (текст диктора):\n{scene.narration}\n\n"
        f"KEY_POINTS: {json.dumps(scene.key_points, ensure_ascii=False)}\n\n"
        f"VISUAL_HINT (что хотел Script Writer):\n{scene.visual_hint}\n\n"
        f"{hybrid_block}"
        f"PLAN (что нарисовал Scene Director — с координатами):\n"
        f"{json.dumps(plan_summary, ensure_ascii=False, indent=2)}\n\n"
        f"Оцени alignment. Верни JSON."
    )
    messages = [
        {"role": "system", "content": CRITIC_SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]
    cm = get_settings().llm_critic_model or None
    raw = llm.creative_json(messages, model=cm, json_mode=cm is None)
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