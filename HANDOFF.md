# KadrFarm_v2 — Handoff для продолжения разработки

**Дата снимка:** 25 декабря 2026
**Рабочая директория:** `D:\my_projects\KadrFarm_v2`
**Python:** 3.13.14 (`.venv`)
**GitHub:** https://github.com/PurusCode/KadrFarm_v2 (main, 55 tests passed)
**Статус:** P0 закрыт. P1a/P1e/P1f работают. 4 ролика accepted. P1c/P1d/P2 в планах. Ждём review ChatGPT на 5-сценном ролике.

---

## 1. Что такое KadrFarm

Локальная фабрика русскоязычных объясняющих видео (explainer, 60–180 сек, 1920×1080, 25 fps) для RuTube / VK Video / Дзен.

**Цель:** автономный цикл — каждый день брать одну популярную тему YouTube, писать по ней **свой** русский сценарий с новым углом, собирать видео (Kokoro Dima + HyperFrames/GSAP + FFmpeg) и останавливаться на human-review. После accept/reject — следующая тема.

**Важно про MWS:** creative calls (pick, script, scene director, critic) идут **только** на MWS primary (`https://gpt.mwsapis.ru/projects/project-alexsapan/openai/v1`, модель `video-farm-gemma-4-31b-test`). Ollama (`qwen2.5:14b-instruct`) — только для технических задач, не для creative. Никакого fallback creative→secondary нет — это принципиально. **Critic тоже на primary** (через `creative_json`, не `technical_json`).

---

## 2. Где мы сейчас

| Что | Статус |
|---|---|
| End-to-end конвейер (`autopilot`) | ✅ работает (7 циклов: iOS 27.3, кабели, Amazon, WibWrLcy_30, wtYsma4H_ms, q6PdVeLyAss, gDui2Yjezmo) |
| Принятых роликов в БД | **5** (QIq5o1WIHJ4, crMTI7UnSQk, wyPtH_RDynw, gDui2Yjezmo, **U1Z_RHUaY0M** — iOS 27.3) |
| Rejected | WibWrLcy_30, wtYsma4H_ms, q6PdVeLyAss, Ul-U9UNQOuY |
| Pending тем | ~5–8 |
| Pytest | **55 passed** (8 schemas + 11 p0_fixes + 8 p1_archetypes + 1 hyperframes_js + 9 critic + 8 ui_new + 10 ui_comic) |
| P0.1–P0.3 (rescale, validation, brand names) | ✅ закрыт |
| P1a (Director Critic) | ✅ подтверждён (severity-based should_retry, re-critique, координаты в _summarize_object) |
| P1e (3 новых ui_kind: browser_window, video_editor, desktop_screen) | ✅ 33 ui_kinds |
| P1f MVP (комикс-стиль: sound_bubble, panel_frame, character, kinetic text) | ✅ работает |
| **P1f2 Comic Engine v1** (StyleBible + speech_balloon, sfx_burst, narration_box, speed_lines, halftone_bg + character poses 5 × emotions 7) | ✅ **подтверждён** на U1Z_RHUaY0M (4/5 сцен с character/narration_box/halftone_bg/kinetic/panel_frame) |
| P1c (Layout QA) / P1d (multi-anchor speech sync) | ❌ в планах |
| P2 (музыка, фактчекинг, Task Scheduler) | ❌ потом |
| GitHub | ✅ https://github.com/PurusCode/KadrFarm_v2 (main, 2 коммита) |

**gDui2Yjezmo (Кризис NVIDIA, 63 сек, 25.8 MB)** — accepted (baseline), но пользователь не доволен стилем — привёл к P1f (комикс-стиль).

**Ul-U9UNQOuY (iOS 27.3: Siri AI, 15 сек, 2-сценный тест)** — rejected. Найдено 3 проблемы:
1. Badge `iOS двадцать семь точка три` (SD развернул цифры из-за rule 17) → Fix 1
2. `panel_frame` label перекрывает содержимое → Fix 2 (bg-rect, CSS flex-start, coercion)
3. Слишком маленькие ролики → Fix 3 (6–8/10–14/14–20 сцен, narration 18–30 слов)

**Новый ролик с 5 сценами** (после Fix 1+2+3) — pending. Пользователь: «Результат уже лучше». Ждём review ChatGPT.

---

## 3. Архитектура
Topic Scout → Topic Picker (LLM, 1 MWS)
→ Transcript Fetcher (0 MWS)
→ Script Writer (LLM, 1 MWS) — storyboard
→ Scene Director (LLM, 1 MWS/сцену) — plan
→ Director Critic (LLM, 1 MWS/сцену) — alignment score
→ retry с feedback при score<0.7 или critical issue
→ re-critique после retry
→ Kokoro TTS (0 MWS)
→ HyperFrames + GSAP (0 MWS)
→ FFmpeg (0 MWS) — concat + loudnorm −16 LUFS + AAC
→ Human Review (accept/reject/edit до 3 итераций)

text

