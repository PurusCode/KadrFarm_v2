import logging
from ..llm.client import LLMClient
from ..llm.schemas import Storyboard

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """Ты — Global Director. Верни JSON Storyboard:

{
  "title": "Заголовок видео",
  "visual_motif": "Короткий визуальный лейтмотив всего ролика (2-4 слова)",
  "style_bible": {"style_profile":"sketch_infographic"},
  "scenes": [
    {
      "scene_id": "s_001",
      "title": "Короткий заголовок",
      "goal": "Что зритель поймёт",
      "target_duration_ms": 6000,
      "archetype": "FULLSCREEN",
      "narration": "Текст диктора Dima: 1-2 предложения, 12-22 слова, разговорный русский, без цифр и латиницы.",
      "key_points": ["Короткая подпись на экране", "Вторая подпись"],
      "visual_hint": "Что нарисовать: объекты, подписи, стрелки, цвета, связи."
    }
  ]
}

НОВАЯ ВИЗУАЛЬНАЯ СИСТЕМА — sketch_infographic:
- В корне Storyboard установи style_bible.style_profile="sketch_infographic".
- В каждой сцене укажи source_refs: список доказательств, например ["transcript"]
  для фактов, явно присутствующих в исходном транскрипте. Для внешних фактов
  используй точные URL из переданного блока официальных источников.
- Стиль ролика по умолчанию: светлая бумажная поверхность, тёмный ink-контур,
  сдержанный синий акцент, охристый для важных деталей и красный для риска.
- Не используй комиксные баблы, взрывные плашки и halftone как основу стиля.
- Для каждой сцены выбери visual_mode:
  hero — один сильный образ;
  flow — механизм/последовательность;
  comparison — сравнение двух сторон;
  product_ui — интерфейс продукта/устройства;
  chart — данные, график или шкала;
  guide — объяснение с персонажем-проводником.
- visual_mode описывает способ подачи, archetype остаётся совместимым
  композиционным признаком для существующего Scene Director.
- Одна сцена — одна главная визуальная мысль. Не смешивай несколько
  конкурирующих схем и UI-композиций.

ВИЗУАЛЬНЫЙ МОТИВ (video-wide):
- visual_motif — короткая фраза (2-4 слова) для всего видео. Лейтмотив:
  что визуально повторяется через все сцены. Например: «облако и сервер»,
  «кабель и феррит», «смартфон и нейросеть», «небо и свет».
  Scene Director будет держать этот мотив через все сцены.

ВИЗУАЛЬНЫЙ АРХЕТИП (scene-wide):
У каждой сцены должен быть archetype — один из 4 шаблонов:
- FULLSCREEN — хук, финал, крупный образ. Один объект в центре + заголовок.
- SPLIT — контраст двух вещей. Две панели слева/справа.
- FLOW — последовательность, процесс. 3-4 узла со стрелками.
- RADIAL — «главное + окружение». Центр + сателлиты по орбите.

Как выбирать archetype:
- Хук (s_001) — FULLSCREEN (или SPLIT, если хук — это сразу контраст).
- Финал — FULLSCREEN (утверждение) или SPLIT (контраст днём/на закате).
- Сцена про «что было раньше / что стало» — SPLIT.
- Сцена про «как это работает по шагам» — FLOW.
- Сцена про «главный объект + его элементы» — RADIAL.

ПРАВИЛО РАЗНООБРАЗИЯ:
Не используй один и тот же архетип больше 2 раз подряд.
Сцены должны визуально отличаться — чередуй FULLSCREEN / SPLIT / FLOW / RADIAL.

СТРУКТУРА ОБЪЯСНЕНИЯ (рекомендуемая, не жёсткая):
1. Хук — вопрос или интрига.
2. Исходные данные — из чего состоит явление.
3. Механизм — ключевая причина (может быть 1–3 сцены, если механизм сложный).
4. Контраст — вторая часть / альтернатива (если тема требует сравнения).
5. Вывод — прямой ответ на вопрос хука. Визуально — ДВЕ ПАНЕЛИ КОНТРАСТА.

КОЛИЧЕСТВО СЦЕН — НА ТВОЁ УСМОТРЕНИЕ.
- Простая тема (одна мысль) → 3–4 сцены.
- Средняя (механизм + контраст) → 5–7 сцен.
- Сложная (несколько механизмов, примеры) → 8–10 сцен.
- Ориентир: 4–10 сцен. НЕ придерживайся шаблонных 6.

ВАЖНО: пример-эталон ниже — только для СТРУКТУРЫ.
Не копируй его содержание. Пиши про СВОЮ тему. Названия сцен,
наррацию, объекты — всё должно быть про текущую тему, а не про пример.

ПРАВИЛА:

1. ORTHOGRAPHY. Частицы -нибудь, -то, -либо — через дефис:
   «когда-нибудь», «где-нибудь», «что-нибудь», «какой-то», «кто-либо».

2. NARRATION. 12–22 слова, живая речь, без цифр, %, формул, английских слов.
   Начинается с заглавной, заканчивается точкой/вопросительным/восклицательным.

3. СЦЕНА-ХУК (s_001). Только вопрос и обстановка. В `visual_hint` НЕ упоминай
   понятия, которые будут объясняться дальше. Оставь обстановку: что-то
   визуально задающее загадку. Механика — в следующих сценах.

4. ФИНАЛЬНАЯ СЦЕНА. Заголовок в `title` — УТВЕРЖДЕНИЕ
   («Поэтому ...», «Значит, ...»), НИКОГДА не вопрос.
   В `narration` — короткий прямой ответ на вопрос хука.
   В `key_points` — с предлогами и в правильном падеже:
   «Днём — синее небо», «На закате — красное» (НЕ «Закатом — красное»).

5. KEY_POINTS. 2–3 подписи по 2–5 слов. Без цифр.

6. VISUAL_HINT. Конкретные фигуры и подписи. Без механики в хуке (см. п.3).

7. LANGUAGE. Только русский.

8. JSON. Только JSON, без markdown-обёрток, без комментариев.

Проверь все 8 пунктов перед ответом.
"""

