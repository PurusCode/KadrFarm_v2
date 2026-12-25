# KadrFarm_v2 — Handoff для продолжения разработки

**Дата снимка:** декабрь 2026 (обновлено 22.12.2026 после wtYsma4H_ms)
**Рабочая директория:** `D:\my_projects\KadrFarm_v2`
**Python:** 3.13.14 (`.venv`)
**Статус:** MVP-каркас работает end-to-end. 3 ролика приняты. P0 закрыт. **P1a подтверждён** на wtYsma4H_ms (Fix 1–5). P1b отменён. Caption закрыт. P1c/P1d в планах.

---

## 1. Что такое KadrFarm

Локальная фабрика коротких русскоязычных объясняющих видео (explainer, 60–90 сек, 1920×1080, 25 fps) для RuTube / VK Video / Дзен.

**Цель:** автономный цикл — каждый день брать одну популярную тему YouTube, писать по ней **свой** русский сценарий с новым углом, собирать видео (Kokoro Dima + HyperFrames/GSAP + FFmpeg) и останавливаться на human-review. После accept/reject — следующая тема.

**Важно про MWS:** creative calls (pick, script, scene director) идут **только** на MWS primary (`https://gpt.mwsapis.ru/projects/project-alexsapan/openai/v1`, модель `video-farm-gemma-4-31b-test`). Ollama (`qwen2.5:14b-instruct`) — только для технических задач, не для creative. Никакого fallback creative→secondary нет — это принципиально.

---

## 2. Где мы сейчас

| Что | Статус |
|---|---|
| End-to-end конвейер (`autopilot`) | ✅ работает (5 циклов: iOS 27.3, кабели/феррит, Amazon-облако, WibWrLcy_30, wtYsma4H_ms) |
| Принятых роликов в БД | 3 (QIq5o1WIHJ4, crMTI7UnSQk, wyPtH_RDynw) + wtYsma4H_ms на review; WibWrLcy_30 → human_rejected |
| Pending тем | ~14–16 |
| Pytest | **27 passed** (8 schemas + 11 p0_fixes + 8 p1_archetypes) |
| P0 (критические баги из ревью ChatGPT) | ✅ закрыт |
| P1a (Global Visual Plan: visual_motif + archetype + development events) | ✅ **ПОДТВЕРЖДЁН** на wtYsma4H_ms (Fix 1+2: Script Writer prompt + `_ensure_archetype_diversity`) |
| P1b (retry на dev-events) | ⛔ **ОТМЕНЁН** — dev-events генерятся корректно (2–4 на сцену) |
| Caption word-by-word | ✅ работает (Fix 4+4b+5: `start_ms=100`, skip show-event, без `backdrop-filter`) |
| P1c (Layout QA + семантика) / P1d (Director Critic) | ❌ в планах |
| P2 (музыка, фактчекинг, расширенные тесты) | ❌ потом |
| Task Scheduler (`schtasks`) | ❌ не настроен |

**WibWrLcy_30 (AI-очки Gentle Monster, 58 сек)** — rejected. Причина: P1a не сработал (`motif=''`, все `archetype=FULLSCREEN`), caption только в 2 сценах из 7, лаг ~1.5с. Диагностика привела к Fix 1–5 (см. раздел 5).

**Последний ролик (wtYsma4H_ms, ChatGPT SkyDive, 55 сек, 14 MB)** — pending review. Оценка по contact sheet: **8/10**. Motif заполнен (`светящийся курсор-сфера`), archetypes чередуются (FULLSCREEN→RADIAL→SPLIT→FLOW→FULLSCREEN→RADIAL→SPLIT, финал SPLIT), caption во всех 7 сценах синхронен с речью, движение в каждой сцене (scale/move/show/hide). Мелкие семантические огрехи LLM: gauge value=0.1 («в десятки раз быстрее»), stat_card без числа — в P1c.

---

## 3. Архитектура

```
Topic Scout (YouTube Data API mostPopular)
  ↓
Topic Picker (LLM, 1 MWS) — выбирает тему, даёт topic_ru / angle_ru / rationale
  ↓
Transcript Fetcher (youtube-transcript-api, 0 MWS) — native → auto-gen → fallback
  ↓
Script Writer (LLM, 1 MWS) — читает транскрипт, пишет СВОЙ русский storyboard
  ↓
Global Director = make_storyboard? Нет, Storyboard уже создан Script Writer.
                     (make_storyboard используется только в ручном `kadrfarm run --topic`)
  ↓
Scene Director (LLM, 1 MWS на сцену) — план: объекты, подписи, события
  ↓
Kokoro TTS (0 MWS) — WAV на каждый shot
  ↓
HyperFrames + GSAP (0 MWS) — HTML/CSS/SVG → MP4 на сцену
  ↓
FFmpeg (0 MWS) — concat + loudnorm −16 LUFS + AAC mux
  ↓
Human Review (accept / reject / edit до 3 итераций)
  ↓
Accept → следующий цикл
```

**Ключевой файл структуры** (в `src/kadrfarm/`):

