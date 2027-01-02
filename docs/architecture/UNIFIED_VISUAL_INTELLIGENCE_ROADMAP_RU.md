# Unified Visual Intelligence — дорожная карта и журнал прогресса

- **Версия:** 1.1
- **Дата начала ведения:** 2027-01-02
- **Связанное ТЗ:** [`UNIFIED_VISUAL_INTELLIGENCE_SPEC_RU.md`](UNIFIED_VISUAL_INTELLIGENCE_SPEC_RU.md)
- **Benchmark:** [`VISUAL_QUALITY_BENCHMARK_RU.md`](VISUAL_QUALITY_BENCHMARK_RU.md)
- **Текущая фаза:** Phase 1 — Current Architecture Inventory & Contracts
- **Общий статус:** `IN_PROGRESS`
- **Последнее обновление:** 2027-01-02 — статический аудит локального состояния выполнен; characterization tests и migration ADR впереди

> Это живой документ. Обновлять его при каждом принятом архитектурном патче, каждом benchmark-прогоне и каждом изменении критериев. Не удалять завершённые записи; добавлять дату, доказательство и коммит.

## 1. Как читать статусы

- `[x] DONE` — выполнены все критерии и приложены проверяемые доказательства.
- `[~] PARTIAL` — возможность существует, но неполная/ограничена/не прошла весь acceptance gate.
- `[ ] TODO` — не реализовано либо нет достаточных доказательств.
- `[!] BLOCKED` — есть конкретная блокирующая причина.
- `N/A` — осознанно не входит в текущий scope с указанием решения.

**Никакой пункт не становится DONE только потому, что pytest прошёл.** Для визуальных возможностей нужны real rendered evidence и соответствующая benchmark-категория.

## 2. Базовое состояние проекта на дату фиксации

| Поле | Значение |
|---|---|
| Repo | `PurusCode/KadrFarm_v2` |
| Рабочая ветка | `feature/sketch-infographic-foundation-v1` |
| Git HEAD на момент аудита | `3e578943852c5000a536cbdddf547d5222547d5b` |
| Синхронизация origin | Локальный HEAD совпадал с remote HEAD на момент создания audit bundle |
| Активный LLM provider | TeamoRouter (TR), primary-only |
| Модель Visual QA | `gemini-4-neon` по текущей конфигурации пользователя |
| Основной renderer | HyperFrames + GSAP |
| Базовая графическая стратегия | Native-first: SVG/HTML/CSS/программная графика |
| Runtime | Python 3.13.14; Pydantic 2.14.4; pytest 9.2.0; Node 24.14.1; FFmpeg 8.1.1 |
| Снимок локального Git status | 24 tracked modified entries; 227 untracked paths |

**Граница Git и локальных изменений:** HEAD `3e578943...` закрепляет коммит документации. В локальном working tree при аудите оставались многочисленные изменения и неотслеживаемые файлы кода/тестов от предыдущих установок. Аудиторский отчёт описывает фактическое локальное состояние из bundle, а не только файлы Git tree. Эти локальные изменения не были автоматически включены в GitHub. Нельзя считать, что remote branch воспроизводит весь audited code snapshot, пока code changes не будут отдельно рассмотрены и согласованно опубликованы.

**Защита рабочего дерева:** не выполнять `reset`, `clean`, `checkout`, широкое `git add .` или commit всех изменений. Для документации и будущих патчей использовать точный allowlist файлов. `.env` значения, секреты, `.venv`, media и databases не входили в audit bundle.

## 3. Снимок уже сделанного (до UVI)

### 3.1. Установленные улучшения

- `[x]` **Native Animated Explainer Direction v1.5.0.1** — установлен пользователем 2027-01-02; compile PASS; полный pytest: 235 passed; diff-check PASS. Добавлены правила native SVG/GSAP flow и fallback layout zone. Резервная копия: `_patch_backups/KadrFarm_v2_Native_Animated_Explainer_Direction_v1_5_0_1_20270102_135043`.
- `[x]` **Native Visual Polish v1.5.1.2** — установлен пользователем 2027-01-02; compile PASS; полный pytest: 252 passed; diff-check PASS. Совместимость двух старых Visual QA assertions обновлена до `2.1.0-en`. Резервная копия: `_patch_backups/KadrFarm_v2_Native_Visual_Polish_v1_5_1_2_20270102_162431`.
- `[x]` **Тестовый стенд Visual QA v1.5.1.2** — отдельный стенд подготовлен для актуального Visual QA prompt marker; запуск реального теста состоялся.

### 3.2. Что подтверждено реальным видео