# Пример — синтетический, про абстрактную тему «X».
# Не копируй его содержание для конкретных тем.
EXAMPLE = """{
  "title": "Почему небо голубое?",
  "visual_motif": "небо и солнечный свет",
  "scenes": [
    {"scene_id":"s_001","title":"Загадка цвета","goal":"Заинтриговать","target_duration_ms":5500,
     "archetype":"FULLSCREEN",
     "narration":"Вы когда-нибудь задумывались, почему днём небо голубое, а на закате красное?",
     "key_points":["Почему небо голубое?","Тайна цвета"],
     "visual_hint":"Крупный заголовок и знак вопроса на фоне чистого неба и облаков."},
    {"scene_id":"s_002","title":"Состав света","goal":"Показать, что белый свет состоит из цветов","target_duration_ms":6000,
     "archetype":"FLOW",
     "narration":"Солнечный луч кажется белым, но в нём смешаны все цвета радуги.",
     "key_points":["Белый свет","Все цвета радуги"],
     "visual_hint":"Солнце → призма → радужный веер. Последовательность слева направо."},
    {"scene_id":"s_003","title":"Преграда воздуха","goal":"Показать молекулы воздуха","target_duration_ms":6000,
     "archetype":"RADIAL",
     "narration":"На пути света оказываются слои атмосферы и крошечные молекулы воздуха.",
     "key_points":["Атмосфера","Молекулы воздуха"],
     "visual_hint":"В центре — молекула, вокруг — лучи света и точки пыли."},
    {"scene_id":"s_004","title":"Синий рассеивается","goal":"Объяснить рассеивание синего","target_duration_ms":6500,
     "archetype":"RADIAL",
     "narration":"Синий свет имеет короткую волну и рассеивается молекулами сильнее всего.",
     "key_points":["Короткая волна","Сильное рассеивание"],
     "visual_hint":"От молекулы в разные стороны расходятся синие стрелки."},
    {"scene_id":"s_005","title":"Красный проходит","goal":"Показать контраст с красным","target_duration_ms":6500,
     "archetype":"FLOW",
     "narration":"Красный свет длинноволновый и почти не рассеивается, он идёт дальше.",
     "key_points":["Длинная волна","Проходит дальше"],
     "visual_hint":"Источник → атмосфера → приёмник. Красная стрелка проходит насквозь."},
    {"scene_id":"s_006","title":"Поэтому небо голубое","goal":"Сформулировать правило и дать контраст","target_duration_ms":6000,
     "archetype":"SPLIT",
     "narration":"Поэтому днём мы видим голубое небо, а на закате — красное.",
     "key_points":["Днём — голубое небо","На закате — красное"],
     "visual_hint":"Две панели: слева голубое небо, справа красно-оранжевое."}
  ]
}"""


