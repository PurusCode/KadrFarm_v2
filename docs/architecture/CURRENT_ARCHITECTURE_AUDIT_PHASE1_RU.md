# Phase 1 — Аудит фактической архитектуры KadrFarm v2

- **Версия отчёта:** 1.0
- **Дата снимка:** 2027-01-02 18:20:03 (+03:00)
- **Репозиторий:** `PurusCode/KadrFarm_v2`
- **Ветка:** `feature/sketch-infographic-foundation-v1`
- **Локальный HEAD на момент снимка:** `3e578943852c5000a536cbdddf547d5222547d5b`
- **Базовый документ:** [`UNIFIED_VISUAL_INTELLIGENCE_SPEC_RU.md`](UNIFIED_VISUAL_INTELLIGENCE_SPEC_RU.md)
- **Статус:** статический архитектурный аудит завершён; Phase 1 остаётся `PARTIAL` до characterization tests и утверждения ADR миграции.

> Отчёт основан на локальном аудиторском архиве, собранном 2027-01-02. Это анализ исходников, схем, тестов и Git-метаданных. В рамках данного аудита полный `pytest`, генерация видео и runtime-tracing повторно не выполнялись. Указанные ниже результаты прежних запусков приводятся как ранее зафиксированные пользовательские доказательства, а не как новые тесты этого аудита.

## 1. Executive summary

KadrFarm уже имеет работающий производственный конвейер и несколько хороших основ будущего Unified Visual Intelligence:

- Global Director и Scene Director разделяют уровень видео и уровень сцены.
- Storyboard и SceneCompositionPlan валидируются через Pydantic.
- Есть `visual_mode`, `visual_grammar`, StyleBible и named layout zones.
- Есть отдельные deterministic Composition QA и Visual Design QA.
- Есть текстовая подгонка, проверка количественных утверждений и speech anchors.
- Есть native SVG/GSAP FLOW для ограниченного класса простых процессов.
- Есть локальная библиотека SVG-иконок и нормализация цветов.
- Есть рендер в HyperFrames/GSAP и пост-рендер Pixel/Vision QA с ограниченным циклом visual rework.

**Главный вывод:** это не «пустая» ферма и не требует переписывания с нуля. Но сейчас это набор специализированных механизмов, соединённых через плоские scene/shot/object-модели и набор специальных ветвей. В частности, фиксированные enum-режимы, hard-coded layout logic, разнесённые component mappings и отдельные QA-форматы ограничивают возможность системно выбирать и реализовывать новые визуальные способы объяснения.

Целевое решение — не заменять HyperFrames и существующий pipeline, а постепенно ввести над ними версионируемые смысловые контракты `VideoIntent` / `SceneIntent` / `SceneGraph`, централизованные Strategy и Component Registry и единый QualityReport. Переход должен быть адаптивным и обратимо совместимым.

## 2. Объём и достоверность аудита

### 2.1. Что было получено

Аудиторский архив:

- `KadrFarm_v2_UVI_Phase1_Audit_20270102_182003.zip`
- 96 записей ZIP; проверка целостности архива прошла (`testzip = None`).
- 91 файл проекта включён в манифест.
- Около 1,09 MB исходных/текстовых/метаданных файлов.
- Включены актуальные локальные `src`, `tests`, `docs/architecture`, отдельные локальные asset specs, Git status/log/diff stats и метаданные среды.
- Все 47 Python-файлов в `src` и 26 Python-модулей тестов успешно разобраны AST-парсером при подготовке аудита.

Архив не включает значения `.env`, `.env.example`, токены/пароли, `.git`, `.venv`, `node_modules`, output/video/audio, databases, `_patch_backups`, старые patch ZIP и содержимое `.qwen`. Поэтому этот отчёт не раскрывает секреты и не утверждает ничего о содержимом исключённых файлов.

### 2.2. Git-состояние — критически важное различие

На момент сбора:

- локальная ветка: `feature/sketch-infographic-foundation-v1`;
- локальный HEAD: `3e578943852c5000a536cbdddf547d5222547d5b`;
- ветка была синхронизирована с `origin` на этот HEAD;
- отслеживаемых изменённых файлов: **24**;
- неотслеживаемых путей: **227**;
- в этих untracked-путях обнаружено **3 новых Python source-модуля** и **8 новых Python test-модулей**; остальная часть списка преимущественно относится к локальным архивам/установщикам/диагностике предыдущих работ.