```
config.py               — Settings (pydantic-settings, читает .env)
cli.py                  — CLI: run, doctor, fetch, history, pick, transcript, script, review, recalc, autopilot
pipeline.py             — Pipeline.run: оркестрация, кэш, атомарный run.json
autopilot.py            — autopilot_one: pick→transcript→script→run→review
review.py               — review_run + _smart_rebuild + _append_edit_log
recalc.py               — recalc_run: coercion без LLM
topics/
  scout.py              — YouTube mostPopular × regions × categories
  picker.py             — LLM-судья темы
  transcript.py         — youtube-transcript-api
  script_writer.py      — Script Writer + edit_script (Fix 1: prompt с visual_motif + archetype)
director/
  global_director.py    — make_storyboard (ручной `run --topic`) + EXAMPLE + _ensure_archetype_diversity (Fix 2)
  scene_director.py     — make_scene_plan + _coerce_shot + _coerce_object + _has_development_events
  prompts.py            — SCENE_SYSTEM_PROMPT (19 правил, ~20 КБ) + EXAMPLE_RESPONSE + build_scene_user_prompt
llm/
  client.py             — LLMClient: creative_json (primary, no fallback), technical_json (with fallback)
  schemas.py            — Pydantic: Storyboard, StoryboardScene, SceneCompositionPlan, Shot, Composition,
                          ShapeObject (27 ui_kind), TextObject, PrimitiveObject (7 primitive_type),
                          Event (move: {from,to}), SpeechAnchor, TextContent
tts/
  kokoro.py             — KokoroTTS адаптер
  kokoro_engine.py      — скопирован из старого проекта (Kokoro-ru v2 ONNX, CPU)
  kokoro_stress.py      — скопирован
  text_normalization.py — скопирован (numbers → words, «когда-нибудь» и т.п.)
render/
  hyperframes.py        — build_composition_html + _render_ui + _render_primitive +
                          _build_connectors + _action_to_gsap + HyperFramesRenderer
                          (Fix 4: word-by-word start_ms=100; Fix 4b: skip show для caption; Fix 5: без backdrop-filter)
audio/
  mixer.py              — _ffmpeg, concat_scenes, pad_wav_to_duration, mux_audio (loudnorm)
history/
  db.py                 — HistoryDB (SQLite _data/kadrfarm.db): videos, runs, reviews
  normalize.py          — title_hash, jaccard для дедупа
```

**Данные:**
- `_data/kadrfarm.db` — история
- `output/transcripts/<video_id>.json`
- `output/scripts/<video_id>/storyboard.json` (+ `storyboard.bak_N.json`)
- `output/autopilot_<video_id>/run.json` + `final.mp4` + `review_edit_log.json`
- `output/autopilot_<video_id>/scenes/s_XXX/` — WAV, `hf_project/`, `s_XXX.mp4`

**Модели и runtime:**
- `D:\my_projects\KadrFarm_v2\data` — junction на `D:\my_projects\KadrFarm\data` (Kokoro ONNX, RUAccent, espeak)
- `assets/gsap.min.js` — скачивается один раз
- `npx --yes hyperframes` — HyperFrames 0.10.51

---

## 4. Ключевые технические решения (запомнить)

### LLM
- **creative_json**: primary only. Если primary упал → `LLMError: primary provider request failed; no provider fallback was attempted`. Никогда не переключаем creative на Ollama.
- **technical_json**: primary → secondary (Ollama). Используется только для не-творческих задач (если появятся).
- **MWS timeout**: 1800 s primary, 900 s secondary.
- **JSON mode**: `KADR_LLM_JSON_MODE=object` → `response_format={"type":"json_object"}`.

### Pydantic-валидация (все три класса ошибок закрыты)
- **Коннекторы**: `start_object_id` и `end_object_id` оба обязательны, оба должны существовать в композиции, **и быть разными** (self-arrow отклоняется).
- **`move`**: принимает **только** `params: {"from": [x1,y1], "to": [x2,y2]}` (нормализованные 0..1). Любые другие ключи (включая `target_size`) → ValidationError. Без `from/to` — fallback на `fromTo y:24` в `_action_to_gsap`.
- **Числовой текст**: если в `TextContent.text` есть цифры — `source_refs` или `text_source_ref` не пуст.
- **SpeechAnchor**: duration_s должна быть ≈ len(text_excerpt)/15 c ±80%.

### Coercion (в `scene_director.py`, _coerce_shot / _coerce_object)
Работает **без MWS**, применяется при `recalc` или при свежем `make_scene_plan`. Что делает:
- **Кламп зоны**: x 80..1840, y 80..980 (все объекты)
- **phone**: h ≥ 1.6 × w (квадрат → width уменьшается до h/1.65)
- **laptop**: w ≥ 1.4 × h
- **watch**: h ≥ 1.1 × w
- **card в phone**: обрезается до внутренних границ (width ≤ phone.w − 48, height ≤ phone.h − 120)
- **icon поверх TextObject**: если icon пересекает text > 15% — icon сдвигается вверх (или вниз)
- **icon поверх timeline**: расширенный bbox (timeline.y − 60, где labels) → если icon пересекает > 5% — icon сдвигается вверх (если хватает места) или вниз
- **text vs shape**: пересечение > 10% → font_size уменьшается до `min(28, fs*0.4)` (или text сдвигается вниз)
- **cable label**: если label/subtitle содержит «кабел/провод/шнур/cable/wire/cord» → `color = "#1e2430"` (тёмный, не белый)
- **контраст**: на светлом фоне (luminance > 0.55, alpha-осведомлённый) → тёмный текст; на тёмном → светлый. `_is_light_color` теперь учитывает alpha (`rgba(255,95,86,0.45)` над тёмным фоном = светлый, не false-positive).