- `[x]` Pipeline создал итоговый MP4 из трёх сцен, технический код завершения — 0.
- `[x]` Три сцены прошли последнюю попытку Vision QA.
- `[~]` Палитра стала согласованнее; это подтверждено проверкой кадров.
- `[~]` `s_009` показывает последовательный native SVG/GSAP FLOW, но семантическая идентичность/стилистическая однородность части иконок ещё неполная.
- `[~]` `s_010` показывает более согласованное сравнение, но Geometry QA имеет ложные срабатывания для намеренных пересечений диагональных линий; в промежуточных попытках исправления были повторы.
- `[~]` `s_001` сохраняет проблемы вложенной композиции и перекрытия/плотности элементов внутри экрана телефона.
- `[~]` Общий статус теста был `PARTIAL_REVIEW_REQUIRED`: последующие PASS не должны скрывать предыдущие неудачные попытки.
- `[ ]` Универсальность на разных темах не доказана: три сцены не заменяют межтематический benchmark.

### 3.3. Подтверждённые существующие модули

`global_director.py`, `scene_director.py`, `prompts.py`, `schemas.py`, `visual_grammar.py`, `visual_layout.py`, `composition_qa.py`, `visual_design_qa.py`, `visual_qa.py`, `visual_system.py`, `flow_diagram.py`, `hybrid_layers.py`, `mermaid_sketch.py`, `hyperframes.py`, `pipeline.py`, `critic.py`, `text_fit.py`, `numeric_evidence.py`, `autopilot.py`.

Роли, границы и ограничения этих модулей зафиксированы в `CURRENT_ARCHITECTURE_AUDIT_PHASE1_RU.md`. Не считать, что GitHub HEAD содержит все локальные code patches.

## 4. Фазы Unified Visual Intelligence

### Phase 0 — Architecture Governance & Baseline
**Статус:** `[x] DONE` — спецификация, roadmap, benchmark и правила сопровождения включены в локальный проект и опубликованы на GitHub.

- `[x]` Сформулирована цель: универсальный visual intelligence, а не патчи под отдельные сцены.
- `[x]` Зафиксированы архитектурные принципы, non-goals и acceptance rules.
- `[x]` Подготовлена исходная архитектурная карта по Git baseline.
- `[x]` Определены 12 межтематических benchmark задач и метрики.
- `[x]` Документы находятся в `docs/architecture/` локального проекта.
- `[x]` Документы опубликованы в целевой GitHub-ветке.
- `[x]` Удалённая ветка и четыре документа проверены чтением через GitHub.
- `[x]` Пользователь подтвердил локальный коммит и push.

**Доказательство:** commit `3e578943852c5000a536cbdddf547d5222547d5b` — `docs: add unified visual intelligence architecture`.

**Выход фазы:** один утверждённый spec, одна дорожная карта, один benchmark и правило обновления этих документов каждым будущим патчем.

### Phase 1 — Current Architecture Inventory & Contracts
**Статус:** `[~] PARTIAL` — статический аудит текущего локального source snapshot выполнен; Phase 1 не закрывается до ADR и characterization/round-trip tests.

**Выполнено:**

- `[x]` Получен и проверен audit bundle от 2027-01-02 18:20:03 (+03:00), 91 файл проекта.
- `[x]` Сверены ветка/HEAD и local working tree: branch `feature/sketch-infographic-foundation-v1`, HEAD `3e578943...`, 24 tracked modified files и 227 untracked paths.
- `[x]` Разделены committed Git baseline и локальные незакоммиченные изменения; remote code не объявляется идентичным audited source.
- `[x]` Составлена call graph от autopilot до final MP4/Visual QA.
- `[x]` Инвентаризированы `Storyboard`, `StyleBible`, `StoryboardScene`, `SceneCompositionPlan`, `Shot`, `Composition`, object types, `Event`, `SpeechAnchor`, `ContinuityRef`.
- `[x]` Составлена preliminary mapping table legacy contracts → `VideoIntent`/`SceneIntent`/`SceneGraph`/`DesignSystem`/`QualityReport`.
- `[x]` Зафиксированы существующие strengths, ограничения и разрозненные точки регистрации компонентов.
- `[x]` Зафиксированы риски по flat object list, закрытым mode/grammar enums, bbox geometry, разрозненному QA и sparse frame sampling.
- `[x]` Подготовлен отчёт [`CURRENT_ARCHITECTURE_AUDIT_PHASE1_RU.md`](CURRENT_ARCHITECTURE_AUDIT_PHASE1_RU.md).

**Осталось для закрытия Phase 1:**