Tracked code changes в diff stat: 22 source/test/config файла, примерно 2 832 добавления и 469 удалений. `.env.example` и `.gitignore` тоже локально изменены, но не были включены в аудиторский архив как содержимое.

**Следствие:** локальный код, который анализируется в этом документе, новее кода, хранящегося в Git tree коммита `3e578943...`. Этот коммит закрепляет документацию, но не содержит автоматически все локально установленные патчи v1.5.0.1/v1.5.1.2 и последующие локальные code changes. До отдельного согласованного коммита нельзя считать, что remote GitHub branch воспроизводит исследованное локальное состояние.

Никакие операции `reset`, `clean`, `checkout`, staging, commit или push не выполнялись в ходе аудита. Локальные изменения должны оставаться неприкосновенными.

### 2.3. Уровень подтверждения

| Вид вывода | Метод | Что можно утверждать |
|---|---|---|
| Наличие модулей/полей/функций | Чтение локальных файлов | Подтверждено исходниками |
| Путь вызовов | Статическое tracing по импортам/вызовам | Подтверждена архитектурная последовательность, но не каждый runtime branch |
| Pydantic contracts | Прямое чтение `schemas.py` | Подтверждены поля и validators |
| Геометрия/QA ограничения | Чтение реализации | Подтверждены алгоритмы и границы |
| Реальное визуальное качество | Ранее предоставленные MP4/QA bundle | Только ранее проверенные 3 сцены |
| Полный набор runtime-поведения | Не трассировался заново | Требует characterization tests и дополнительного запуска |

## 3. Карта производственного конвейера

### 3.1. Верхний уровень

`autopilot.py` управляет циклом topic discovery/pick → transcript → script → Pipeline → review. Для визуальной архитектуры ключевой вход начинается в `Pipeline.run`.

### 3.2. Последовательность Pipeline

```text
Topic / Script / Existing Storyboard
              |
              v
       Pipeline.run()
              |
              +--> make_storyboard()          [Global Director]
              |       |
              |       +--> Storyboard
              |
              +--> prepare_hybrid_storyboard()
              |       |
              |       +--> native FLOW spec / sketch / Peeps assets
              |       +--> Mermaid fallback for unsupported complex flow
              |
              +--> per-scene loop
                      |
                      +--> make_scene_plan()
                      |       |
                      |       +--> Scene Director
                      |       +--> coercion / normalization
                      |       +--> attach layout contract
                      |       +--> visual hierarchy and composition budget
                      |       +--> Critic and bounded planning retries
                      |
                      +--> _prepare_scene_plan()
                      |       |
                      |       +--> numeric evidence / source validation
                      |       +--> StyleBible application
                      |       +--> layout contract / text fitting
                      |       +--> Visual Design QA
                      |       +--> Composition / Geometry QA
                      |
                      +--> Kokoro WAV
                      +--> timing scale for events and speech anchors
                      +--> HyperFramesRenderer.render_scene()
                      +--> Pixel QA + rendered Vision QA
                              |
                              +--> optional bounded visual rework
                                      (preserve narration, shot IDs, audio)
              |
              +--> concatenate scene videos
              +--> mux narration/audio
              +--> final MP4
              +--> check_final_video()
```

Порядок важен: гибридные assets готовятся до Scene Director/Critic, чтобы LLM не планировала слои, которых нет в фактическом рендере. На уровне сцены существует предварительная детерминированная проверка плана, а после рендера — проверка реальных кадров. Это хорошая основа для дальнейшей архитектуры.

### 3.3. Роли модулей по фактическому коду

