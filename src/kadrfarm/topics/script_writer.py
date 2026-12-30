from __future__ import annotations

import json
import logging
import re as _re
from pathlib import Path

from ..history.db import HistoryDB
from ..llm.client import LLMClient
from ..llm.schemas import Storyboard
from ..numeric_evidence import contains_quantitative_claim
from .enrich import enrich, format_enrich_context

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """Ты — Script Writer в конвейере KadrFarm.
Тебе дают транскрипт популярного иностранного видео и «угол», под которым
мы делаем СВОЁ русское объясняющее видео.

ЗАДАЧА: написать storyboard НА РУССКОМ языке для короткого explainer-ролика
(60–90 сек). НЕ переводить оригинал, а сделать СВОЙ ролик:

- Структура — своя. Не копируй порядок оригинала, не переводи абзацы.
- Угол — из поля angle_ru. Он определяет акценты, группировку и примеры.
- Факты — только те, что есть в транскрипте. НЕ выдумывай новых цифр,
  дат, названий. Если чего-то нет в транскрипте — не пиши об этом.
- Аудитория — русскоязычный пользователь. Если в оригинале есть
  локальные для другой страны детали — опусти или упрости, но не выдумывай.

ФОРМАТ ОТВЕТА — JSON Storyboard, БЕЗ markdown:

{
  "title": "Заголовок ролика на русском (до 60 символов)",
  "scenes": [
    {
      "scene_id": "s_001",
      "title": "Короткий заголовок сцены (2–5 слов)",
      "goal": "Что зритель поймёт",
      "archetype": "FULLSCREEN",
      "visual_mode": "hero",
      "source_refs": ["transcript"],
      "target_duration_ms": 12000,
      "narration": "Текст диктора Dima: 12–22 слова, живая речь. Без цифр, %, латиницы.",
      "key_points": ["2–3 подписи на экране, 2–5 слов, без цифр"],
      "visual_hint": "Что нарисовать: конкретные объекты, подписи, стрелки, цвета, UI-примитивы."
    }
  ]
}

ПРАВИЛА:

1. КОЛИЧЕСТВО СЦЕН — НА ТВОЁ УСМОТРЕНИЕ. Цель — раскрыть тему ПОДРОБНО.
   Простая тема → 6–8 сцен. Средняя → 10–14. Сложная → 14–20.
   НЕ жёстко 6. Средний ролик ≈ 2–3 минуты. Лучше больше сцен с глубиной,
   чем меньше сцен с перечислением.

2. СЦЕНА-ХУК (s_001). Вопрос или интрига, только обстановка.
   В visual_hint не упоминай понятия, которые будут объясняться дальше.
   archetype для хука — FULLSCREEN (один крупный образ-загадка).

3. ФИНАЛЬНАЯ СЦЕНА. Заголовок — УТВЕРЖДЕНИЕ («Поэтому …», «Значит, …»),
   не вопрос. В narration — прямой ответ на вопрос хука.
   Визуально — ДВЕ ПАНЕЛИ КОНТРАСТА (левая/правая). archetype — SPLIT.

4. NARRATION. 18–30 слов, живая речь, без цифр, %, формул, английских слов.
   Если очень нужно число — пиши словами («в два раза», «пять функций»).

4b. ГЛУБИНА РАСКРЫТИЯ (важно).
    НЕ перечисляй факты списком («X умеет A, B, C»). Раскрывай тему
    ПОСТЕПЕННО, как историю:
    - Сцена-хук: что это? почему важно?
    - Контекст: как было раньше? в чём проблема?
    - Механика: как это работает? шаг за шагом
    - Почему: что это меняет? последствия
    - Примеры: конкретные случаи применения
    - Риски / ограничения: что может пойти не так
    - Контраст: с чем сравнить? альтернативы
    - Вывод: что запомнить зрителю

    Каждая сцена должна ДОБАВЛЯТЬ НОВЫЙ СЛОЙ ПОНИМАНИЯ, а не перечислять
    очередной факт. Если сцена 3 говорит «работает так-то» — сцена 4
    объясняет «почему это важно», сцена 5 — «что из этого следует».

    Плохо (перечисление): «Siri умеет считать сон, сердце, шаги».
    Хорошо (раскрытие): «что нового в Siri AI → как это работает
    (данные → анализ → совет) → почему это не просто датчики → что меняет
    для обычного человека → риски приватности → как относиться к советам ИИ
    → вывод».

5. KEY_POINTS. 2–3 подписи по 2–5 слов. Без цифр.

6. VISUAL_HINT. Конкретные фигуры и подписи. Для техно-тем —
   UI-примитивы: phone, icon, card, toggle, icon_grid, progress, gauge,
   chart_line, chart_bars, stat_card, badge, list_row, chat_bubble, search_bar.
   Для физики/науки — circle, atom, wave, molecule, dna, arrow.
   Для времени/места/денег — timeline, clock, calendar, map_pin, coin.
   (Полный каталог — в SYSTEM_PROMPT Scene Director, здесь не повторяю.)
   Если visual_hint про файлы/папки/список — в key_points используй
   КОРОТКИЕ имена: "Отчёт.pdf", "Фото.jpg", "Смета.xlsx" (не "Документ_1_final.pdf").

7. ORTHOGRAPHY. Частицы -нибудь, -то, -либо — через дефис.

8. ТОЛЬКО ФАКТЫ ИЗ ТРАНСКРИПТА. Ничего не выдумывай.
   Если в транскрипте нет конкретной детали — не пиши её.

   ⚠️ ОСОБЕННО СТРОГО ПРО ЧИСЛА И ДЕТАЛИ:
   - Числа (проценты «70%», «90°», «раз в сутки», «десятки», «за секунду»,
     «в десять раз») пиши ТОЛЬКО если это ЯВНО сказано в транскрипте.
     Если транскрипт говорит «есть ограничения» — пиши «есть ограничения»,
     а НЕ «70% квота» или «обновление раз в сутки».
   - НЕ усиливай: «быстро» ≠ «мгновенно», «много» ≠ «сотни»,
     «есть» ≠ «у всех».
   - Если сомневаешься — ПРОПУСТИ. Лучше 5 точных фактов,
     чем 10 с 3 выдуманными.

9. ЯЗЫК — русский. Никаких английских слов (кроме неизбежных названий
   вроде iOS, ChatGPT — их можно).

10. ARCHETYPE (поле каждой сцены). Композиционный архетип сцены —
    выбери ОДИН из 4:
    - FULLSCREEN — один крупный объект в центре кадра. Для хука,
      ключевой идеи, финала-утверждения, «одного сильного образа».
    - SPLIT — две панели контраста (левая/правая). Для сравнения
      «было/стало», «A vs B», «проблема/решение», финала (правило 3).
    - FLOW — цепочка из 3–4 узлов со стрелками. Для процессов, шагов,
      «как это работает», «сигнал проходит путь».
    - RADIAL — центр + 3–5 сателлитов вокруг. Для «много аспектов
      одного», «список возможностей», «экосистема», «функции вокруг
      пользователя».

    ПРАВИЛО РАЗНООБРАЗИЯ:
    - Не более 2 сцен подряд с одинаковым archetype.
    - Минимум 2 разных archetype за ролик (если сцен ≥ 4).
    - Финальная сцена — всегда SPLIT (см. правило 3).
    - Типичная схема для 6–7 сцен:
      FULLSCREEN → SPLIT → FLOW → RADIAL → FULLSCREEN → FLOW → SPLIT.

11. НАЗВАНИЯ БРЕНДОВ И ПРОДУКТОВ — КРИТИЧНО.
    Если в транскрипте, теме (topic_ru), угле (angle_ru) или обосновании
    (rationale) встречается название продукта, сервиса, компании или
    платформы — используй ОРИГИНАЛЬНОЕ ЛАТИНСКОЕ написание в:
      - title,
      - key_points,
      - visual_hint.
    НЕ транслитерируй не-латинские названия (корейские, китайские,
    японские, хинди и т.п.) без необходимости.

    Примеры правильных названий:
    - ChatGPT (НЕ «ЧатГПТ», НЕ «Чат ДжиПиТи»)
    - OpenAI (НЕ «ОпенЭАй»)
    - iPhone (НЕ «Айфон»)
    - iOS, Windows, Google, YouTube, Slack, Excel, Photoshop — латиницей.

    В narration (текст для TTS) — кириллица допустима для правильного
    произношения. Но если латинское название в narration — Kokoro Dima
    обычно справляется (ChatGPT → «Чат-Джи-Пи-Ти» и т.п.).

    ЕСЛИ НАЗВАНИЕ НЕЗНАКОМОЕ И НЕ-ЛАТИНСКОЕ (например, корейское ASR
    выдало «스카이라이», что не совпадает с известным брендом):
    - НЕ выдумывай «красивое» английское написание (SkyLive, SkyDive,
      SkyDrive — это три разных варианта, и только один правильный).
    - Используй форму из транскрипта (транслит в кавычках) с пометкой
      «[?]» в narration, например: 'Это SkyLai [?] от OpenAI.'
    - Так человек увидит [?] перед TTS и проверит реальное название.
    - Если название уже есть в topic_ru / angle_ru / rationale — доверяй
      им (это источник более высокого приоритета).

    ЕСЛИ СОМНЕВАЕШЬСЯ — пометь [?] и оставь транслит. Лучше явный сигнал
    для человека, чем уверенная ошибка в эфире.

    ВАЖНО — ВЕРСИИ И НОМЕРА ПРОДУКТОВ. Если название содержит цифры/точки/версию
    (iOS 27.3, Windows 11, iPhone 16, GPT-4, Android 15, ChatGPT 4.5) —
    оставляй КАК ЕСТЬ, латиницей + цифрами. Правило 5 «без цифр» НЕ применяется
    к названиям продуктов и версиям.

    Правило 5 «без цифр» применяется к СОДЕРЖАНИЮ narration (статистика,
    числа в тексте). Не к бренду с версией.

    Примеры:
    - правильно в key_points: "iOS 27.3", "Siri AI", "HealthCare"
    - неправильно: "эс двадцать семь точка три", "ОС двадцать семь"

12. ТЕРМИНЫ БРЕНДОВ НЕ ПЕРЕВОДИТЬ.
    Health Age, Face ID, Siri AI, Apple Intelligence, Live Text, Duo,
    OpenAI, ChatGPT, ChatGPT SkyDive — используй ТОЧНО как в транскрипте.

    НЕ переводи:
    - «Health Age» ≠ «биологический возраст» (это wellness-показатель,
      не клинический)
    - «Siri AI» ≠ «голосовой помощник Apple»
    - «Apple Intelligence» ≠ «искусственный интеллект Apple»

    В narration (текст для TTS) кириллица для произношения допустима:
    «Хэлс Эйдж», «Фейс АйДи», «Сири ЭйАй».
    НО в title / key_points / visual_hint — оригинал (латиница):
    Health Age, Face ID, Siri AI, Apple Intelligence.
    Это требование (аналогично правилу 11 про бренды).

13. ДОСТУПНОСТЬ ФУНКЦИИ (если упоминается в транскрипте).
    Если транскрипт упоминает что функция доступна НЕ везде (языки,
    регионы, требования к устройству) — включи это отдельной сценой
    или в финальный вывод. Примеры:
    - «Siri AI не поддерживает русский язык»
    - «функция недоступна в странах ЕС»
    - «требуется iPhone 15 Pro и новее»

    ЕСЛИ в транскрипте этого НЕТ — не выдумывай.

14. ОФИЦИАЛЬНЫЕ ИСТОЧНИКИ (если переданы в user prompt).
    Если в user prompt есть блок «ОФИЦИАЛЬНЫЕ ИСТОЧНИКИ (проверенные
    факты + URL)» — используй его как ГЛАВНЫЙ источник фактов.

    Приоритет:
    1. ОФИЦИАЛЬНЫЕ ИСТОЧНИКИ = truth. Отсюда числа, даты, названия,
       характеристики, лимиты, требования к устройствам.
    2. ТРАНСКРИПТ = hint для структуры и угла. Может содержать
       неточности (блогер не читал Apple Newsroom).

    Если official противоречит transcript → бери OFFICIAL.

    В key_points / narration для проверяемых утверждений —
    указывай source_refs: ["URL из official sources"].

    Пример:
      narration: «Health Age доступен на iPhone 15 Pro и новее»
      key_points: ["Health Age", "iPhone 15 Pro+"]
      source_refs: ["https://support.apple.com/..."]
      → если URL есть в official sources.

    ЕСЛИ ОФИЦИАЛЬНЫХ ИСТОЧНИКОВ НЕТ (блок не передан) —
    работай только по транскрипту как раньше (см. правило 8).

    ⚠️ Конкретные числа (70%, «раз в сутки», «90°», «десятки») —
    только если они есть в official sources ИЛИ в транскрипте.
    Если нет — не пиши.

15. SOURCE_REFS. На уровне каждой сцены добавь source_refs.
    Идентификаторы версий продукта (iOS 27.3, Windows 11, GPT-5.2) сами по
    себе не считаются статистикой, но должны точно соответствовать исходнику.
    Используй "transcript" только если утверждение прямо содержится
    в исходном транскрипте. Для официальных фактов используй точный URL
    из переданного блока официальных источников. Не создавай URL.
    Если числовое утверждение не подтверждается источником — удали его.

16. VISUAL_MODE. Для каждой сцены выбери ровно один режим:
    "hero" | "flow" | "comparison" | "product_ui" | "chart" | "guide".
    Это способ объяснения, а не перечень объектов. Не смешивай два главных
    способа в одной сцене.

17. SKETCH (механика/схемы). Если сцена лучше объясняется простой схемой,
    добавь "sketch": {"layout":"flow|compare|stat",
      "nodes":[{"id":"a","label":"iPhone"}],
      "edges":[{"from":"a","to":"b","label":"данные"}]}.
    Для flow предпочитай 3–5 узлов; допустимо 2–6, если это нужно для смысла.
    Подпись узла — 1–3 коротких слова (желательно до 18 символов), подпись
    стрелки — до 15 символов. Не пиши предложения внутри схемы: подробности
    остаются в narration. Не теряй важные названия и причинно-следственный смысл.
    Sketch — самостоятельная главная схема в широкой области кадра; не проси
    Scene Director повторять узлы, подписи и стрелки нативными карточками.

18. PEEPS (персонаж). Это необязательный локальный слой. Используй его
    только когда персонаж помогает объяснить действие или реакцию.
    Не добавляй людей в каждую сцену и не ставь персонажа поверх интерфейса.
    Формат: "peeps": [{"id":"hero","seed":"KadrGuide","role":"guide",
    "x":0.82,"y":0.68}]. Не используй unDraw, внешние фото или случайные
    URL-иллюстрации; фон и вспомогательные объекты должны быть нативной графикой.

Проверь все 17 пунктов перед ответом.
"""