### HyperFrames (рендер)
- **`npx --yes hyperframes render ...`** — `--yes` обязателен, иначе npx виснет на «Ok to proceed?» (в subprocess prompt не виден → мнимый hang).
- **`PRODUCER_FORCE_SCREENSHOT=true`** — ставится в `render_scene` перед запуском. Без него Chrome-путь на Windows может зависнуть.
- **`--quiet`** — по умолчанию; снимается при `$env:HF_VERBOSE=1` (для дебага).
- **`subprocess.run(..., encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)`** — иначе UnicodeDecodeError на cp1251-выводе.
- **`stdin=DEVNULL`** — страховка от зависших prompt.
- **Cache**: hash HTML → `.s_XXX.html_hash`. Совпал → `cache hit` → рендер пропускается (0 MWS + 0 минут).
- **GSAP**: `assets/gsap.min.js`, копируется в `hf_project/gsap.min.js`. Загружается через `<script src="gsap.min.js">`. Не CDN — HyperFrames режет external.

### Kokoro TTS
- Скопирован целиком из старого проекта (`kokoro_engine.py`, `kokoro_stress.py`, `text_normalization.py`).
- Модели — через **junction** `data/ → D:\my_projects\KadrFarm\data`.
- `KokoroTTS.synthesize(text, out_wav)` — обёртка: `normalize_for_speech` → `synthesize_kokoro` → copy WAV.
- Кэш: `manifest.json` в `.kokoro_work_<stem>`, повторный синтез того же текста — моментально.
- RTF ≈ 0.28–0.30 (быстро).
- `PyTorch was not found` — **безвредное** предупреждение из `transformers` (ruaccent его тянет). Можно замьютить `logging.getLogger("transformers").setLevel(ERROR)` — не сделано, не блокер.

### Тайминг (audio-first)
- Длительность шота = **реальная длина WAV + 300 мс** (было 500, уменьшено по ревью — 1.2-1.3 с паузы раздражали).
- Округление до кадра: `shot.duration_ms = ceil((audio_ms + 300) / frame_ms) * frame_ms`, где `frame_ms = 1000/fps = 40`. Это устраняет дрейф аудио/видео.
- `pad_wav_to_duration(wav, target_ms)` — `apad=whole_dur=target_s` через ffmpeg. **Pipeline pad-ит в КОНЕЦ** — WAV стартует с 0.
- `target_duration_ms` в storyboard — **не используется** для управления длительностью сцены в pipeline. Он ориентир для Script Writer, но финальный тайминг всегда от WAV.
- `plan.shots[].duration_ms` тоже остаётся исходной оценкой (напр. 7000 при WAV 8.22с). События привязаны к нему, но word-by-word использует `shot.duration_ms - 300`.

### Аудио-микс
- `mux_audio`: `-af loudnorm=I=-16:TP=-1.5:LRA=11` + `-c:a aac -b:a 128k -ar 44100`. Нормализует до −16 LUFS (было −23.9 → стало ~ −16).
- `KADR_MUSIC_DIR` / `KADR_SFX_DIR` в `.env` — есть, но `mixer.py` **не использует** (музыка/ducking пока не подключены).

### Caption (word-by-word) — Fix 4+4b+5
- `_text_div` для caption разбивает на `<span class="kf-word" data-word-index="N">`.
- CSS: `.kf-word { opacity: 0; display: inline; }`. На `.kf-text.caption-card` **НЕТ** `backdrop-filter` — headless Chromium не композитит дочерние opacity-анимации под ним (бокс рисуется, слова невидимы). Компенсация: background `.92`, border `.28`.
- GSAP: `tl.to(sel, {opacity:1, duration:0.2})` — тайминг по длине слова (`weights = [len(w)]`), распределяется от **`start_ms = 100`** (Fix 4) до `shot.duration_ms - 300`. Причина: pipeline pad-ит WAV в КОНЕЦ (`apad`), аудио стартует с 0 → caption должен тоже. `speech_anchor.start_ms` (обычно 1200–1800) — догадка LLM, даёт лаг ~1с.
- **Fix 4b**: show/fade-событие для caption с >1 словом **пропускается** в цикле `build_composition_html` (`event_targets`). Родительский `.kf-text.caption-card` остаётся `opacity:1` (CSS default), слова анимируются через word-by-word от 0.1с. Без этого родительский `gsap.fromTo("#shot-N [data-obj='caption']", …)` держит весь caption невидимым до `start_ms`.
- **Fallback** (если нет события show/fade для caption): `tl.set(".kf-word", {opacity:1})` (было `gsap.set`) — контролируется timeline.
- **Результат**: caption виден во всех 7 сценах (было 2/7), синхронен с речью.

### Review / edit loop
- `accept`: `set_video_status(accepted)` + `add_review(accept)`.
- `reject`: `set_video_status(human_rejected)` + `add_review(reject, prompt=reason)`.
- `edit` (limit 3): `edit_script` → LLM переписывает storyboard → `_smart_rebuild` находит изменённые сцены → rebuild → `add_review(edit, prompt, response)` → снова в review.
- **`_smart_rebuild`**: сравнивает `old != new` целиком (было — только narration/visual_hint/title → баг «edit не применялся»). Покрывает goal, key_points, target_duration_ms, archetype, всё.
- **Важно:** `smart_rebuild` сбрасывает `state["scenes"][sid]` — при следующем `run` Scene Director вызывается заново для этой сцены (1 MWS). WAV тоже пересоздаётся.

### Autopilot
- `autopilot_one`: `pick (1 MWS) → transcript (0) → script (1) → run (N сцен) → review`.
- **Блокировка:** если в БД есть `status='produced'` (непроверенный ролик) — `autopilot` возвращает `blocked`, новая тема не тратится. Сначала `kadrfarm review`.
- `--no-review`: не запускает review (для Task Scheduler). `run` → `produced`, выходит.
- `--fetch`: дополнительно запустить `fetch` перед `pick`.
- `--loop`: цикл пока есть pending (accept/reject/skip/quit). `blocked` / `error` — стоп.
- `produced` устанавливается после `run`. `accepted` / `human_rejected` — из review.

