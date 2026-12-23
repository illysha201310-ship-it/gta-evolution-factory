# GTA EVOLUTION — автономная AI-медиакомпания

## Быстрый старт
1. **Штаб-квартира:** двойной клик `START_HQ.bat` → откроется http://127.0.0.1:8777
2. **Включить автономную работу агентов (один раз):** в терминале выполнить `claude login`, затем запустить `RUN_COMPANY.bat`
3. **Записи геймплея** класть в `media/inbox/` — Asset Librarian разложит их в медиатеку
4. **Решения** (публикации, траты, новые агенты, смена инструкций) — вкладка «Одобрения»

## Команды
```
python company.py status
python company.py cycle "Название" "Бриф"     # новый производственный цикл (21 задача)
python company.py run --loop                  # оркестратор
python company.py approvals | approve ID | reject ID
python company.py metrics youtube.csv         # импорт реальных метрик
python company.py backup | kill on|off | rollback AGENT VER | registry
python -m factory.render path/edl.json        # рендер ролика по монтажному листу
```

## Структура
```
company/     ядро: db, orchestrator, runtimes, permissions, roster (38 должностей), pipeline
factory/     видеофабрика: render, audio (TTS/SFX/музыка), graphics (бренд), handlers (локальные агенты)
dashboard/   HQ: server.py + index.html/app.js/city.js
docs/        стратегия, организация, архитектура, KPI, безопасность, дорожная карта, аудит
data/        company.db (вся память компании)
media/       inbox → library, sfx
output/      готовые ролики video_NNNN/final.mp4 + cover.jpg + edl.json
workspace/   промпты и ответы агентов (прозрачность)
```