**Ключевые файлы (`src/kadrfarm/`):**
config.py — Settings (pydantic-settings, .env)
cli.py — CLI: run, doctor, fetch, history, pick, transcript, script, review, recalc, autopilot
pipeline.py — Pipeline.run (P0.1 rescale events под WAV)
autopilot.py — autopilot_one
review.py — review_run + _smart_rebuild
recalc.py — recalc_run (0 MWS coercion)
topics/
scout.py, picker.py, transcript.py
script_writer.py — Fix 1 (visual_motif убран, archetype), P0.3 (brand names латиницей)
director/
global_director.py — make_storyboard + _ensure_archetype_diversity
scene_director.py — make_scene_plan + coercion + P0.2 (event validation)
prompts.py — SCENE_SYSTEM_PROMPT (v3.5, 19 правил, без visual_motif, 30 ui_kind → 33)
critic.py — CRITIC_SYSTEM_PROMPT (v3, координаты, severity, should_retry),
critique_scene, format_critic_feedback, CRITIC_THRESHOLD=0.7
llm/
client.py — creative_json (primary only), technical_json (with fallback)
schemas.py — 33 ui_kind, TextObject.role + "kinetic", ShapeObject.emotion
tts/ — Kokoro адаптер
render/
hyperframes.py — build_composition_html + 33 ui_kind renderers + P0.1 captions
audio/mixer.py
history/db.py

text

**Данные:** `_data/kadrfarm.db`, `output/transcripts/`, `output/scripts/<id>/storyboard.json`, `output/autopilot_<id>/` (run.json, final.mp4, scenes/)

---

## 4. Ключевые технические решения

### LLM
- **creative_json**: primary only. **Critic тоже использует creative_json** (не technical_json!) — согласованно с политикой «Critic влияет на качество → только самый сильный MWS».
- **technical_json**: primary → secondary (Ollama) — для не-творческих задач (пока не используется).
- MWS timeout: 1800 s primary, 900 s secondary.
- `KADR_LLM_JSON_MODE=object` → `response_format={"type":"json_object"}`.