### Fetch / Picker
- `fetch`: `mostPopular` × 10 регионов (US, GB, DE, FR, ES, JP, KR, IN, BR, RU) × 3 категории (27 Education, 28 Science&Tech, 26 Howto). Ограничения: `min_duration=300` (5 мин), `max_duration=1200` (20 мин), title не содержит `#shorts`, `стрим`, `let's play`, `trailer`, `official video`, `lyrics`, `music video`, `!!`, `reaction`, `prank`, `episode N`, `part N` и т.п.
- **404 по категории** (Education в RU) — пропуск, не ошибка. **403** — если все запросы упали → RuntimeError (было молчаливое `added_new=0`).
- **`pick`**: LLM-судья выбирает одну тему из `pending`. Rejected (только явно непригодные): обзоры покупок, рецепты, трейлеры, влоги, реакции, музыка, игры-прохождения, «канал закрывается». **Не rejected**: те же темы, просто проигравшие конкуренцию (остаются в pending).
- Дедуп: `title_hash` по нормализованному названию. `find_similar_accepted` — Jaccard ≥ 0.85. **Не глобальные темы, а конкретные названия роликов** (пользователь уточнил).

### Transcript
- `youtube-transcript-api 1.2.6` (1.x API: `api.list()` + `fetch()`). **1.x-совместимо** — старый 0.6x-код с `_errors` убран.
- Порядок: native-язык (ru/en/de/ja/ko/fr/es/it/pt) → auto-generated того же языка → первый попавшийся.
- `is_generated=True` — не ошибка, а факт. Сохраняется в `.json`.

### Script Writer
- LLM получает транскрипт оригинала (может быть на любом языке) + `topic_ru` + `angle_ru` + `rationale`.
- Правила: НЕ переводить оригинал, писать **свой** русский storyboard. Только факты из транскрипта. Новый угол из `angle_ru`. 4–10 сцен (гибко). `visual_hint` + `narration` + `key_points` + `archetype` + `visual_motif`.
- **Fix 1**: SYSTEM_PROMPT дополнен правилами 10 (`visual_motif`) и 11 (`archetype` + разнообразие: ≤2 подряд, ≥2 разных, финал SPLIT). JSON-пример: `visual_motif` top-level, `archetype` в каждой сцене, `target_duration_ms: 8000`. «5–10 минут» → «60–90 сек».
- Edit mode (`edit_script`): LLM переписывает storyboard по промпту человека. Возвращает полный storyboard. Save `.bak_N`.

### Схемы и данные
- `ShapeObject`: `shape_type: Literal["rect","circle","arrow","line","connector","ui"]`. **27 `ui_kind`**: phone, laptop, watch, card, list_row, toggle, chat_bubble, search_bar, badge, progress, icon, icon_grid, chart_bars, chart_line, stat_card, gauge, atom, wave, molecule, dna, timeline, clock, calendar, map_pin, coin, flow_node, infographic_ring.
- `PrimitiveObject`: `kind: Literal["primitive"]`, `primitive_type: Literal["rect","circle","ellipse","line","polyline","polygon","path"]`. Используется для нестандартных объектов (феррит, кабель, микросхема, поршень).
- `Composition.objects` — `list[Annotated[ShapeObject | TextObject | PrimitiveObject, Field(discriminator="kind")]]`.
- `Event`: `event_id`, `action` (Literal `["move","fade","scale","rotate","show","hide"]`), `target_object_id`, `start_ms`, `duration_ms`, `params` (dict).
- `Storyboard`: `title`, `visual_motif` (str, default ""), `scenes`.
- `StoryboardScene`: `scene_id`, `title`, `goal`, `target_duration_ms`, `narration`, `key_points`, `visual_hint`, `archetype: Literal["FULLSCREEN","SPLIT","FLOW","RADIAL"]` (default FULLSCREEN).
- **Events лежат в `shot.events`** (sibling of `composition`), НЕ в `shot.composition.events`. В `run.json`: `d['scenes'][sid]['plan']['shots'][0]['events']`.

### Промпты
- **`SCENE_SYSTEM_PROMPT`** — ~20 КБ, 19 правил. f-строка. **ЛЮБОЙ JSON-пример внутри — с `{{ }}`** (иначе ValueError format specifier).
- Правила 12 (развитие во времени), 14 (speech anchors + события), 18 (primitive), 19 (archetype + visual_motif) — добавлены в P0/P1a.
- Правило 12: минимум 2 события развития (`move`/`scale`/`rotate`/`fade`/`hide`) после show, в интервале 30–90% длительности. Не всё в первые 1500 мс.
- Правило 19: следовать `archetype` из storyboard: FULLSCREEN (1 крупный объект), SPLIT (2 панели), FLOW (3-4 узла + стрелки), RADIAL (центр + сателлиты). Соблюдать `visual_motif`.
- `build_scene_user_prompt` передаёт: `visual_motif`, `archetype` (текущей сцены), весь `storyboard`, цель/наррацию/key_points/visual_hint, готовые планы предыдущих сцен.