| Модуль | Фактическая ответственность | Наблюдение |
|---|---|---|
| `autopilot.py` | Внешний цикл темы, сценария, генерации и review | Не является визуальным движком, но задаёт жизненный цикл запуска |
| `pipeline.py` | Оркестрация storyboard → scene plans → TTS → render → QA → final MP4 | Центральный workflow; часть подготовки/QA логики находится прямо здесь |
| `director/global_director.py` | Создаёт Storyboard, visual motif, archetype/mode/grammar | Выбор визуального языка ограничен фиксированными значениями и prompt rules |
| `director/scene_director.py` | Строит композиции/shot/event, нормализует объекты, вызывает Critic, visual rework | Крупный модуль; в нём смешаны генерация, coercion, layout/hierarchy и несколько локальных правил |
| `director/prompts.py` | System/user prompts, response examples и правила сцен | Большой prompt-файл с исторически накопленными слоями правил и legacy-формулировками |
| `director/critic.py` | Плановый/текстовый Critic | Не заменяет оценку реального изображения; при некоторых нестрогих/ошибочных сценариях план может продолжить работу |
| `director/visual_qa.py` | Pixel/frame extraction, Vision QA, issue parsing/context, final QA | Пост-render perceptual QA; четыре кадра для scene-level проверки и ограниченная выборка для final video |
| `llm/schemas.py` | Pydantic модели storyboard/scene/shot/object/event/anchor | Текущая центральная схема плоская; нет единого semantic graph |
| `render/visual_grammar.py` | Выбор/разнообразие визуальной грамматики по cue-словам | Новый локальный модуль; rule/cue-based, не open strategy registry |
| `render/visual_layout.py` | Детерминированные named zones/layout contracts | Полезная основа, но режимы и зоны заданы кодом |
| `render/visual_design_qa.py` | Plan-level checks до TTS/render | Имеет ветви для flow/comparison/general modes; не универсален для ещё не существующих стратегий |
| `render/composition_qa.py` | Bounding-box composition/overlap checks | В основном plan geometry, а не фактическая DOM/SVG геометрия |
| `render/visual_system.py` | Локальная библиотека SVG icons и нормализация палитры | Хорошая foundation; не все пути создания графики используют её |
| `render/flow_diagram.py` | SVG/GSAP для простых линейных FLOW | Специализированный renderer для 2–6 узлов; не универсальный creative composer |
| `render/hybrid_layers.py` | Подготовка/кеширование sketch/Peeps/flow, dedupe и budget rules | Специализированные гибридные слои и FLOW эвристики |
| `render/mermaid_sketch.py` | Mermaid fallback для схем | Поддерживает unsupported/complex flow path |
| `render/hyperframes.py` | HTML/CSS/SVG/UI renderers/GSAP и итоговый render | Крупный монолитный renderer; менять лучше через adapter/registry, а не переписывать |
| `render/text_fit.py` | Подгонка текстовых объектов | Полезная специализированная функция, должна стать частью generic composition validation |
| `numeric_evidence.py` | Проверка источников количественных утверждений | Важный evidence contract, должен быть сохранён в новых semantic text/data nodes |

## 4. Текущие контракты данных

### 4.1. Существующая модель — что есть сейчас

| Текущая модель | Текущая роль | Ограничение для UVI |
|---|---|---|
| `Storyboard` | Заголовок, список сцен, `visual_motif`, `style_bible` | Нет явной полной video-level intent/audience/message model |
| `StyleBible` | `style_profile`, palette, character id/appearance, recurring motif | Палитра есть, но нет role-based tokens для typography/spacing/surface/stroke/motion |
| `StoryboardScene` | `goal`, duration, narration, key_points, visual_hint, archetype, visual_mode, visual_grammar, source_refs, sketch, peeps | Разные intent и strategy hints хранятся вместе; fixed Literal ограничивает открытый выбор |
| `SceneCompositionPlan` | shots + continuity_ref + render_sketch + visual_mode/grammar + layout_contract + style_bible | План рендеринга смешан с intent и частью project-level design data |
| `Shot` | shot_id, duration, composition, narration, speech_anchors, events | Хорошая временная гранулярность, но объектные связи ограничены |
| `Composition` | плоский список объектов `ShapeObject | TextObject | PrimitiveObject` | Нет дерева semantic groups / nested local coordinate spaces |
| `ShapeObject` | rect/circle/arrow/line/connector/ui; `ui_kind`, icon, label, values/items, start/end object refs | UI component kind enum закрытый; семантика часто задаётся подписью/иконкой |
| `PrimitiveObject` | SVG low-level rect/circle/ellipse/line/polyline/polygon/path | Есть произвольная графическая выразительность, но объект преимущественно anonymous primitive |
| `Event` | move/fade/scale/rotate/show/hide + target object id + generic params | Нет типизированных state tracks/property bindings/semantic transitions |
| `SpeechAnchor` | text excerpt + start/end ms + optional scene link | Полезная временная привязка речи |
| `ContinuityRef` | previous_scene_id, keep_character_ids, keep_palette | Ограниченная continuity; не хранит устойчивые объекты/состояния/визуальные отношения |

