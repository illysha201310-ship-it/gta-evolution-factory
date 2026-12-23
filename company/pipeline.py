"""Production cycle templates: turn one brief into a dependency graph of tasks."""
from . import db

CYCLE = [
    # key, agent, kind, title, deps, input
    ("trend", "trend-hunter", "trend_scan", "Тренды GTA за последние 72 часа", [],
     "Найди 5-8 актуальных тем вокруг GTA (особое внимание: запуск GTA 6). Для каждой: суть, почему сейчас, срок жизни, идея ролика. "
     "Сохрани главное через action knowledge kind=research с источниками."),
    ("lore", "lore-researcher", "research", "Факты для рубрики «Эволюция GTA»", [],
     "Собери 10 проверяемых фактов 'как было в старых GTA -> как стало' (NPC, полиция, физика авто, оружие, интерьеры, плавание, "
     "погода, анимации). Каждый — action knowledge kind=research с источником и уверенностью."),
    ("gta6", "gta6-researcher", "research", "Что официально известно о GTA 6", [],
     "Собери официально подтверждённые факты о GTA 6 (персонажи, место, механики из трейлеров, дата, платформы). "
     "Отдельно — что НЕ подтверждено. action knowledge с источниками."),
    ("comp", "competitor-analyst", "competitor", "Разбор GTA-конкурентов в Shorts/TikTok", [],
     "Найди 5-10 GTA-каналов/аккаунтов с короткими видео. Разбери форматы, хуки, длительность. Где свободная ниша? "
     "Итог — action knowledge kind=format (что работает) и kind=insight (свободные ниши)."),
    ("brief", "head-of-research", "research", "Исследовательский бриф для креатива", ["trend", "lore", "gta6", "comp"],
     "Сведи результаты отдела в бриф: 8-10 лучших фактов/углов для роликов с уверенностью и источниками, 3 главных тренда, 3 вывода о конкурентах."),
    ("ideas", "idea-generator", "ideas", "Банк идей цикла", ["brief"],
     "На основе брифа предложи 10 идей минимум из 4 рубрик. Каждая — action idea с хуком и оценками."),
    ("select", "creative-director", "select", "Отбор идей в производство", ["ideas"],
     "Выбери 2-3 лучшие идеи для производства (action select_ideas), остальные отклони или оставь. Учитывай: у нас пока НЕТ "
     "собственных записей GTA-геймплея — первая идея должна быть реализуема на графике/тексте/официальных скриншотах "
     "или требовать минимальный shot list."),
    ("script", "scriptwriter", "script", "Сценарии для одобренных идей", ["select"],
     "Напиши сценарий для каждой одобренной идеи (action script). 30-60 сек, хук 0-2 сек, повороты, финал-вопрос."),
    ("story", "storyteller", "story", "Усиление сценариев", ["script"],
     "Усиль последний сценарий каждой идеи: открытая петля, ритм, эмоция. Выдай улучшенную версию (action script)."),
    ("facts", "fact-checker", "legal", "Фактчек сценариев", ["story"],
     "Проверь каждое утверждение последних сценариев. Таблица: утверждение | TRUE/FALSE/UNVERIFIED | источник."),
    ("legal", "copyright-specialist", "legal", "Проверка авторских прав", ["story"],
     "Проверь сценарии и план кадров на риски: Rockstar policy, музыка, товарные знаки. Вердикт и меры."),
    ("policy", "platform-policy", "policy", "Проверка правил платформ", ["story"],
     "Проверь на inauthentic/reused content, рекламную пригодность, маркировку AI-голоса. Вердикт."),
    ("edl", "production-manager", "assets", "Монтажный лист и shot list", ["facts", "legal", "policy"],
     "Сделай для лучшего сценария монтажный лист в блоке ```edl {json}``` по схеме из factory/EDL_SCHEMA.md, учитывая правки "
     "фактчека/юристов. Если нужны записи геймплея — добавь в EDL сегменты type=card как заглушки и выдай точный shot list "
     "(игра, место, действие, длительность) для записи владельцем."),
    ("render", "video-editor", "render", "Рендер вертикального ролика 9:16", ["edl"], ""),
    ("qatech", "qa-tech", "qa_tech", "Технический контроль рендера", ["render"], ""),
    ("qa", "quality-assurance", "qa", "Финальный QA ролика", ["qatech", "facts"],
     "Проверь итог: соответствие сценарию, факты, читаемость, первые 8 секунд. Вердикт PASS / FIX / REJECT."),
    ("yt", "youtube-manager", "package", "Пакет публикации YouTube Shorts", ["qa"],
     "Подготовь метаданные и запроси approval kind=publish (публикация только после одобрения владельца)."),
    ("tt", "tiktok-manager", "package", "Адаптация под TikTok", ["qa"],
     "Подготовь TikTok-версию: подпись, хэштеги, рекомендации по длительности (>60 сек для Creator Rewards?), звук."),
    ("loc", "localization-lead", "localize", "Немецкая версия сценария", ["story"],
     "Адаптируй лучший сценарий на немецкий (action script lang=de)."),
    ("review", "ai-training-manager", "review_meeting", "REVIEW MEETING по итогам цикла", ["yt", "tt", "loc"],
     "Проведи разбор цикла: что получилось, что нет, повторяющиеся ошибки, что изменить, какие эксперименты. "
     "Оформи action meeting kind=review, уроки — action knowledge kind=lesson, при необходимости — prompt_change."),
    ("strategy", "ceo", "strategy", "Стратегия следующего цикла", ["review"],
     "Прочитай протокол и итоги. Поставь цели на следующий цикл (action meeting kind=strategy с decisions) и задачи COO."),
]


def create_cycle(con, title, brief="", only=None):
    pid = db.insert(con, "projects", title=title, kind="production_cycle", brief=brief)
    ids = {}
    for key, agent, kind, ttl, deps, inp in CYCLE:
        if only and key not in only:
            continue
        dep_ids = [ids[d] for d in deps if d in ids]
        full_input = (f"Бриф цикла: {brief}\n\n" if brief else "") + inp
        ids[key] = db.insert(con, "tasks", project_id=pid, title=ttl, agent_id=agent, kind=kind, input=full_input,
                             depends_on=dep_ids, priority=2, created_by="coo")
    db.log(con, "project", f"COO запустил производственный цикл «{title}» ({len(ids)} задач)", "coo")
    return pid, ids