### Валидатор development events
- `_has_development_events(plan)` → True, если есть хоть одно событие `move`/`scale`/`rotate`/`hide`.
- В `make_scene_plan`: если False → `log.warning("scene s_XXX: no development events")`. **Не блокирует** (пока), только варнинг.
- **На практике**: dev-events генерятся корректно (2–4 на сцену) — подтверждено на WibWrLcy_30 и wtYsma4H_ms. P1b не нужен.

### Safety net для archetypes
- `_ensure_archetype_diversity(scenes)` в `global_director._coerce_storyboard` (Fix 2).
- Если все сцены `FULLSCREEN` (и ≥4 сцен) — распределить по паттерну `[FULLSCREEN, SPLIT, FLOW, RADIAL]`, финал = `SPLIT`.
- Если уже ≥2 разных archetype — оставить как есть (LLM справился).

---

## 5. Что было недавно сделано (хронология)

### P0 (закрыт, 19 passed)
Патч 1:
- `UnboundLocalError` в caption fallback — исправлен. Caption без `show` теперь просто `gsap.set(".kf-word", {opacity:1})`, без доступа к неопределённым `start_ms`/`end_ms`.
- `_smart_rebuild`: полное сравнение `old != new` + обработка удалённых сцен.
- `move` schema: теперь принимает `{from,to}` (и только их). `test_move_no_params` остался passed (target_size не в allowed).
- `_is_light_color`: alpha-aware — `rgba(255,95,86,0.45)` над тёмным = светлый; в панелях SPLIT тёмный текст на красном больше не появляется.
- 11 тестов в `tests/test_p0_fixes.py`.

Патч 2:
- `youtube-transcript-api>=1.0` в `pyproject.toml` `dependencies`. `pip install -e .` подтвердил.
- `create_run` в `Pipeline.run` (запись run в БД `_data/kadrfarm.db`). `run_id` в `run.json`.
- `add_review` в `review.py` — accept / reject / edit.
- `word-break: break-word` → `word-break: normal; overflow-wrap: break-word` (в ~8 местах CSS). Закрывает «Инфраструкту/ра» (рвалось посреди слова).
- `loudnorm I=-16:TP=-1.5:LRA=11` в `mux_audio`.
- `raw_dur = audio_ms + 300` (было 500).
- `scout_into_db`: если все запросы упали (requests=0 и errors) → `RuntimeError`, а не молчаливый 0.

### P1a (применён, 27 passed)
- `Storyboard.visual_motif: str = ""`.
- `StoryboardScene.archetype: Literal["FULLSCREEN","SPLIT","FLOW","RADIAL"] = "FULLSCREEN"`.
- `SCENE_DIRECTOR_VERSION = "scene-director-v3.4"`.
- `SCENE_SYSTEM_PROMPT`: правило 12 переписано (развитие во времени), правило 14 расширено (события по anchor), правило 19 добавлено (archetype), `Проверь все 19 пунктов`.
- `PRIMITIVES_BLOCK` убран как отдельная переменная; секция 18 — внутри `SCENE_SYSTEM_PROMPT` f-строки. **JSON-примеры удвоены** (`{{ }}`) — иначе ValueError.
- `build_scene_user_prompt`: добавлены `visual_motif` + `archetype` в начало prompt.
- `_has_development_events` + warning в `make_scene_plan`.
- `global_director.py`: EXAMPLE с archetype, `_coerce_storyboard` нормализует archetype (если мусор → FULLSCREEN).
- 8 тестов в `tests/test_p1_archetypes.py`. **1 падал** (тест `test_development_rule_in_system_prompt` — case-sensitive «минимум 2» vs «МИНИМУМ 2»). Фикс: `low = SCENE_SYSTEM_PROMPT.lower(); assert "развитие" in low and "минимум 2" in low`.

### P1a подтверждён + Fix 1–5 (WibWrLcy_30 rejected, wtYsma4H_ms pending/accepted)

После P1a был прогон `autopilot` на теме WibWrLcy_30 (AI-очки Gentle Monster). Обнаружено:
- `visual_motif=''`, все `archetype=FULLSCREEN` — **Script Writer не генерил эти поля** (промпт не обновлён)
- Caption-объекты есть во всех 7 сценах, но видны только в 2 (s_002, s_007), с лагом ~1с
- dev-events при этом генерились корректно (2–4 на сцену) — **P1b не нужен**

Диагностика:
- `shot.events` (sibling of `composition`) — правильный путь к событиям. `shot.composition.events` НЕ существует.
- Caption-лаг: `speech_anchor.start_ms` (LLM) = 1200–1800мс ≠ реальный WAV (стартует с 0). Плюс show-event для caption держал родителя в `opacity:0` до `start_ms`.
- Caption невидим: `backdrop-filter: blur(12px)` на `.kf-text.caption-card` — headless Chromium не композитит дочерние opacity-анимации под ним.

**Fix 1** (Script Writer prompt, `topics/script_writer.py`):
- JSON-пример: `visual_motif` (top-level), `archetype` в каждой сцене
- правило 10 (`visual_motif` — конкретный образ 2–6 слов)
- правило 11 (`archetype` + разнообразие: ≤2 подряд одинаковых, ≥2 разных, финал SPLIT)
- `target_duration_ms` пример: `8000` (было 6000) — ближе к реальному WAV
- «5–10 минут» → «60–90 сек» (опечатка старого промпта)

**Fix 2** (`_ensure_archetype_diversity` в `global_director._coerce_storyboard`):
- safety net: если все `FULLSCREEN` → распределить по паттерну `[FULLSCREEN, SPLIT, FLOW, RADIAL]` (финал SPLIT)
- если ≥2 разных archetype — оставить как есть