### 4.2. Ограничения, подтверждённые в схемах

- `StoryboardScene.archetype` ограничен `FULLSCREEN`, `SPLIT`, `FLOW`, `RADIAL`.
- `visual_mode` ограничен `hero`, `flow`, `comparison`, `product_ui`, `chart`, `guide`.
- `visual_grammar` ограничен восемью фиксированными строками.
- `ShapeObject.shape_type` ограничен фиксированными типами, а `ui_kind` — статическим Literal-перечнем.
- `Composition.objects` — плоский discriminated union; `object_id` должен быть уникален внутри composition.
- Connector в `ShapeObject` обязан ссылаться на существующие `start_object_id` и `end_object_id`.
- `PrimitiveObject` хранит SVG path/points и bbox, но semantic meaning отдельно не формализован.
- `Event` содержит временное действие над объектом, но `params` в основном generic dictionary.
- `StyleBible.palette` — словарь цветов; это не полный design token contract.
- `ContinuityRef` сохраняет лишь небольшой поднабор характеристик между сценами.

### 4.3. Целевая карта миграции (не реализация)

| Существующий контракт | Целевой контракт UVI | Принцип миграции |
|---|---|---|
| `Storyboard` + `visual_motif` + часть `StyleBible` | `VideoIntent` + `VideoVisualBible` | Ввести новый optional model; старые поля продолжить читать |
| `StoryboardScene.goal/key_points/narration/source_refs` | `SceneIntent` | Отделить смысловую задачу от способа изображения |
| `visual_mode` + `visual_grammar` + `archetype` | `VisualStrategySelection` / Strategy Registry | Старые значения считать legacy aliases/capability hints |
| `SceneCompositionPlan` | `SceneGraph` + compatibility render plan | Graph — canonical representation; адаптер строит существующий plan |
| `Composition.objects` | `SceneNode` / `SceneGroup` / typed edges | Перевести постепенно; не удалять плоский list до миграции сохранённых артефактов |
| `ShapeObject` / `PrimitiveObject` | semantic node + renderer payload | Сохранить низкоуровневые payloads как render details |
| `Event` + `SpeechAnchor` | `VisualState` / `TimelineTrack` / `NarrationBinding` | Дать типизированные property/action transitions поверх существующих timings |
| `layout_contract` | declarative constraints + resolved geometry | Существующие zones оставить первым backend/constraint preset |
| `StyleBible` + `_UI_RENDERERS` + CSS + icon maps | `DesignSystem` + `ComponentRegistry` | Постепенно объединить scattered definitions |
| `ContinuityRef` | `VisualContinuityLedger` | Вводить stable entity IDs и cross-scene state, старые refs маппить |
| Design/Geometry/Pixel/Vision QA dicts | `QualityIssue` / `QualityReport` | Сначала adapters; не ломать старые reporters |

**Ключевое архитектурное решение:** новый graph не должен сразу становиться обязательным wire format для всех частей pipeline. Сначала он должен быть optional, versioned и преобразуемым из/в существующие Pydantic plans. Renderer остаётся прежним.

## 5. Выбор визуальных стратегий: текущее состояние

### 5.1. Что реализовано

На момент аудита есть несколько параллельных уровней выбора:

1. Global Director prompt просит выбрать фиксированные `visual_mode`, `visual_grammar`, `archetype`.
2. `visual_layout.resolve_visual_mode()` валидирует `visual_mode`, иначе отображает legacy archetype в mode.
3. `visual_grammar.py` выводит grammar на основе cue слов/контекста и пытается повышать разнообразие сцен.
4. Scene Director prompt содержит правила по нескольким режимам/архетипам и строит конкретные объекты/события.
5. Для простого линейного FLOW есть отдельный native SVG/GSAP renderer; сложные/ветвящиеся схемы идут в Mermaid fallback.