### P0.1 — rescale events под реальную длительность WAV (pipeline.py)
После TTS:
```python
ratio = new_duration / old_duration
for ev in shot.events:
    ev.start_ms = int(ev.start_ms * ratio)
    ev.duration_ms = max(50, int(ev.duration_ms * ratio))
    if ev.start_ms + ev.duration_ms > new_duration:
        ev.duration_ms = max(50, new_duration - ev.start_ms)
for anchor in shot.speech_anchors:
    anchor.start_ms = int(anchor.start_ms * ratio)
    anchor.end_ms = int(anchor.end_ms * ratio)
shot.duration_ms = new_duration
persist в run.json после каждого шота. Причина: pipeline использует реальную длительность WAV (audio-first), а events привязаны к plan.duration_ms (оценка LLM). Без rescale — события в хвосте не срабатывают.

P0.2 — валидация events не выходят за duration_ms (scene_director._coerce_shot)
После _coerce_event:

python
if ev["start_ms"] < 0: ev["start_ms"] = 0
if ev["start_ms"] >= shot_duration_ms: ev["start_ms"] = max(0, shot_duration_ms - 500)
if ev["start_ms"] + ev["duration_ms"] > shot_duration_ms: ev["duration_ms"] = max(50, shot_duration_ms - ev["start_ms"])
Клипуем с warning. Работает и в make_scene_plan, и в recalc.

P0.3 — бренды латиницей (script_writer.py, правило 11)
В narration (TTS) — кириллица допустима для произношения.

В title, key_points, visual_hint — латиница (ChatGPT, OpenAI, iOS).

Сомнительные названия (корейский ASR выдал «스카이라이» → SkyLive вместо Skydive) — LLM ставит [?], _extract_brand_names() печатает список для ручной проверки перед run.

Правило 5 «без цифр» в key_points НЕ применяется к брендам с версией (iOS 27.3, iPhone 16, GPT-4) — это отдельно уточнено в prompt.

Director Critic (P1a) — director/critic.py
Архитектура:

CRITIC_SYSTEM_PROMPT (v3) — координаты x/y/w/h, severity per issue, should_retry, критерий вложенности (phone с chat_bubble внутри ≠ placeholder), исключения для комикс-элементов

_summarize_object — id, x, y, w, h + kind-specific (ui_kind, label, subtitle, icon, value, state, items_count)

_summarize_plan — shots + objects + events (action/target/start_ms)

critique_scene(llm, storyboard, scene_index, plan) → CriticResult(score, should_retry, issues, suggestions, raw)

CRITIC_THRESHOLD = 0.7

format_critic_feedback(critic) — форматирует issues с [SEVERITY] префиксом

Логика в make_scene_plan:

python
if critic_retries_used < max_critic_retries:
    critic = critique_scene(...)
    if not critic.should_retry and critic.score >= CRITIC_THRESHOLD:
        return plan  # OK
    critic_retries_used += 1
    messages.append(format_critic_feedback(critic))
    continue  # retry SD

# после retry — recheck
recheck = critique_scene(...)
if not recheck.should_retry and recheck.score >= CRITIC_THRESHOLD:
    return plan
log.warning("recheck still ...")
# kadr_strict_critic=0 → accept, =1 → raise
Severity levels:

critical — зритель НЕ поймёт тезис (narration про 2 часа → gauge 90% без сравнения; phone с пустым screen; placeholder вместо видео). → score ≤ 0.55, should_retry=True

major — детали смазаны (2 способа, показан 1; только show-события; эмодзи вместо конкретной иконки). → score ≤ 0.75

minor — косметика. → score 0.70–0.84, should_retry=False

Исключения (НЕ placeholder): character, sound_bubble, panel_frame, TextObject role="kinetic" — комикс-элементы (программный SVG/CSS, не эмодзи). Если narration спокойный, а в плане 5 sound_bubble — major, но НЕ placeholder.

Стоимость: 1 MWS на критику + 1 MWS на retry SD + 1 MWS на re-critique = +3 MWS на сцену в худшем случае. При 7 сценах — 14–21 MWS (vs 7 без Critic).

P1e — 3 новых ui_kind (render/hyperframes.py + prompts.py)
browser_window — окно браузера: tab + адресная строка + content. label = заголовок вкладки, subtitle = URL, icon = favicon. Для тем про ChatGPT/OpenAI, веб-сервисы, «видит экран».

video_editor — видеоредактор: toolbar + preview frame + timeline. label = проект, subtitle = badge на preview, icon = эмодзи внутри preview, items = клипы. Для «монтаж», «обрезка», «редактор».

desktop_screen — рабочий стол: icon_grid + taskbar + clock. items = иконки, label = placeholder поиска. Для хука про ПК, «рабочий стол», «много окон».

Итого 33 ui_kind (было 30, +3 P1e, +0 P1f — sound_bubble/panel_frame/character добавлены, но kinetic — это role TextObject).

P1f — комикс-элементы (render/hyperframes.py + prompts.py)
sound_bubble — органический пузырь «БАХ!», «ОЙ!», «ВЖУХ!» с толстой чёрной обводкой, наклоном, цветом (жёлтый/красный/синий). label = текст звука, color. Для кульминаций.

panel_frame — толстая чёрная рамка 8px + тень 6px (как комикс-панель). label = заголовок, subtitle. В _is_bg_rect → всегда bg-layer (label сверху, дети ниже coercion-сдвигом на 90px).

character — SVG-персонаж (голова-круг, тело-прямоугольник, брови/рот по emotion). 5 эмоций: neutral, happy, surprised, worried, scared. label = имя. Для реакций «пользователь удивлён», «человек vs ИИ».

TextObject role="kinetic" — текст с толстой чёрной обводкой (-webkit-text-stroke: 6px), uppercase, наклоном (-3deg). Default size 96-140, default color #ffdd55. Для «НЕЕЕТ!», «ВОТ ЭТО ДА!».

Coercion для panel_frame:

_is_bg_rect → panel_frame всегда в bg-layer (z-index 1, под children)

CSS .kf-ui-panel-frame → justify-content: flex-start; padding-top: 14px (label сверху)

_coerce_shot → дети сдвигаются вниз, если oy < py + label_zone (60px если нет subtitle, 90px если есть)

Fix 1+2+3 после Ul-U9UNQOuY (iOS 27.3, 2-сценный тест)
Fix 1 (prompts.py rule 17): бренды с версией (iOS 27.3, GPT-4, iPhone 16) — латиница + цифры, «без цифр» не применяется к названиям.

Fix 2 (hyperframes.py + scene_director.py): panel_frame → bg-layer, CSS flex-start, coercion сдвиг детей.

Fix 3 (script_writer.py): сцены 6–8 (простая) / 10–14 (средняя) / 14–20 (сложная), narration 18–30 слов, правило 4b «глубина раскрытия» (не перечисление фактов, а история: хук → контекст → механика → почему → примеры → риски → контраст → вывод), target_duration_ms default 12000.

HyperFrames (рендер)
npx --yes hyperframes — --yes обязателен

### P1f2 Comic Engine v1 (25–27.12.2026)

**Проблема:** ChatGPT review после 5-сценного теста: Comic Engine = набор accents, не полноценный комикс. Нет StyleBible, нет речи персонажей, нет взрывных звуков, character только 5 эмоций и 1 поза.

**Что добавлено:**
- `StyleBible` (schemas.py) — style_profile, palette, character_id, recurring_motif. Передаётся в storyboard + build_scene_user_prompt.
- 5 новых ui_kind → 38 total: `speech_balloon` (хвост внизу слева), `sfx_burst` (16-зубая звезда), `narration_box` (comic caption box), `speed_lines` (horizontal/vertical/diagonal), `halftone_bg` (Ben-Day dots, density 0.3–1.0).
- `character`: emotion расширен (angry, thinking) → 7; `pose` новое поле (stand, pointing, hands_up, crossed, working) → 5. Итого 7×5=35 комбинаций (было 5).
- `direction` новое поле ShapeObject (для speed_lines).
- `_is_bg_rect`: + `halftone_bg`, `speed_lines` → bg-layer; `_render_ui` для bg-layer UI (было только `_shape_div`).
- Prompt rules: 2c (narration_box), A4 catalog (5 новых ui_kind), rule 20 (STYLE_BIBLE contract, comic-mode подсказки).
- Critic prompt: extended exceptions (character poses/emotions, speech_balloon, sfx_burst, narration_box, speed_lines, halftone_bg).

**Баг при preview:** `.kf-ui-character`, `.kf-ui-speech-balloon`, `.kf-ui-sfx-burst`, `.kf-ui-speed-lines` имели `position: relative;` — переопределяло `.kf-ui { position: absolute }` → элементы шли по диагонали (flow + offset). Fix: удалить `position: relative;` в 4 классах + `.kf-ui { position: absolute !important; }`.

**Проверка на U1Z_RHUaY0M (iOS 27.3, 5 сцен после trim):**
- Script Writer выдал 11 сцен (было 7) — Fix 3 (глубина) работает
- P0.1 rescale: 10000→7600, 12000→9320, 15000→8680, 12000→9240, 15000→9200 — всё в пределах WAV
- Critic 4/5 OK (0.88/0.82/0.78/0.82); s_004 retry 0.62→0.62 (false-positive на connectors)
- Comic elements: halftone_bg ×3, narration_box ×4, character ×4 (poses: stand/pointing/working; emotions: thinking/happy), kinetic ×1 («Тридцать два»), panel_frame ×2 (s_005 SPLIT)
- speech_balloon / sfx_burst = 0 — правильно для этой темы (Health Age — не диалог)
- character 200–220px — норма (min 120–220 из rule 17)

**Fix A (connector false-positive в Critic):**
- `_summarize_object`: для `shape_type in ("arrow","line","connector")` → `x/y/w/h = None`, `connector_from/to = start/end_object_id`, `_note = "connector: line from start/end centers; x/y/w/h not used"`.
- CRITIC_SYSTEM_PROMPT: абзац «ВАЖНО ПРО КОННЕКТОРЫ» — «x/y/w/h=80/80/0/0 — это НОРМАЛЬНО для коннекторов».
- Причина: Critic видел `arrow_1 x=80 y=80 w=0 h=0` → считал «невидимо» → score 0.62 → retry впустую. Реальные координаты коннектора рендерер строит из центров `start_object_id`/`end_object_id`.

**Fix C (rule 17 character):**
- «emotion — ЛИЦО (брови, рот). pose — РУКИ. ❌ emotion="pointing", pose="happy". ✅ emotion="happy", pose="pointing".»
- Причина: SD в s_004 сделал `emotion='pointing'` (Pydantic → ValidationError → retry → SD исправил). Уточнение предотвращает повтор.

**Tests:** 78 passed (было 55 — +23 для P1f2: StyleBible ×3, speech_balloon/sfx_burst/narration_box/speed_lines/halftone_bg ×11, character poses/emotions ×6, _UI_RENDERERS ×1, _is_bg_rect ×2).

**Review:** U1Z_RHUaY0M → accepted (5-й accepted).

**Что остаётся не закрытым (на потом):**
- character в углу отдельно от main object — Critic не ловит (формально character есть). P1c / layout QA.
- speech_balloon / sfx_burst — пока не использованы (0 в этом ролике). Ок для Health Age.
- ChatGPT review на новом 11-сценном ролике (пока нет).

PRODUCER_FORCE_SCREENSHOT=true — ставится в render_scene

subprocess.run(..., encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)

Cache: hash HTML → .s_XXX.html_hash

GSAP: assets/gsap.min.js копируется в hf_project/gsap.min.js

JS SyntaxError fix — _action_to_gsap (move)
БЫЛО (баг, ломал всю сцену): {x:58px, y:-54px} — невалидный JS → <script> не парсится → window.__timelines не создаётся → сцена статична + caption невидим
СТАЛО: {x:"58px", y:"-54px"} — значения px в кавычках
Тест: tests/test_hyperframes_js.py::test_move_gsap_has_quoted_px (регрессия)
Правило: любое значение с юнитами (px, deg, %) в GSAP объекте — в кавычках. Числа без юнитов ({x:58}, {scale:1.2}) — ок (GSAP интерпретирует x/y как px).

Caption word-by-word (Fix 4+4b+5)
start_ms = 100 (Fix 4 — привязка к WAV с 0, не к speech_anchor.start_ms)

skip show-event для caption с >1 словом (Fix 4b — родитель не анимируется, остаётся opacity:1)

без backdrop-filter на .kf-text.caption-card (Fix 5 — headless Chromium не композитит дочерние opacity-анимации под ним)

tl.set(".kf-word", {opacity:1}) как fallback

visual_motif — УДАЛЁН (Fix C1+C2)
Scene Director prompt: убран «Соблюдать visual_motif» из правила 19, правило 20 (motif-as-accent) удалено

Script Writer prompt: visual_motif убран из JSON-примера, правило 10 удалено

Storyboard.visual_motif в schema остаётся (default ""), не заполняется

Coercion _coerce_shot Fix A2 — safety net: если LLM сам нарисует «сфера/sphere/motif» → уменьшить до 140px, обнулить label, сдвинуть в угол при overlap >20%

Причина: Scene Director интерпретировал «следуй motif» как «нарисуй объект в каждой сцене». Сфера 300×300 перекрывала ChatGPT/gauge/label. Archetype + development events + caption уже решают проблему «однообразия+статики» без motif.

Тайминг
Длительность шота = WAV + 300 мс, округление до frame_ms (1000/fps = 40)

pad_wav_to_duration — apad=whole_dur — pad в КОНЕЦ, WAV стартует с 0

target_duration_ms в storyboard — ориентир, не управляет длительностью (всегда от WAV)

Аудио
mux_audio: -af loudnorm=I=-16:TP=-1.5:LRA=11, -c:a aac -b:a 128k -ar 44100

KADR_MUSIC_DIR/KADR_SFX_DIR — есть в .env, mixer НЕ использует (P2)

Autopilot / Review
autopilot_one: pick→transcript→script→run→review

produced → autopilot blocked (сначала review)

--no-review — для Task Scheduler

smart_rebuild сбрасывает state["scenes"][sid] — SD вызывается заново при run (1 MWS)

Edit limit 3 итерации

Schemas
33 ui_kind: phone, laptop, watch, card, list_row, toggle, chat_bubble, search_bar, badge, progress, icon, icon_grid, chart_bars, chart_line, stat_card, gauge, atom, wave, molecule, dna, timeline, clock, calendar, map_pin, coin, flow_node, infographic_ring, browser_window, video_editor, desktop_screen, sound_bubble, panel_frame, character

TextObject.role — добавлено "kinetic"

ShapeObject.emotion — Literal["neutral","happy","surprised","worried","scared"] | None

Events в shot.events (sibling of composition), НЕ shot.composition.events

Промпты — f-строки
ЛЮБОЙ JSON-пример в SCENE_SYSTEM_PROMPT (f-строка) должен быть с {{ }} (иначе ValueError: Invalid format specifier). Правило: если добавляешь JSON в prompt — удвой скобки, либо вынеси в отдельную """ переменную.

Safety net archetype diversity
_ensure_archetype_diversity в global_director._coerce_storyboard — если все сцены FULLSCREEN и ≥4 сцен → распределить по [FULLSCREEN, SPLIT, FLOW, RADIAL], финал SPLIT.

5. Что было недавно сделано (хронология)
P0 (закрыт, 19 passed)
Патч 1 — caption fallback UnboundLocalError, _smart_rebuild полное сравнение, move schema {from,to}, _is_light_color alpha-aware, 11 тестов.

Патч 2 — youtube-transcript-api>=1.0, create_run в Pipeline, add_review, word-break: normal; overflow-wrap: break-word, loudnorm −16, raw_dur = audio_ms+300, scout_into_db RuntimeError при 0 requests.

P1a (27 passed)
Storyboard.visual_motif, StoryboardScene.archetype, SCENE_DIRECTOR_VERSION = "scene-director-v3.4"

Правило 12 (развитие во времени), 14 (speech anchors), 18 (primitive), 19 (archetype)

_has_development_events + warning

8 тестов test_p1_archetypes.py

P1a подтверждён + Fix 1–5 (WibWrLcy_30 rejected, wtYsma4H_ms)
Fix 1: Script Writer prompt — visual_motif, archetype, target_duration_ms 8000, «60–90 сек»

Fix 2: _ensure_archetype_diversity

Fix 4/4b/5: caption (start_ms=100, skip show-event, без backdrop-filter)

Проверено на wtYsma4H_ms: motif='светящийся курсор-сфера', archetypes чередуются, caption 7/7

JS SyntaxError fix + Fix A2/B + P0.1–P0.3 (23.12.2026)
JS SyntaxError в _action_to_gsap (move): {x:58px} → {x:"58px"}. Тест test_hyperframes_js.py.

Fix A2 (coercion): motif-объекты (label содержит «сфера/sphere/motif») → ≤140px, label=None, угол при overlap>20%

Fix B (coercion): gauge semantic — HIGH_KW («скор/быстр/эффективн») + value<0.5 → 0.9; LOW_KW + value>0.5 → 0.1

P0.1 (pipeline.py): rescale events под реальную длительность WAV

P0.2 (scene_director._coerce_shot): валидация events не выходят за duration_ms

P0.3 (script_writer.py): правило 11 про бренды латиницей, _extract_brand_names + warning перед run

P1a Critic — 3 итерации (24.12.2026)
v1 (critic.py с координатами, но без severity): ручной тест s_005 ZMH → score 0.85 (должно было быть 0.45). Critic пропустил placeholder (два circle с текстом «Размытие лица»).

v2 (severity-based, should_retry, re-critique): s_005 → 0.45, s_001 → 0.45 ✓. Но на q6PdVeLyAss все 7 сцен = 0.55 (floor из «≥3 issues → ≤0.55»).

v3 (финальная): убран floor, добавлено per-issue severity (critical/major/minor), should_retry=True только при critical или 2+ major. Координаты в _summarize_object. Критерий вложенности (phone с chat_list внутри ≠ placeholder).

Проверка v3: s_001 q6PdVeLyAss (phone с icon_grid внутри) → score 0.82, should_retry=False, 1 minor issue ✓.

Проблемы при применении:

test_critic.py 5 фейлов из-за несогласованности с make_scene_plan (старая версия с "; ".join(critic.issues) вместо dict, без should_retry, без re-critique). Заменён make_scene_plan целиком.

Дубликат class CriticResult в critic.py (первый без should_retry, второй с ним). Убран первый.

P1e — 3 новых ui_kind (24.12.2026)
browser_window, video_editor, desktop_screen

schemas.py: Literal +3 значения → 30 ui_kind

hyperframes.py: CSS + 3 renderer + _UI_RENDERERS +3

prompts.py: rule 17 → catalog A2 «Окна и рабочие столы» + «КАТАЛОГ (30 примитивов)»

tests/test_ui_new.py — 8 тестов

Total 41 passed

P1f MVP — комикс-стиль (25.12.2026)
schemas.py: ui_kind +3 (sound_bubble, panel_frame, character) → 33; ShapeObject.emotion; TextObject.role + "kinetic"

hyperframes.py: CSS (sound, panel-frame, character, kinetic), 3 renderer, _text_div ветка kinetic

prompts.py: rule 2b (kinetic text), catalog A3 (комикс-элементы)

tests/test_ui_comic.py — 10 тестов

Total 55 passed

Preview: output/p1f_preview.html — 5 персонажей + 3 звука + panel + kinetic

Проблема при preview: seek(4.0) = конец шота → scene-fade opacity 1 → чёрный экран. Fix: .scene-fade { display: none !important; } + seek(2.0) (до fade-out в 3.85с).

Fix 1+2+3 после Ul-U9UNQOuY (25.12.2026)
Fix 1 — iOS 27.3 не разворачивается в «двадцать семь точка три»

Fix 2 — panel_frame overlap: bg-layer, CSS flex-start, coercion

Fix 3 — размер ролика: 6–8/10–14/14–20 сцен, narration 18–30 слов, глубина раскрытия

trim_storyboard.py — тестирование на 2–5 сценах

GitHub repo PurusCode/KadrFarm_v2 — main, 2 коммита (initial + assets/gsap.min.js)

Critic prompt — исключения для комикс-элементов (character/sound_bubble/panel_frame/kinetic — не placeholder)

6. Что делать дальше (roadmap)
P1c — Layout QA + семантические проверки (0 MWS)
bbox вне кадра — skip/warn (частично есть в _coerce_object)

перекрытие bbox > 70% — warn

контраст (luminance diff < 0.4) — авто-fix

ширина текста > ширины блока — авто-уменьшение font-size

gauge semantic (уже Fix B) — расширить на narration

stat_card без числа → warn

motif_sphere пересекает center_ai >50% → сдвинуть/уменьшить

P1d — multi-anchor speech sync (большой блок)
Scene Director генерит несколько speech_anchors (по 1 на смысловой фрагмент)

События привязываются к anchor.start_ms

После TTS — re-sync (найти где произносится «календарь» → сдвинуть события)

Реализация: второй этап pipeline после WAV → эвристика по тексту или LLM

P2 — потом
Музыка + SFX: loop, ducking, whoosh, SFX

Фактчекинг: Brave Search / SerpAPI — сверка чисел/дат/имён

Расширение тестов: pipeline, renderer, review, audio/mixer

Task Scheduler: schtasks /Create /SC DAILY /TN "KadrFarm-Autopilot" /TR "..." /ST 09:00 /F

README.md — дополнить

Расширение архетипов: COMPARE, TIMELINE, GRID, DATA

Character v2: больше эмоций (angry, laughing, thinking, confused), жесты, разные цвета одежды

Comic transitions: слайд/зум между «панелями» (сцена = панель)

Halftone background: точечный паттерн как в старых комиксах

Speech bubble с хвостом: chat_bubble в комикс-стиле

7. Известные проблемы и подводные камни
Критичные
npx --yes hyperframes — без --yes npx виснет

PRODUCER_FORCE_SCREENSHOT=true — ставится в render_scene

subprocess.run(..., encoding="utf-8", errors="replace", stdin=DEVNULL)

Pylance периодически теряет venv — не проблема кода. Ctrl+Shift+P → Select Interpreter → .venv\Scripts\python.exe → Reload Window. Или pyrightconfig.json с reportMissingImports: "none". Это не блокер — pytest работает.

f-строки с JSON: {{ }} в любом JSON-примере внутри f-строки

MWS credit budget: не удалять run.json без нужды. recalc --only s_XXX (0 MWS) для coercion-фиксов. Critic стоит 1 MWS на сцену (даже OK) + 1 MWS на retry SD + 1 MWS re-critique.

word-break: normal; overflow-wrap: break-word (НЕ anywhere)

EXAMPLE_RESPONSE — не тема для копирования, абстрактный образец

shot.events (sibling of composition), НЕ shot.composition.events

GSAP значения с юнитами — в кавычках: {x:"58px"} не {x:58px}

panel_frame label сверху — не перекрывает содержимое (Fix 2 — _is_bg_rect + CSS justify-content: flex-start + coercion сдвиг на 90px)

iOS 27.3 / GPT-4 — НЕ транслитерировать (Fix 1 — rule 17 имеет исключение)

visual_motif удалён — не возвращать! Если хочется «связности» — через character (один персонаж во всех сценах)

Не-блокеры
PyTorch was not found — безвредно (transformers)

target_duration_ms не управляет длительностью — только ориентир

KADR_MUSIC_DIR/KADR_SFX_DIR — не используются

Семантические огрехи LLM: gauge 0.1 при «быстрее» (Fix B ловит), stat_card без числа (P1c), motif_sphere пересекает center_ai (P1c)

Паузы Kokoro 1.2–1.3с (уже 300мс pad, но TTS может паузить на длинных словах)

— перед > в PowerShell: <id> — это плейсхолдер, не глиф

Critic + retry при score<0.7: 1 MWS даже если план OK (Critic вызывается всегда при max_critic_retries >= 1). Это цена quality gate.

Recheck после retry: +1 MWS на каждую retry-сцену (нужно для контроля улучшения)

При kadr_strict_critic=0: recheck <0.7 → accept + warning (не блокирует). При =1: raise.

8. Команды-справочник
powershell
# Активация venv
Set-Location D:\my_projects\KadrFarm_v2
.\.venv\Scripts\Activate.ps1

# Проверка окружения
kadrfarm doctor

# Полный autopilot — ~15–20 MWS
kadrfarm autopilot

# Autopilot --no-review (для Task Scheduler)
kadrfarm autopilot --fetch --no-review

# Поэтапно
kadrfarm pick                        # 1 MWS
kadrfarm transcript <id>             # 0 MWS
kadrfarm script <id>                 # 1 MWS (печатает brand names warning)

# Тестировать на N сценах (trim storyboard)
python trim_storyboard.py output\scripts\<id>\storyboard.json 5
kadrfarm run --run-dir .\output\autopilot_<id>_5sc --storyboard .\output\scripts\<id>\storyboard_5scenes.json

# Run (N MWS если нет планов; + Critic 1 MWS/сцену + retry)
kadrfarm run --run-dir .\output\autopilot_<id> --storyboard .\output\scripts\<id>\storyboard.json

# Review
kadrfarm review .\output\autopilot_<id>
kadrfarm review --list

# Recalc — coercion без LLM (0 MWS)
kadrfarm recalc .\output\autopilot_<id>
kadrfarm recalc .\output\autopilot_<id> --only s_006

# Тесты
python -m pytest tests\ -q                        # 55 passed
python -m pytest tests\test_critic.py -v          # 9
python -m pytest tests\test_ui_comic.py -v        # 10 (P1f)
python -m pytest tests\test_ui_new.py -v          # 8 (P1e)
python -m pytest tests\test_hyperframes_js.py -v  # 1 (JS SyntaxError)

# Проверка промптов
python -c "from kadrfarm.director.prompts import SCENE_SYSTEM_PROMPT; s=SCENE_SYSTEM_PROMPT; [print(k, ':', k in s) for k in ('browser_window','video_editor','desktop_screen','sound_bubble','panel_frame','character','kinetic')]"

# Проверка Critic prompt (v3 + комикс-исключения)
python -c "from kadrfarm.director.critic import CRITIC_SYSTEM_PROMPT; s=CRITIC_SYSTEM_PROMPT; [print(k, ':', k in s) for k in ('PLACEHOLDERS','character','sound_bubble','should_retry')]"

# Preview P1f (комикс-элементы)
python output\preview_p1f.py
# → открыть output\p1f_preview.html в Chrome (Ctrl+F5 hard reload)

# Contact sheet
ffmpeg -y -i output\autopilot_<id>\final.mp4 `
  -vf "fps=2,scale=240:-1,tile=10x14:padding=4:margin=4:color=0x101018" `
  -frames:v 1 -update 1 output\autopilot_<id>\contact_sheet.png

# Кадр из сцены
ffmpeg -y -ss 4 -i output\autopilot_<id>\scenes\s_001\render\s_001.mp4 `
  -frames:v 1 -update 1 output\autopilot_<id>\s_001_check.png