**Fix 4** (`hyperframes.py`, word-by-word): `start_ms = 100` (было `cap_event.start_ms`), `end_ms = max(start_ms+100, shot.duration_ms-300)`.

**Fix 4b** (`hyperframes.py`, event-цикл): пропуск show/fade для caption с >1 словом — родитель не анимируется, остаётся `opacity:1` по умолчанию.

**Fix 5** (CSS `.kf-text.caption-card`): убран `backdrop-filter: blur(12px)`. Компенсация: background `.82→.92`, border `.22→.28`.

**Проверка на wtYsma4H_ms** (ChatGPT SkyDive, 55 сек):
- `motif='светящийся курсор-сфера'` ✓
- archetypes: FULLSCREEN→RADIAL→SPLIT→FLOW→FULLSCREEN→RADIAL→SPLIT (финал SPLIT) ✓ — LLM справился сам, safety net не задействован
- Caption виден во всех 7 сценах, `data-word-index='0'` на `0.100`с, нет `fromTo` для родителя, нет `backdrop-filter` ✓
- Движение в каждой сцене (scale/move/show/hide) ✓
- Мелкие семантические огрехи (gauge=0.1 при «в десятки раз быстрее», stat_card без числа) — в P1c

---

## 6. Что делать дальше (roadmap)

### P1b — ОТМЕНЁН
`_has_development_events` возвращает `True` для всех сцен в wtYsma4H_ms и WibWrLcy_30 (2–4 dev-events на сцену). Retry не нужен. Разнообразие archetypes обеспечивается Fix 1 (правило 11) + Fix 2 (`_ensure_archetype_diversity`).

### P1c — Layout QA + семантические проверки (0 MWS, чисто Python)
Проверки перед рендером (можно как `layout_qa.py` + вызов в `pipeline.Pipeline.run`):
- bbox вне кадра (x<0, x+w>1920, y<0, y+h>1080) — skip/warn
- перекрытие bbox двух объектов > 70% — warn
- контраст (luminance diff < 0.4) — авто-fix цвета текста
- ширина текста > ширины блока — авто-уменьшение font-size или wrap
- gauge: если label/narration содержит «скор/быстр/ускор» и value < 0.5 → value = max(value, 0.85)
- stat_card: label не число (нет цифр) → warn или заменить на card/badge
- motif_sphere пересекает center_ai >50% → сдвинуть или уменьшить сферу

### P1d — Director Critic (0 MWS для MWS, если через secondary/Ollama)
- Отдельный LLM-вызов (secondary/Qwen 2.5:14b, технический):
  «Вот план сцены — есть ли развитие? если только show — верни `needs_events: true` + рекомендации».
- Если `needs_events` — retry Scene Director с feedback.
- Пока не реализован.

### P2 — потом
- **Музыка + SFX** (`KADR_MUSIC_DIR` в `.env` уже есть, mixer не использует): loop из музыки, ducking (`KADR_DUCK_DEPTH`), whoosh на переходах, SFX через `KADR_SFX_DIR`.
- **Фактчекинг**: Brave Search / SerpAPI ключ — отдельный этап: выделить проверяемые утверждения, искать подтверждения, сверять числа/даты/имена, помечать неподтверждённое для ревью. `source_refs` сейчас валидируется по факту наличия, не по соответствию.
- **Расширение тестов**: renderer, pipeline, review, audio/mixer — почти не покрыты (сейчас 27 тестов — только schemas + p0 + p1a).
- **Task Scheduler**: `schtasks /Create /SC DAILY /TN "KadrFarm-Autopilot" /TR "cmd /c cd /d D:\my_projects\KadrFarm_v2 && .venv\Scripts\kadrfarm.exe autopilot --fetch --no-review >> output\autopilot.log 2>&1" /ST 09:00 /F`. Логика: если produced → blocked, ждёт review.
- **README.md**: сейчас очень короткий, дополнить.
- **Расширение архетипов** (COMPARE, TIMELINE, GRID, DATA) — по мере появления тем.

---

## 7. Известные проблемы и подводные камни

### Критичные при работе
1. **`npx --yes hyperframes`** — без `--yes` npx виснет на «Ok to proceed?» (в subprocess prompt не виден → мнимый hang).
2. **`PRODUCER_FORCE_SCREENSHOT=true`** — без этого Chrome-путь может зависнуть. Ставится в `render_scene` перед subprocess.
3. **`subprocess.run(..., encoding="utf-8", errors="replace")`** — иначе UnicodeDecodeError на cp1251-выводе ffmpeg/npx.
4. **Pylance периодически теряет venv** (`reportMissingImports` для pydantic_settings, kadrfarm, youtube_transcript_api) — не проблема кода, `Ctrl+Shift+P` → Python: Select Interpreter → `.venv\Scripts\python.exe` → Reload Window. Или `.vscode/settings.json` с `python.defaultInterpreterPath`.
5. **f-строки с JSON**: любой JSON-пример в `SCENE_SYSTEM_PROMPT` (f-строка) должен быть с `{{ }}`. Иначе `ValueError: Invalid format specifier`. Правило: если добавляешь JSON в промпт — удвой все скобки, либо выноси в отдельную `"""` переменную.
6. **MWS credit budget**: не удаляй `run.json` без нужды (пересоздаст все N планов = N MWS). Используй `recalc --only s_XXX` для coercion-фиксов (0 MWS). `edit` стоит 1 MWS (edit_script) + N_changed MWS (Scene Director на изменённые). `--resume` не нужен — Pipeline.run **всегда** резюмит по `run.json`.
7. **Word-break**: сейчас везде `word-break: normal; overflow-wrap: break-word` — НЕ `anywhere`. Иначе «Инфраструктура» рвётся на «Инфраструкту/ра».
8. **Промпт и примеры**: `EXAMPLE_RESPONSE` в `prompts.py` — это **не тема** для копирования. Там тема «синий свет рассеивается» (нейтральный образец). Global Director EXAMPLE — «Почему небо голубое». Script Writer EXAMPLE — абстрактный «X». Не подгонять под конкретный ролик.
9. **`shot.events` (sibling of `composition`) — правильный путь к событиям.** `shot.composition.events` НЕ существует (Composition = только objects). В `run.json`: `d['scenes'][sid]['plan']['shots'][0]['events']`, не `['composition']['events']`.