def _build_user_prompt(
    *,
    transcript_text: str,
    topic_ru: str,
    angle_ru: str,
    rationale: str,
    original_title: str,
    external_context: str | None = None,
) -> str:
    lines = [
        f"Оригинальное видео: {original_title!r}",
        f"Наша тема (topic_ru): {topic_ru}",
        f"Наш угол (angle_ru): {angle_ru}",
        f"Почему выбрали (rationale): {rationale}",
        "",
    ]
    if external_context:
        lines.append(external_context)
        lines.append("")
    lines.extend([
        "ТРАНСКРИПТ ОРИГИНАЛА (источник для понимания темы, может содержать неточности):",
        "---",
        transcript_text,
        "---",
        "",
        "Напиши СВОЙ storyboard на русском с углом angle_ru. "
        "Не переводи оригинал — сделай свой ролик. Только JSON.",
    ])
    return "\n".join(lines)


def _extract_brand_names(storyboard: Storyboard) -> list[str]:
    """P0.3: эвристика — собирает возможные имена брендов из storyboard.
    Ищет: Latin tokens (ChatGPT, OpenAI, iOS), смешанные кириллические
    (СкайЛайв — внутренняя заглавная), слова с [?] (сигнал от LLM).
    Возвращает отсортированный уникальный список для показа пользователю.
    """
    names: set[str] = set()

    def _scan(text: str | None) -> None:
        if not text:
            return
        # Latin words 3+ chars, capital start
        for m in _re.findall(r"\b[A-Za-z][a-zA-Z0-9]{2,}\b", text):
            names.add(m)
        # Смешанная кириллица с внутренней заглавной (СкайЛайв, МегаФон)
        for m in _re.findall(r"\b[А-ЯЁ][а-яё]+[А-ЯЁ][а-яё]+\b", text):
            names.add(m)
        # Слова с [?] — LLM сам пометил
        for m in _re.findall(r"\b([A-Za-zА-Яа-яЁё][\w-]+)\s*\[\?\]", text):
            names.add(m + " [?]")

    _scan(storyboard.title)
    for sc in storyboard.scenes:
        _scan(sc.title)
        _scan(sc.narration)
        for kp in sc.key_points:
            _scan(kp)
        _scan(sc.visual_hint)
    # Отфильтровать слишком короткие и стоп-слова
    _stop = {"и", "в", "не", "на", "по", "за", "из", "от", "до", "это", "как",
             "что", "где", "кто", "так", "уже", "вот", "все", "тот", "вам"}
    return sorted(n for n in names if n.lower() not in _stop)