# Проверка run.json
python -c "import json; d=json.load(open(r'output\autopilot_<id>\run.json', encoding='utf-8')); sb=d['storyboard']; print('motif:', repr(sb.get('visual_motif'))); [print(s['scene_id'], s.get('archetype'), '|', s['title']) for s in sb['scenes']]"

# Проверка events (shot.events!)
python -c "import json; d=json.load(open(r'output\autopilot_<id>\run.json', encoding='utf-8')); [print(sid, [(e['action'], e.get('target_object_id'), e.get('start_ms')) for e in sh.get('events',[])]) for sid,v in d['scenes'].items() for sh in v['plan']['shots']]"

# Проверка комикс-элементов и новых ui_kind в плане
python -c "import json; d=json.load(open(r'output\autopilot_<id>\run.json', encoding='utf-8')); [print(sid, [(o.get('ui_kind') or o.get('role')) for sh in v['plan']['shots'] for o in sh['composition']['objects'] if o.get('ui_kind') in ('character','sound_bubble','panel_frame','browser_window','video_editor','desktop_screen') or o.get('role')=='kinetic']) for sid,v in d['scenes'].items()]"

# Проверка Critic-файлов в recovery
Get-ChildItem output\autopilot_<id>\recovery\scene_director\ -Filter "*critic*" | Select-Object Name