### Не-блокеры (можно улучшить)
- `PyTorch was not found` — предупреждение из transformers, не влияет. Мьютить: `logging.getLogger("transformers").setLevel(ERROR)`.
- `target_duration_ms` в storyboard не используется для управления длительностью сцены. `plan.shots[].duration_ms` тоже остаётся исходной оценкой (напр. 7000 при WAV 8.22с) — pipeline использует реальную длительность WAV. События привязаны к `duration_ms` в плане, но word-by-word использует `shot.duration_ms - 300`.
- `_data/kadrfarm.db`: `runs` и `reviews` таблицы — заполняются только после P0 патча 2. Если старые runs (до P0) — они без `run_id`. После P0 нового прогона `create_run` создаст запись.
- `KADR_MUSIC_DIR` / `KADR_SFX_DIR` — не используются, музыка/ducking не подключены.
- Семантические огрехи LLM: gauge=0.1 при «в десятки раз быстрее» (s_005 wtYsma4H_ms), stat_card без числа (s_004). P1c.
- motif_sphere в s_002 (RADIAL) перекрывает center_ai (~100px). Читается как «сфера вокруг AI», не критично.
- Паузы 1.2-1.3 с — уменьшены (500→300 мс), но при длинных словах Kokoro всё ещё может паузить. Это не баг, а свойство TTS.

---

## 8. Команды-справочник

```powershell
# Активация venv (VS Code / PowerShell)
Set-Location D:\my_projects\KadrFarm_v2
.\.venv\Scripts\Activate.ps1

# Проверка окружения
kadrfarm doctor                     # ffmpeg, ffprobe, npx
python -c "from kadrfarm.config import get_settings; s=get_settings(); print(s.llm_primary_model, bool(s.llm_primary_api_key))"

# Полный autopilot (pick → transcript → script → run → review) — ~10 MWS
kadrfarm autopilot

# Autopilot с fetch и без review (для Task Scheduler) — ~10 MWS
kadrfarm autopilot --fetch --no-review

# Autopilot в цикле (пока есть pending)
kadrfarm autopilot --loop

# Только fetch (YouTube API — 0 MWS)
kadrfarm fetch --min-dur 300

# Только pick (1 MWS)
kadrfarm pick

# Только transcript (0 MWS)
kadrfarm transcript <video_id>

# Только script (1 MWS)
kadrfarm script <video_id>

# Только run (N MWS если нет планов; 0 если всё в run.json)
kadrfarm run --run-dir .\output\autopilot_<video_id> --storyboard .\output\scripts\<video_id>\storyboard.json

# Review (0 MWS: accept/reject; 1+N MWS: edit)
kadrfarm review .\output\autopilot_<video_id>
kadrfarm review --list

# Recalc — coercion без LLM (0 MWS) — после правок в scene_director.py
kadrfarm recalc .\output\autopilot_<video_id>            # все сцены
kadrfarm recalc .\output\autopilot_<video_id> --only s_006  # только одна

# История
kadrfarm history list
kadrfarm history list --status accepted
kadrfarm history list --status pending
kadrfarm history list --status produced
kadrfarm history reset-rejected    # вернуть rejected_filter → pending
kadrfarm history add --video-id X --title "..." --status accepted
kadrfarm history forget <video_id>
kadrfarm history check-duplicate "название"

# Тесты
python -m pytest tests\ -q           # 27 passed
python -m pytest tests\test_schemas.py -v
python -m pytest tests\test_p0_fixes.py -v
python -m pytest tests\test_p1_archetypes.py -v

# Проверка промптов
python -c "from kadrfarm.director.prompts import SCENE_SYSTEM_PROMPT; print('length:', len(SCENE_SYSTEM_PROMPT)); [print(a, a in SCENE_SYSTEM_PROMPT) for a in ('FULLSCREEN','SPLIT','FLOW','RADIAL','primitive')]"

# Contact sheet из final.mp4
ffmpeg -y -i output\autopilot_<video_id>\final.mp4 `
    -vf "fps=2,scale=240:-1,tile=10x14:padding=4:margin=4:color=0x101018" `
    -frames:v 1 -update 1 output\autopilot_<video_id>\contact_sheet.png

# Кадр из сцены
ffmpeg -y -ss 3 -i output\autopilot_<video_id>\scenes\s_001\render\s_001.mp4 `
    -frames:v 1 -update 1 output\autopilot_<video_id>\s_001_check.png

# Проверка run.json (motif + archetypes)
python -c "import json; d=json.load(open(r'output\autopilot_<video_id>\run.json', encoding='utf-8')); sb=d['storyboard']; print('motif:', sb.get('visual_motif')); [print(s['scene_id'], s.get('archetype')) for s in sb['scenes']]"