### 5.2. Чего нет

- Нет единого registry стратегий с version/id/description/intent/capabilities/constraints/fallbacks.
- Нет формализованного rationale, почему выбран такой способ объяснения.
- Нет механизма открытого добавления стратегии без расширения Literal и нескольких if/elif ветвей.
- Нет capability-based выбора стратегии на основе требуемого визуального смысла, сложности и возможностей renderer.
- Нет доказанной свободы выбора новых стратегий на всём тематическом benchmark.

`visual_grammar.py` — полезный текущий selector/heuristic, но не следует переименовывать его в «готовый Visual Intent Engine». Это cue-based heuristic, который должен быть сохранён как один из сигналов или fallback.

## 6. Композиция и геометрия

### 6.1. Положительные основы

- `visual_layout.py` генерирует layout contract с named zones в координатах 1920×1080.
- Уже выделяются title/caption/safe_frame/main_visual/support zones, а в некоторых режимах query bar, panels, guide и др.
- Scene Director приводит объекты к frame safe boundaries и применяет hierarchy/budget rules.
- `text_fit.py` пытается помещать текст в доступную ширину/роль.
- `composition_qa.py` проверяет выход за кадр и пересечения групп объектов с учётом известных контейнеров/backplates.

### 6.2. Главные ограничения

- Layout zones выбираются из фиксированной таблицы; универсального constraint solver нет.
- Объекты в основном задаются абсолютными frame coordinates; вложенные контейнеры не имеют полной local coordinate system.
- Container/backplate exceptions частично распознают смысл вложенности эвристически.
- Geometry QA часто оперирует bounding boxes. Для `PrimitiveObject` линии/polyline/path bbox может сильно отличаться от видимой геометрии, поэтому намеренные диагональные пересечения могут давать ложные конфликты.
- Проверка пост-render DOM/SVG bounds отсутствует как единый слой истины.
- Design QA ветвится по текущим известным modes (flow/comparison/general), а не по произвольным capabilities стратегии.

### 6.3. Рекомендуемая граница

Сохранить текущие named zones как один из layout providers. Новый Universal Composition Engine должен работать над декларативными constraints:

- родитель/локальная система координат;
- relation (`inside`, `align`, `anchor`, `avoid`, `contain`, `distribute`, `connect`);
- допустимые/намеренные overlap declarations;
- min/max bounds, padding, safe insets;
- priority/importance и текстовая fit policy;
- responsive resolution в рамках заданного video frame.

В первой миграции можно разрешать эти constraints в прежние абсолютные x/y/width/height и продолжить использовать текущий renderer.

## 7. Design System и Component Registry

### 7.1. Что уже есть

- `visual_system.py` содержит семантический SVG icon mapping, aliases и palette normalization.
- HyperFrames UI renderers умеют отображать множество `ui_kind`.
- CSS и renderer поддерживают собственные HTML/SVG/GSAP графические элементы.
- `flow_diagram.py` рисует векторные native flow nodes/icons.
- `hybrid_layers.py` удаляет competing duplicate representations и регулирует budget объектов.

### 7.2. Разрыв: определения компонентов разнесены

Одни и те же concepts/aliases/renderer rules встречаются в нескольких местах:

- Pydantic `ShapeObject.ui_kind` Literal в `schemas.py`;
- `_UI_RENDERERS` и CSS classes в `hyperframes.py`;
- semantic icon paths и aliases в `visual_system.py`;
- `_kind_for_label()` и `_icon_markup()` в `flow_diagram.py`;
- prompt rules и examples в `prompts.py`/Director prompts;
- дополнительные scene-specific primitive drawings в Scene Director.

Поэтому централизованная иконка не гарантирует, что абсолютно все renderer paths используют единый компонент. Native FLOW уже имеет отдельное отображение иконок. Примитивы могут быть сгенерированы напрямую.

### 7.3. Целевой Component Registry

Реестр должен хранить как минимум:

- `component_id`, `version`, `semantic_roles`, aliases;
- входные typed props и defaults;
- renderer implementation/capability;
- geometry contract/min/max size/aspect ratio;
- design token roles;
- supported animation capabilities;
- accessibility/meaning labels;
- render snapshot/test fixture.

Именно Registry становится единым источником определения компонента; Pydantic schemas, prompts, icon resolver, flow renderer и HyperFrames должны получать совместимые идентификаторы/метаданные из общего контракта, а не поддерживать разрозненные списки.

## 8. Рендерер и производственные риски

`hyperframes.py` — крупный файл (около 132 KB в архиве), включающий CSS, UI renderers, HTML construction, SVG layers, GSAP timeline logic и вызов render backend. Это рабочий production asset, а не кандидат на немедленную перепись.

Рекомендация: создать тонкий `RendererAdapter` и постепенно вынести capability/primitive mapping, но сохранить HyperFrames как backend. Сначала adapter должен преобразовывать новый optional SceneGraph в старый SceneCompositionPlan/HTML input; потом расширять supported node types. Это позволяет не менять рендер всего проекта одновременно.

`flow_diagram.py` следует считать специализированным renderer plugin для `process_diagram` capabilities, а не основой всей универсальной композиции.

## 9. QA: фактические слои и ограничения

| Проверка | Сейчас проверяет | Ограничение |
|---|---|---|
| Pydantic schema validation | Структуру модели и часть semantic constraints | Не доказывает композиционную пригодность |
| Numeric evidence | Источники количественных claims | Не является полной provenance graph |
| Visual Design QA | Текст, роли, текущие mode-specific expectations, некоторые geometry/occupancy checks | Только известные режимы; выполняется до render |
| Composition QA | BBox overlaps, frame bounds, известные контейнеры/backplates | Не истинная vector geometry/DOM bounds |
| Critic | План/текстовые намерения | Не видит финальные rendered pixels; отдельный результат/логика |
| Pixel QA | Сигналы кадров: слишком пустой/однотонный/ошибочный рендер | Не понимает смысл картинки |
| Vision QA | Выбранные кадры, читаемость, композиция/смысл/стиль, issue evidence | Четыре кадра — разреженная выборка движения; perception и confidence требуют hard gates |
| Final Video QA | Общий ролик по небольшой выборке | Может пропустить кратковременные и переходные дефекты |

### 9.1. Основные архитектурные проблемы QA

1. Нет единого `QualityReport` и общей модели `QualityIssue`, связывающей requirement ID, node ID, кадр/время, severity, confidence, rationale, repair strategy и attempt history.
2. Plan-level и rendered-level результаты существуют отдельно.
3. Critic, Design QA, Geometry QA, Pixel QA, Vision QA и final QA применяют неодинаковые статусы и критерии.
4. Проверки geometry основаны на plan bounds, а не на фактической отрисованной геометрии.
5. Визуальная оценка опирается на ограниченную выборку кадров; нужны выборки около semantic events, начала/конца transitions и стабильных участков.
6. Нельзя позволять low confidence автоматически маскировать повторяющийся perceptual defect: hard gates должны учитывать дефект и его историю, а не только confidence.
7. Refinement history должна хранить каждый iteration, чтобы финальный PASS не стирал первую/промежуточную неудачу.

### 9.2. Уже имеющаяся сильная часть

Visual QA имеет frame extraction, labelled F1–F4, конкретные issue evidence, previous issue context и bounded visual rework. Существующий механизм требует систематизации и расширения, а не замены с нуля.

## 10. Основные архитектурные разрывы (по приоритету)