- `[ ]` Подготовить и утвердить ADR по версионированию/миграции Storyboard → VideoIntent/SceneIntent/SceneGraph.
- `[ ]` Подготовить characterization fixtures из нескольких реально сохранённых планов/scene JSON разных поколений.
- `[ ]` Добавить round-trip tests: legacy JSON → Pydantic → canonical/compat representation → serialization.
- `[ ]` Проверить чтение старых `run.json`/scene-plan artifacts с отсутствующими новыми optional fields.
- `[ ]` Зафиксировать точный interface graph и data ownership для Pipeline, Director, Renderer Adapter и QA adapters.
- `[ ]` Подтвердить backward compatibility без изменения provider/model, `.env`, TTS и renderer.
- `[ ]` Обновить отчёт/roadmap доказательствами и только после этого закрыть Phase 1.

**Следующее действие:** ADR-UVI-005 и characterization test design. Не вводить SceneGraph в production path до утверждения migration/compatibility contract.

### Phase 2 — Intent Model & Open Strategy Registry
**Статус:** `[ ] TODO`

- `[ ]` Ввести `VideoIntent`.
- `[ ]` Ввести `SceneIntent`.
- `[ ]` Ввести версионируемый открытый registry стратегий.
- `[ ]` Ввести rationale и declared capabilities/fallbacks.
- `[ ]` Обеспечить выбор strategy без привязки к фиксированному archetype/layout.
- `[ ]` Провести тесты на минимум 8 разных benchmark задач.
- `[ ]` Обеспечить адаптацию старых сцен.

### Phase 3 — Semantic Scene Graph & Universal Composition
**Статус:** `[ ] TODO`

- `[ ]` Ввести стабильные semantic node IDs и типы узлов.
- `[ ]` Ввести отношения и группировку.
- `[ ]` Ввести VisualState/TimelineTrack.
- `[ ]` Ввести декларативные layout constraints и локальные координаты контейнеров.
- `[ ]` Разделить intentional overlap и реальное столкновение.
- `[ ]` Подключить post-render DOM/SVG bounds.
- `[ ]` Прогнать геометрию на разных benchmark категориях.

### Phase 4 — Design System, Component Registry & Continuity
**Статус:** `[ ] TODO`

- `[ ]` Создать общий реестр нативных компонент с версиями.
- `[ ]` Установить semantic icon/object mapping.
- `[ ]` Ввести role-based design tokens (цвет, типографика, spacing, surfaces, strokes, motion).
- `[ ]` Устранить обход registry стандартными модулями.
- `[ ]` Ввести continuity ledger recurring entities.
- `[ ]` Добавить component render snapshots и visual regression tests.

### Phase 5 — Narrative Motion & Renderer Adapter
**Статус:** `[ ] TODO`

- `[ ]` Ввести render adapter из Scene Graph в HyperFrames/SVG/GSAP.
- `[ ]` Обеспечить `node_id` → rendered DOM/SVG mapping.
- `[ ]` Проверять orphan/missing events и timeline states.
- `[ ]` Связать действия с речевыми anchors и смысловым прогрессом.
- `[ ]` Добавить temporal QA по нескольким точкам/интервалам сцены.
- `[ ]` Подтвердить backward compatibility старых планов.

### Phase 6 — Multi-layer Perceptual QA & Refinement
**Статус:** `[ ] TODO`

- `[ ]` Ввести единый QualityReport/QualityIssue.
- `[ ]` Связать дефект с requirement ID, node, timestamp и frame evidence.
- `[ ]` Разделить schema, composition, component, rendered geometry, perceptual, temporal, continuity и evidence QA.
- `[ ]` Ввести targeted refinement с root cause и bounded attempts.
- `[ ]` Сохранять историю каждой попытки и не занижать severity.
- `[ ]` Утвердить scoring rubric и hard gates.

### Phase 7 — Benchmark Release Qualification
**Статус:** `[ ] TODO`

- `[ ]` Реализовать repeatable harness для полного benchmark.
- `[ ]` Собирать MP4, scene plans, render manifest, contact sheets, QA issues и scores.
- `[ ]` Провести минимум два независимых прогона каждой benchmark задачи для release candidate.
- `[ ]` Достичь hard gates и score >= 80/100, ни одного измерения ниже 3.5/5.
- `[ ]` Проверить отсутствие межкатегорийных регрессий.
- `[ ]` Сформировать release decision с доказательствами.

## 5. Текущий ближайший рабочий этап

**Текущая точка:** Phase 1 — статическая карта локальной архитектуры уже зафиксирована в `CURRENT_ARCHITECTURE_AUDIT_PHASE1_RU.md`.

**Следующее действие:** ADR-UVI-005 — Additive Versioned Scene Model Migration. Нужно определить:
- schema version policy;
- canonical `VideoIntent`/`SceneIntent`/`SceneGraph` contract;
- mapping old fields → target fields;
- unknown/legacy field handling;
- compatibility behavior for old persisted plans;
- graph → legacy plan adapter and legacy plan → graph adapter;
- migration acceptance tests and rollback boundary.

После ADR подготовить characterization/round-trip tests и лишь потом переходить к Phase 2 implementation.

