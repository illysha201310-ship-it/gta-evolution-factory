# TECHNICAL ARCHITECTURE

```
┌──────────────────────────── DASHBOARD (dashboard/) ────────────────────────────┐
│ index.html + app.js + city.js (изометрический HQ)  ←→  server.py (stdlib, 127.0.0.1:8777) │
└──────────────────────────────────────┬─────────────────────────────────────────┘
                                       │ SQL only (read) + owner actions (approve/kill/cycle)
┌──────────────────────── data/company.db (SQLite WAL) ──────────────────────────┐
│ agents · agent_prompts(versioned) · projects · tasks(DAG) · events · ideas ·   │
│ scripts · videos · metrics · finance · knowledge · approvals · meetings ·      │
│ experiments · tools · settings(budget, kill_switch, runtime_health)            │
└───────▲───────────────────────────▲──────────────────────────────▲─────────────┘
        │                           │                              │
 company/orchestrator.py     company.py (CLI)               factory/ (local agents)
  - runnable(): deps+free     - init/cycle/run/health        - render.py  EDL → 9:16 mp4
  - build_prompt(): role v#   - approve/reject/rollback      - audio.py   edge-tts + SFX + bed
    + memory + upstream       - metrics import / finance     - graphics.py брендинг (Pillow)
  - runtime adapter           - session runtime: prompt/     - handlers.py render · qa_tech ·
  - apply_actions() →           start/complete                 assets_scan
    permissions.check_action  - backup / kill
        │
 company/runtimes.py  ── claude_cli (haiku/sonnet/opus по tier) · codex_cli · gemini_cli
                         · claude-subagent (интерактивная сессия)  ← заменяемо через settings
```

## Ключевые решения
| Требование | Реализация |
|---|---|
| Оркестрация агентов | `orchestrator.py`: очередь по приоритету, зависимости (DAG), не больше одной задачи на агента, `max_parallel_llm` |
| Общая база | SQLite (WAL) — один файл, бэкап одной командой, без сервера |
| Очередь задач | таблица `tasks` (queued → running → done/failed/blocked); упавшая зависимость блокирует потомков |
| Хранение результатов | `tasks.output` + структурированные таблицы (ideas/scripts/videos/knowledge) + файлы `output/video_NNNN/` |
| Журнал событий | `events` — каждое изменение статуса, действие, блокировка, решение владельца |
| Мониторинг | дашборд (опрос раз в 3 с), `company.py health` проверяет рантаймы реальным запросом |
| Обработка ошибок | исключения не роняют оркестратор; задача → failed с трассировкой; повтор с увеличением attempts; ретраи TTS |
| Контроль расходов | `cost_usd`/`tokens` по задачам; `monthly_budget_usd` (по умолчанию 0: только бесплатные и подписочные рантаймы) |
| Резервное копирование | `company.py backup` (SQLite online backup) → `backups/ДАТА/` |
| Заменяемость моделей | агенты знают только tier (fast/balanced/deep); рантайм выбирается настройкой `default_runtime` |
| Протокол агентов | markdown-ответ + блок ```actions [...]``` с типизированными действиями; всё проходит `permissions.py` |
| Версионирование инструкций | `agent_prompts` (proposed → active → archived), `company.py rollback AGENT VERSION` |

## Видеопайплайн
EDL (JSON, `factory/EDL_SCHEMA.md`) → для каждого сегмента: TTS (с таймингами слов) → длительность = max(голос + 0.35 с, min) → видео (card: панорама фона + проявление текста; compare: два клипа 1080×960 vstack + плашки THEN/NOW + VS; clip: размытая подложка + кадр) → concat → аудио: голос + whoosh на склейках + hit + синт-подложка с sidechain-приглушением → loudnorm −14 LUFS → ASS-субтитры (группы по 3 слова, подсветка текущего слова, не пересекают склейку) → бренд-плашка + прогресс-бар → H.264/AAC faststart → обложка. Нет кадра в медиатеке → честная плашка «НУЖНА ЗАПИСЬ» плюс пункт в shot list.

## Запуск
```
python company.py init
python dashboard/server.py            # HQ: http://127.0.0.1:8777
python company.py cycle "Название" "Бриф"
python company.py run --loop          # после `claude login`
```