| Приоритет | Разрыв | Почему блокирует универсальность | Рекомендуемое направление |
|---|---|---|---|
| P0 | Нет `VideoIntent`/`SceneIntent` как отдельных смысловых контрактов | Intent смешан с mode/archetype/hints | Добавить versioned intent models |
| P0 | Нет canonical semantic Scene Graph | Flat list не описывает hierarchy, entity identity, state и typed relations | Optional graph + adapters |
| P0 | Strategy selection закрыт фиксированными enums/if-ветвями | Новая стратегия требует правок схем, prompt и renderer | Open Strategy Registry |
| P1 | Нет единого Component Registry | Одинаковые элементы создаются разными путями и выглядят различно | Component Registry + renderer capabilities |
| P1 | Layout contract — preset zones, не constraints | Тяжело выражать новые/нестандартные композиции | Declarative constraints + resolver |
| P1 | QA результаты не объединены | Теряется связь между дефектом и requirement/evidence/rework | QualityIssue/QualityReport adapters |
| P1 | Только четыре кадра/разреженный temporal QA | Можно пропустить визуальный дефект в промежутке | Event-aware sampling + render geometry |
| P2 | HyperFrames renderer monolith | Усложняет тестирование и поддержку новых компонентов | Adapter + incremental module extraction |
| P2 | ContinuityRef ограничен palette/characters | Нельзя сохранять состояние важных объектов/метафор | Video-wide continuity ledger |
| P2 | Test suite не является мульти-тематическим benchmark | Не доказана универсальность на будущих темах | 12-case benchmark harness |

## 10.1. Привязка аудиторских выводов к нормативным требованиям

| Наблюдение аудита | ID требования |
|---|---|
| Intent смешан с текущим способом изображения | `UVI-ARCH-001`, `UVI-ARCH-003` |
| Стратегии ограничены Literal/enums и cue rules | `UVI-PR-002`, `UVI-ARCH-004` |
| Отсутствует canonical semantic graph | `UVI-PR-005`, `UVI-PR-006`, `UVI-ARCH-005` |
| Layout presets вместо декларативных constraints | `UVI-ARCH-006`, `UVI-COMP-001`—`UVI-COMP-004` |
| Definitions компонентов разнесены по schema/renderer/prompts | `UVI-ARCH-007` |
| Design tokens и continuity неполны | `UVI-ARCH-008` |
| События/речь не объединены в типизированный timeline | `UVI-ARCH-009` |
| Renderer напрямую связан с legacy composition plan | `UVI-ARCH-010` |
| QA outputs не нормализованы в общий contract | `UVI-ARCH-011`, `UVI-ARCH-012`, `UVI-PR-009` |
| Нет запуска benchmark полного набора | `UVI-ARCH-013`, `UVI-PR-012` |

## 11. Предлагаемая целевая интеграция без переписывания

### Шаг A — Intent layer (Phase 2)

Добавить versioned optional models:

- `VideoIntent`: audience, purpose, promise/main thesis, knowledge assumptions, tone, factual evidence policy.
- `SceneIntent`: message, viewer takeaway, explanatory need, abstractness, entities, changes/causal relations, narration bindings.
- `StrategySelection`: stable strategy id, reason, capabilities requested, constraints, fallback, confidence/evidence.

Существующие `Storyboard`, `StoryboardScene`, `visual_mode`, `visual_grammar`, `archetype` остаются читаемыми. Они становятся input hints/legacy mapped fields.

### Шаг B — Scene Graph (Phase 3)

Вводить canonical graph additive:

- `SceneNode`: stable `node_id`, semantic_type, role, content/props, source refs, renderer hint/capabilities.
- `SceneGroup`: parent-child/hierarchy, coordinate space.
- `SceneRelation`: typed links (contains, connected_to, contrasts_with, transforms_to, causes, follows, annotates).
- `VisualState`: semantic state snapshot.
- `TimelineTrack`: typed property/transition changes and speech anchor binding.

Не смешивать semantic identity с конкретной SVG primitive. Один semantic node может рендериться разными backend objects.

### Шаг C — Composition adapter

Сначала graph → legacy plan adapter:
- преобразует graph nodes/groups в существующий `Composition.objects`;
- разрешает constraints в absolute pixel bounds;
- сохраняет `object_id` mapping для Events, speech anchors и QA;
- выдаёт старый формат HyperFrames input.

Старый план → graph adapter нужен для legacy artifacts и тестов round-trip. Старый renderer остаётся production backend.

### Шаг D — Component/Design registry (Phase 4)

Централизовать schema/component IDs, aliases, icon resolver, renderer capabilities, CSS design tokens, animation support и geometry contracts. Удалять duplicate mappings только после characterization tests.

### Шаг E — Unified QA adapter (Phase 6)