## 6. Decision Log

### ADR-UVI-001 — Универсальный визуальный интеллект вместо отдельных патчей
- **Дата:** 2027-01-02
- **Решение:** строить универсальные способности, а не отдельные исправления `s_001/s_009/s_010`.
- **Причина:** будущие темы потребуют разных способов объяснения — объектной анатомии, абстрактной метафоры, пространственной визуализации, истории, статистики и т.д.
- **Статус:** принято.

### ADR-UVI-002 — Сохраняем текущий renderer и provider stack
- **Дата:** 2027-01-02
- **Решение:** сохранять HyperFrames + GSAP и текущий TeamoRouter primary-only workflow; не внедрять Remotion/Motion Canvas как новые production dependencies.
- **Причина:** нужные принципы можно реализовать через промежуточную модель и адаптер без полной замены движка.
- **Статус:** принято.

### ADR-UVI-003 — Native-first visual production
- **Дата:** 2027-01-02
- **Решение:** штатная графика создаётся самой фермой из нативных компонентов/графики; стоковые фотографии не являются обязательной частью production.
- **Причина:** цель — собственный визуальный язык и автономная управляемая композиция.
- **Статус:** принято.

### ADR-UVI-004 — Benchmark не задаёт макет
- **Дата:** 2027-01-02
- **Решение:** benchmark задаёт тему, смысл и ожидаемый результат для зрителя, но не фиксирует layout/визуальную стратегию.
- **Причина:** измеряем способность режиссёра выбирать способ объяснения, а не повторять шаблон.
- **Статус:** принято.

### ADR-UVI-005 — Additive Versioned Scene Model Migration
- **Дата:** 2027-01-02
- **Решение:** новую intent/scene graph model вводить additive и versioned; не менять сразу существующие wire schemas и renderer input.
- **Причина:** текущие run/scene artifacts используют Storyboard и SceneCompositionPlan; нужно сохранить их чтение, воспроизводимость и текущий HyperFrames path.
- **Предлагаемый переход:** legacy model → canonical optional graph → adapter → current SceneCompositionPlan/HyperFrames. Обратный adapter и golden fixtures используются для чтения/проверки старых артефактов.
- **Статус:** архитектурное направление принято; точные поля/version policy требуют отдельного ADR review/acceptance.

## 7. Журнал работ

### 2027-01-02 — Baseline перед UVI
- Установлен v1.5.0.1: 235 tests passed.
- Установлен v1.5.1.2: 252 tests passed.
- Выполнен реальный тест трёх сцен.
- Выявлены нерешённые проблемы вложенной композиции, семантики пиктограмм и обработки намеренных пересечений.
- Вывод: дальнейшее развитие должно происходить на уровне общих контрактов и многотематического benchmark.

### 2027-01-02 18:20 (+03:00) — Phase 1 локальный статический аудит
- Audit bundle: `KadrFarm_v2_UVI_Phase1_Audit_20270102_182003.zip`, integrity PASS.
- Local branch/HEAD: `feature/sketch-infographic-foundation-v1` / `3e578943852c5000a536cbdddf547d5222547d5b`.
- Snapshot: 91 project files; 24 tracked modified paths; 227 untracked paths.
- Python source/test inventory: 47 source modules and 26 test modules in snapshot.
- Call graph, data contract inventory, legacy-to-target mapping and integration gaps recorded in `CURRENT_ARCHITECTURE_AUDIT_PHASE1_RU.md`.
- No full pytest or video generation was run as part of this static audit.
- Phase status: remains PARTIAL until ADR-UVI-005 is finalized and characterization/round-trip tests are added.

### YYYY-MM-DD — Шаблон следующей записи
- Requirement IDs:
- Patch/PR/commit:
- Файлы/модули:
- Tests:
- Benchmark cases:
- Real-video evidence:
- Score before/after:
- Regressions/known limits:
- Status changes:

## 8. Правила ведения дорожной карты

1. В начале каждого патча указать фазу, requirement IDs и связанные benchmark cases.
2. В конце патча обновить эту дорожную карту до передачи архива пользователю.
3. Незакрытые замечания не переносить в раздел DONE.
4. Если патч исправляет тестовый пример, указать универсальный механизм, который он улучшает.
5. Если механизм универсален только для ограниченного класса графики, явно указать область поддержки и оставшиеся категории.
6. При изменении архитектуры добавлять ADR, а не молча редактировать принятое решение.
7. Каждый benchmark run получает ID, дату, config/model fingerprint, commit/payload version и артефактный путь.
8. Сохранять исходные отчёты и историю refinement.
9. Если proof отсутствует, статус остаётся PARTIAL/TODO.
10. Этот файл обновляется в одном и том же PR/patch, который меняет реализацию.