# Проверка caption в HTML
Select-String -Path "output\autopilot_<id>\scenes\s_001\render\hf_project\index.html" -Pattern "data-word-index='0'|backdrop-filter"

# Ручной тест Critic на конкретной сцене (1 MWS)
python -c "import json; from kadrfarm.llm.client import LLMClient; from kadrfarm.llm.schemas import Storyboard, SceneCompositionPlan; from kadrfarm.director.critic import critique_scene; d=json.load(open(r'output\autopilot_<id>\run.json', encoding='utf-8')); sb=Storyboard.model_validate(d['storyboard']); plan=SceneCompositionPlan.model_validate(d['scenes']['s_001']['plan']); llm=LLMClient(); r=critique_scene(llm, sb, 0, plan); print('score:', r.score, 'should_retry:', r.should_retry); [print(' ', it['severity'], '|', it['text']) for it in r.issues]"

# История
kadrfarm history list
kadrfarm history list --status accepted
kadrfarm history list --status produced
kadrfarm history reset-rejected
9. Переменные .env (ключевые)
dotenv
LLM_PRIMARY_BASE_URL=https://gpt.mwsapis.ru/projects/project-alexsapan/openai/v1
LLM_PRIMARY_API_KEY=<заполнено>
LLM_PRIMARY_MODEL=video-farm-gemma-4-31b-test
LLM_SECONDARY_BASE_URL=http://localhost:11434/v1
LLM_SECONDARY_API_KEY=ollama
LLM_SECONDARY_MODEL=qwen2.5:14b-instruct
LLM_PRIMARY_TIMEOUT_SECONDS=1800
LLM_SECONDARY_TIMEOUT_SECONDS=900
SEMANTIC_VISUAL_PLANNER_PROVIDER=primary
DIRECTOR_CRITIC_PROVIDER=primary      # "primary" = Critic через MWS (creative_json); "none" = отключён
KADR_STRICT_CRITIC=0                  # 0 = soft (accept even if recheck<0.7); 1 = raise
TTS_ENGINE=kokoro
TTS_LANGUAGE=ru
TTS_SPEAKER=dima
TTS_SPEED=1.0
KOKORO_THREADS=2
KADR_MUSIC_DIR=D:\KadrFarm\data\audio\music   # не используется (P2)
KADR_SFX_DIR=D:\KadrFarm\data\audio\sfx       # не используется (P2)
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
YOUTUBE_API_KEY_2=<опционально>
YOUTUBE_REGION=RU
config.py: kadr_db_path, youtube_api_key, youtube_api_key_2, youtube_region, hyperframes_cmd="npx --yes hyperframes", hyperframes_format="mp4", director_critic_provider, kadr_strict_critic.