Существующие QA модули сначала адаптируются в единый Issue/Report envelope. Новый post-render geometry probe дополняет их; не нужно за один этап менять все алгоритмы.

## 12. Phase 1 — уже сделано и остаётся

### 12.1. Выполнено в рамках статического аудита

- `[x]` Проверена целостность аудиторского архива.
- `[x]` Подтверждены ветка/HEAD и расхождение local working tree vs committed tree.
- `[x]` Построена карта основных production modules.
- `[x]` Описан путь `autopilot → Pipeline → Global Director → hybrid preparation → Scene Director/Critic → preparation/QAs → TTS → HyperFrames → rendered QA → final MP4`.
- `[x]` Инвентаризированы основные Pydantic contracts и ограничения enums/flat composition.
- `[x]` Составлена начальная таблица old model → target UVI contract.
- `[x]` Выявлены ключевые дублирования и точки интеграции.
- `[x]` Подготовлены рекомендации по additive migration и сохранению HyperFrames.

### 12.2. Что ещё требуется для закрытия Phase 1

- `[ ]` Подготовить и утвердить ADR по версионированию/миграции Storyboard → VideoIntent/SceneIntent/SceneGraph.
- `[ ]` Подготовить characterization fixtures из нескольких реально сохранённых планов (не только новых test factories).
- `[ ]` Добавить round-trip tests: legacy JSON → Pydantic → canonical/compat representation → serialization.
- `[ ]` Проверить чтение старых `run.json`/scene plan artifacts из нескольких поколений patch, включая absent optional fields.
- `[ ]` Зафиксировать точный interface graph для `Pipeline`, `Scene Director`, `RendererAdapter`, QA adapters.
- `[ ]` Убедиться, что ни один migration step не требует менять provider/model, `.env`, TTS или renderer.
- `[ ]` После испытаний обновить Roadmap и закрыть Phase 1 только по evidence.

## 13. Следующий инженерный шаг

Не писать сразу полноценный SceneGraph и не менять production path.

Сначала выполнить две ограниченные работы:

1. **ADR-UVI-005: Additive Versioned Scene Model Migration.** Зафиксировать версионирование, mapping legacy fields, unknown field policy, validation and compatibility matrix.
2. **Characterization test package.** Использовать scrubbed legacy plans/scene JSON fixtures из уже сохранённых test examples/пользовательских результатов, покрыть parse/serialize and adapter round-trip.

Только после этого Phase 2 начинает добавлять `VideoIntent`, `SceneIntent` и open Strategy Registry. Затем Phase 3 добавляет SceneGraph поверх проверенного compatibility boundary.

## 14. Риски и меры защиты

| Риск | Защита |
|---|---|
| Потеря старых run artifacts | Optional versioned fields; legacy readers; golden fixtures |
| Одновременное изменение prompt/schema/renderer | Миграция небольшими слоями и адаптерами |
| Разрастание новых enums под каждую стратегию | Strategy Registry с capabilities; enums оставить только для legacy |
| Дублирование компонентов | Единый registry и compatibility aliases |
| Ухудшение текущего pipeline | Golden tests и benchmark regression before/after |
| QA false positives/quality laundering | Explicit severity rules, repeated evidence, no silent demotion |
| Случайный commit пользовательских локальных файлов | Точечный staging; каждый patch содержит allowlist файлов |
| Изменение provider/settings | Не входит в scope; `.env` и TR config остаются untouched |

## 15. Вывод

Фактическая база уже содержит значительную часть производственных примитивов. Проблема не в отсутствии очередного типа диаграммы, а в отсутствии единого уровня смысла и семантической модели, который связывает режиссёрское решение, объекты, компоненты, геометрию, движение и качество.

Поэтому последовательность работ следующая:

**Intent → Open Strategies → Semantic Scene Graph → Universal Composition → Component/Design Registry → Renderer Adapter → Unified Perceptual QA → Multi-topic Benchmark.**

Новый слой не должен вытеснить существующий pipeline сразу. Он должен постепенно стать canonical model, а HyperFrames/GSAP и текущие QA модули будут подключены через проверяемые адаптеры.

**Phase 1 статический аудит — завершён. Phase 1 целиком — ещё не закрыт.**