# Проверка events (shot.events, НЕ composition.events!)
python -c "import json; d=json.load(open(r'output\autopilot_<video_id>\run.json', encoding='utf-8')); [print(sid, [(e['action'], e.get('target_object_id'), e.get('start_ms')) for e in sh.get('events',[])]) for sid,v in d['scenes'].items() for sh in v['plan']['shots']]"

# Проверка caption в HTML (word-by-word стартует с 0.100с, без backdrop-filter)
Select-String -Path "output\autopilot_<video_id>\scenes\s_001\render\hf_project\index.html" -Pattern "data-word-index='0'|backdrop-filter"
```

---

## 9. Переменные .env (ключевые)

```dotenv
LLM_PRIMARY_BASE_URL=https://gpt.mwsapis.ru/projects/project-alexsapan/openai/v1
LLM_PRIMARY_API_KEY=<заполнено>
LLM_PRIMARY_MODEL=video-farm-gemma-4-31b-test
LLM_SECONDARY_BASE_URL=http://localhost:11434/v1
LLM_SECONDARY_API_KEY=ollama
LLM_SECONDARY_MODEL=qwen2.5:14b-instruct
LLM_PRIMARY_TIMEOUT_SECONDS=1800
LLM_SECONDARY_TIMEOUT_SECONDS=900
SEMANTIC_VISUAL_PLANNER_PROVIDER=primary
DIRECTOR_CRITIC_PROVIDER=primary
KADR_STRICT_CRITIC=0
TTS_ENGINE=kokoro
TTS_LANGUAGE=ru
TTS_SPEAKER=dima
TTS_SPEED=1.0
KOKORO_THREADS=2
KADR_MUSIC_DIR=D:\KadrFarm\data\audio\music
KADR_SFX_DIR=D:\KadrFarm\data\audio\sfx
KADR_AUDIO_CACHE=data/audio/.cache
KADR_MUSIC_LEVEL=0.16
KADR_DUCK_DEPTH=0.75
KADR_LLM_JSON_MODE=object
FFMPEG_PATH=ffmpeg
FFPROBE_PATH=ffprobe
VIDEO_WIDTH=1920
VIDEO_HEIGHT=1080
VIDEO_FPS=25
VIDEO_BITRATE=4500k
VIDEO_GOP=50
YOUTUBE_API_KEY=<заполнено>
```

Новые поля в `config.py`: `kadr_db_path: str = "_data/kadrfarm.db"`, `youtube_api_key`, `youtube_api_key_2`, `youtube_region="RU"`, `hyperframes_cmd="npx --yes hyperframes"`, `hyperframes_format="mp4"`. Свойства `db_path`, `root`, `data_dir`.

---

## 10. Ссылки

- Репозиторий: `https://github.com/PurusCode/KadrFarm` (ветка `feature/autonomous-video-engine-2` — базовая; `review/working-tree-20261214` — рабочая, откуда взят код; `main` — почти не используется).
- Старый проект: `D:\my_projects\KadrFarm` (оттуда скопированы Kokoro-runtime, TTS-адаптер, text normalization; через junction подключён `data/`).
- HyperFrames: v0.10.51 (npx).
- Kokoro-ru: `zaakirio/kokoro-ru`, ревизия `d649c57`, голос `dima`, ONNX CPU.
- YouTube Data API v3: ключ в `.env` (`YOUTUBE_API_KEY`, `YOUTUBE_API_KEY_2`).

---

## 11. Следующее действие прямо сейчас

P1a подтверждён на wtYsma4H_ms (ChatGPT SkyDive, 55 сек). Fix 1–5 применены, ролик на review.

**Прямо сейчас:**
1. `kadrfarm review .\output\autopilot_wtYsma4H_ms` → **O** (посмотреть глазами при желании) → **A** (accept).
2. Прогнать 1–2 новые темы (`kadrfarm autopilot`) для проверки стабильности P1a. Ожидание: `motif` не пустой, archetypes чередуются, caption во всех сценах синхронен с речью.
3. Если 2 темы подряд — ок → P1a стабилен → переходить к P1c (Layout QA + семантические проверки) и P1d (Director Critic).
4. Если LLM снова проигнорит `visual_motif`/`archetype` → усилить промпт (повторить требование в user-message) или добавить fallback для `visual_motif` (напр. взять из `title`).
5. P2 (музыка/SFX, фактчекинг, Task Scheduler) — после P1c.

**Известные семантические огрехи LLM** (не блокеры): gauge=0.1 при «в десятки раз быстрее», stat_card без числа, motif_sphere пересекает center_ai в s_002. Все — в P1c.

---

## 12. История проверок P1a (для контекста следующих диалогов)

| Ролик | Что проверяли | Результат |
|---|---|---|
| WibWrLcy_30 (AI-очки Gentle Monster) | P1a до Fix 1–5 | ❌ `motif=''`, 7× FULLSCREEN, caption 2/7, лаг 1.5с → rejected |
| wtYsma4H_ms (ChatGPT SkyDive) | P1a после Fix 1–5 | ✅ `motif='светящийся курсор-сфера'`, archetypes чередуются (FULLSCREEN→RADIAL→SPLIT→FLOW→FULLSCREEN→RADIAL→SPLIT), caption 7/7 синхронен, движение в каждой сцене |

Вывод: P1a работает при условии **Fix 1** (Script Writer prompt с правилами 10/11) + **Fix 2** (safety net). Если в следующем прогоне LLM снова выдаст `motif=''` или все `FULLSCREEN` — проверить, что промпт не откатился, и при необходимости усилить (повтор в user-message).
```

---