10. Ссылки
GitHub (текущий): https://github.com/PurusCode/KadrFarm_v2 (main, Private)

Старый GitHub: https://github.com/PurusCode/KadrFarm (ветки feature/autonomous-video-engine-2, review/working-tree-20261214)

Старый проект локально: D:\my_projects\KadrFarm (Kokoro runtime, TTS, text normalization; junction data/)

HyperFrames: v0.10.51 (npx)

Kokoro-ru: zaakirio/kokoro-ru (d649c57), голос dima, ONNX CPU

YouTube Data API v3 — ключ в .env
11. Следующее действие прямо сейчас
Пользователь запустил 5-сценный ролик после Fix 1+2+3 — «результат уже лучше». Отдаёт ChatGPT на ревью.

Ждём:

Ревью ChatGPT на 5-сценном ролике (pending)

По результатам ревью — что ещё починить (стиль/семантика/сюжет)

После ревью — возможные ветки:

Accept — тема подходит, идём в P1d (multi-anchor speech sync)

Reject + новый ролик — если есть конкретные баги

P1c — Layout QA (если ChatGPT снова укажет на семантику)

Character v2 — если пользователь захочет больше эмоций/жестов

Приоритет следующих задач (если всё ок):

P1c (Layout QA) — 0 MWS, косметика

P1d (multi-anchor speech sync) — большой, но качественный скачок

P2 (музыка/SFX, Task Scheduler) — автоматизация

12. История проверок
Ролик	Что проверяли	Результат
WibWrLcy_30	P1a до Fix 1–5	❌ rejected (motif='', 7×FULLSCREEN, caption 2/7, лаг 1.5с)
wtYsma4H_ms	P1a после Fix 1–5	❌ rejected (стал лучше, но сцена/семантика слабая)
q6PdVeLyAss	P1a Critic v1 (без координат)	❌ rejected (Critic ругал пустой phone, SD не мог выполнить feedback)
Ul-U9UNQOuY	iOS 27.3, 2-сценный тест	❌ rejected (badge spelled, panel_frame overlap, слишком короткий)
gDui2Yjezmo	Кризис NVIDIA, 63 сек, 7 сцен	✅ accepted (baseline, но стиль tech-schematic не понравился)
5-сценный новый	Fix 1+2+3	pending review ChatGPT
Вывод: P0 + P1a + P1e + P1f — работают. Стиль (комикс) введён. Ждём ChatGPT feedback на 5 сцен.