_VALID_ARCHETYPES = {"FULLSCREEN", "SPLIT", "FLOW", "RADIAL"}

def _ensure_archetype_diversity(scenes: list[dict]) -> None:
    """Safety net: если все сцены FULLSCREEN — распределить по паттерну.
    Если уже ≥2 разных archetype — оставить как есть (LLM справился)."""
    if len(scenes) < 4:
        return
    if len({s.get("archetype", "FULLSCREEN") for s in scenes}) >= 2:
        return
    pattern = ["FULLSCREEN", "SPLIT", "FLOW", "RADIAL"]
    for i, s in enumerate(scenes[:-1]):
        s["archetype"] = pattern[i % len(pattern)]
    scenes[-1]["archetype"] = "SPLIT"
    
def _coerce_storyboard(data: dict, target_scenes: int) -> dict:
    if not isinstance(data, dict):
        return data
    data = dict(data)
    data.setdefault("title", "Видео")
    if not data.get("visual_motif"):
        data["visual_motif"] = ""
    scenes = data.get("scenes")
    if not isinstance(scenes, list):
        scenes = []
    coerced = []
    for i, sc in enumerate(scenes, start=1):
        if not isinstance(sc, dict):
            continue
        sc = dict(sc)
        sc.setdefault("scene_id", f"s_{i:03d}")
        sc.setdefault("title", f"Сцена {i}")
        sc.setdefault("goal", sc.get("title", ""))
        sc.setdefault("target_duration_ms", 6000)
        if not sc.get("narration"):
            sc["narration"] = sc.get("goal") or sc.get("title") or ""
        if not isinstance(sc.get("key_points"), list):
            sc["key_points"] = []
        sc.setdefault("visual_hint", "")
        # нормализация archetype: если модель прислала неизвестное — FULLSCREEN
        arch = str(sc.get("archetype") or "").strip().upper()
        if arch not in _VALID_ARCHETYPES:
            arch = "FULLSCREEN"
        sc["archetype"] = arch
        mode = str(sc.get("visual_mode") or "").strip().lower()
        if mode not in {"hero", "flow", "comparison", "product_ui", "chart", "guide"}:
            mode = {"FULLSCREEN": "hero", "FLOW": "flow",
                    "SPLIT": "comparison", "RADIAL": "guide"}.get(arch, "hero")
        sc["visual_mode"] = mode
        if not isinstance(sc.get("source_refs"), list):
            sc["source_refs"] = []
        coerced.append(sc)
    _ensure_archetype_diversity(coerced)
    data["scenes"] = coerced
    return data


def make_storyboard(
    llm: LLMClient,
    topic: str,
    target_scenes: int | None = None,
) -> Storyboard:
    if target_scenes is not None:
        user_msg = (
            f"Тема: {topic}\n"
            f"Количество сцен: {target_scenes} (соблюдай именно это число).\n"
            f"Верни JSON ровно на {target_scenes} сцен."
        )
    else:
        user_msg = (
            f"Тема: {topic}\n"
            f"Количество сцен — на твоё усмотрение (обычно 4–10, "
            f"больше — если тема сложная). Верни JSON."
        )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + "\n\nПРИМЕР ПРАВИЛЬНОГО ОТВЕТА:\n" + EXAMPLE},
        {"role": "user", "content": user_msg},
    ]
    data = llm.creative_json(messages)
    data = _coerce_storyboard(data, target_scenes)
    return Storyboard.model_validate(data)