def write_script(
    llm: LLMClient,
    db: HistoryDB,
    video_id: str,
    *,
    transcripts_dir: Path,
    scripts_dir: Path,
    max_attempts: int = 2,
    enrich_enabled: bool = True,
) -> dict:
    """Прочитать транскрипт + picked из БД → написать storyboard на русском."""
    video = db.get_video(video_id)
    if not video:
        raise RuntimeError(f"video_id={video_id!r} не найден в БД")
    if not video.get("picked_topic_ru"):
        raise RuntimeError(
            f"video_id={video_id!r} не был выбран Picker'ом "
            f"(status={video.get('status')!r}). Сначала: kadrfarm pick"
        )
    topic_ru = video["picked_topic_ru"]
    angle_ru = video.get("picked_angle_ru") or ""
    rationale = video.get("picked_rationale") or ""
    original_title = video.get("title") or ""

    t_path = transcripts_dir / f"{video_id}.json"
    if not t_path.is_file():
        raise RuntimeError(
            f"Транскрипт не найден: {t_path}. Сначала: kadrfarm transcript {video_id}"
        )
    transcript = json.loads(t_path.read_text(encoding="utf-8"))
    transcript_text = transcript.get("text") or ""
    if len(transcript_text) < 200:
        raise RuntimeError(
            f"Транскрипт слишком короткий ({len(transcript_text)} символов) — не годится"
        )

    # Step 2 (Level 2): обогащение официальными источниками
    external_context: str | None = None
    allowed_source_refs = {"transcript"}
    if enrich_enabled:
        try:
            log.info("script: enriching with official sources for %r", topic_ru)
            er = enrich(topic_ru, transcript_text)
            if not er.is_empty():
                allowed_source_refs.update(f.url for f in er.facts)
                external_context = format_enrich_context(er)
                log.info(
                    "script: enrich ok — %d facts, domains=%s",
                    len(er.facts), er.domains[:3],
                )
            else:
                log.info("script: enrich returned 0 facts — proceeding without")
        except Exception as exc:
            log.warning("script: enrich failed (%s) — proceeding without", exc)

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": _build_user_prompt(
            transcript_text=transcript_text,
            topic_ru=topic_ru,
            angle_ru=angle_ru,
            rationale=rationale,
            original_title=original_title,
            external_context=external_context,
        )},
    ]

    last_err = None
    data = None
    for attempt in range(1, max_attempts + 1):
        data = llm.creative_json(messages)
        if not isinstance(data, dict):
            last_err = RuntimeError(f"unexpected type: {type(data)}")
            log.warning("script attempt %d: %s", attempt, last_err)
            continue
        data.setdefault("title", topic_ru[:60])
        if not isinstance(data.get("scenes"), list):
            last_err = RuntimeError("no scenes list")
            messages.append({"role": "assistant", "content": json.dumps(data, ensure_ascii=False)})
            messages.append({"role": "user", "content": "Нет поля scenes. Верни JSON заново."})
            continue
        for i, sc in enumerate(data["scenes"], start=1):
            if not isinstance(sc, dict):
                continue
            sc.setdefault("scene_id", f"s_{i:03d}")
            sc.setdefault("title", f"Сцена {i}")
            sc.setdefault("goal", sc.get("title", ""))
            sc.setdefault("target_duration_ms", 6000)
            if not sc.get("narration"):
                sc["narration"] = sc.get("goal") or sc.get("title") or ""
            if not isinstance(sc.get("key_points"), list):
                sc["key_points"] = []
            sc.setdefault("visual_hint", "")
            mode = str(sc.get("visual_mode") or "").strip().lower()
            if mode not in {"hero", "flow", "comparison", "product_ui", "chart", "guide"}:
                arch = str(sc.get("archetype") or "FULLSCREEN").upper()
                mode = {"FULLSCREEN": "hero", "FLOW": "flow",
                        "SPLIT": "comparison", "RADIAL": "guide"}.get(arch, "hero")
            sc["visual_mode"] = mode
            refs = sc.get("source_refs")
            if not isinstance(refs, list):
                refs = []
            sc["source_refs"] = [str(ref) for ref in refs if str(ref) in allowed_source_refs]
        # Do not silently accept quantitative narration without an evidence ID.
        missing_evidence = []
        for sc in data["scenes"]:
            if not isinstance(sc, dict):
                continue
            numeric_fields = [str(sc.get("narration") or ""),
                              " ".join(str(x) for x in sc.get("key_points", []) or []),
                              str(sc.get("visual_hint") or "")]
            if any(contains_quantitative_claim(value) for value in numeric_fields) and not sc.get("source_refs"):
                missing_evidence.append(str(sc.get("scene_id", "?")))
        if missing_evidence:
            last_err = RuntimeError(
                "numeric claims have no allowed source_refs in scenes: "
                + ", ".join(missing_evidence)
            )
            log.warning("script attempt %d evidence validation: %s", attempt, last_err)
            messages.append({"role": "assistant", "content": json.dumps(data, ensure_ascii=False)})
            messages.append({"role": "user", "content":
                f"{last_err}. Для фактов из транскрипта укажи source_refs: [\"transcript\"]. "
                "Для официальных фактов используй только точные URL из переданного блока. "
                "Либо убери неподтверждённое число. Верни полный JSON."})
            continue
        try:
            storyboard = Storyboard.model_validate(data)
        except Exception as exc:
            last_err = exc
            log.warning("script attempt %d validation: %s", attempt, exc)
            messages.append({"role": "assistant", "content": json.dumps(data, ensure_ascii=False)})
            messages.append({"role": "user", "content":
                f"Ответ не прошёл валидацию: {exc}. Исправь и верни JSON заново."})
            continue
        break
    else:
        raise RuntimeError(f"script writer failed after {max_attempts} attempts: {last_err}")

    out_dir = scripts_dir / video_id
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "storyboard.json"
    path.write_text(
        storyboard.model_dump_json(indent=2),
        encoding="utf-8",
    )

    db.update_run(0, {}) if False else None
    db.set_video_status(
        video_id,
        video.get("status") or "picked",
        notes=f"storyboard saved: {path.name}, scenes={len(storyboard.scenes)}",
    )

    log.info(
        "script: saved %s, scenes=%d, title=%r",
        path, len(storyboard.scenes), storyboard.title,
    )

    # P0.3: показать пользователю список возможных брендов для проверки перед TTS
    _brands = _extract_brand_names(storyboard)
    if _brands:
        log.warning(
            "P0.3: PRODUCT/BRAND NAMES to verify before `run`: %s",
            ", ".join(_brands),
        )
        print(
            "\n⚠️  P0.3: проверь названия брендов перед `kadrfarm run`:\n"
            f"    {', '.join(_brands)}\n"
            "    Если что-то написано неверно — правь storyboard.json вручную\n"
            "    или `kadrfarm script` не запускай `run` пока не проверил.\n"
        )

    return {
        "video_id": video_id,
        "storyboard": storyboard.model_dump(mode="json"),
        "storyboard_path": str(path),
    }


EDIT_SYSTEM_PROMPT = """Ты — Script Editor. Тебе дают текущий storyboard и запрос человека на правку.

ПРАВИЛА:
1. Верни ПОЛНЫЙ storyboard целиком (не diff, не патч).
2. Сохрани всё, что человек НЕ просил менять: сцены, тексты, порядок.
3. Измени только то, на что указал человек.
4. Формат — тот же JSON Storyboard: {"title": "...", "scenes": [...]}.
5. Каждая сцена: scene_id, title, goal, target_duration_ms, narration, key_points, visual_hint.
6. Если правка про визуал — правь только visual_hint (и key_points при необходимости).
   narration и title НЕ трогай.
7. Если правка про текст — правь narration / title / key_points.
8. Если человек просит добавить сцену — добавь новую сцену, переиндексируй scene_id.
9. Если просит удалить — убери сцену, переиндексируй scene_id (s_001, s_002, ...).
10. Если непонятно — не выдумывай, оставь как есть.

Формат ответа — только JSON, без markdown."""


def edit_script(
    llm: LLMClient,
    video_id: str,
    human_prompt: str,
    *,
    scripts_dir: Path,
) -> dict:
    sb_path = scripts_dir / video_id / "storyboard.json"
    if not sb_path.is_file():
        raise RuntimeError(f"Storyboard не найден: {sb_path}")

    current = json.loads(sb_path.read_text(encoding="utf-8"))

    messages = [
        {"role": "system", "content": EDIT_SYSTEM_PROMPT},
        {"role": "user", "content": (
            "ТЕКУЩИЙ STORYBOARD:\n"
            + json.dumps(current, ensure_ascii=False, indent=2)
            + "\n\nЗАПРОС ЧЕЛОВЕКА:\n"
            + human_prompt
            + "\n\nВерни полный обновлённый storyboard (только JSON)."
        )},
    ]

    data = llm.creative_json(messages)
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
        raise RuntimeError(
            f"edit_script: некорректный ответ LLM (type={type(data).__name__})"
        )

    data.setdefault("title", current.get("title", "Видео"))
    scenes = data["scenes"]
    for i, sc in enumerate(scenes, start=1):
        if not isinstance(sc, dict):
            continue
        sc.setdefault("scene_id", f"s_{i:03d}")
        sc.setdefault("title", f"Сцена {i}")
        sc.setdefault("goal", sc.get("title", ""))
        sc.setdefault("target_duration_ms", 6000)
        if not sc.get("narration"):
            sc["narration"] = sc.get("goal") or sc.get("title") or ""
        if not isinstance(sc.get("key_points"), list):
            sc["key_points"] = []
        sc.setdefault("visual_hint", "")

    storyboard = Storyboard.model_validate(data)

    backups = sorted((scripts_dir / video_id).glob("storyboard.bak_*.json"))
    n = len(backups) + 1
    backup_path = scripts_dir / video_id / f"storyboard.bak_{n}.json"
    backup_path.write_text(sb_path.read_text(encoding="utf-8"), encoding="utf-8")
    sb_path.write_text(storyboard.model_dump_json(indent=2), encoding="utf-8")

    return {
        "storyboard": storyboard.model_dump(mode="json"),
        "path": str(sb_path),
        "backup": str(backup_path),
    }