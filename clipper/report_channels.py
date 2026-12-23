"""Листы Excel «Каналы» (все каналы фабрики: почта, ниша, очередь, цифры, статус) и «Заработок» (все виды дохода)."""
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from company import db

TZ = ZoneInfo("Europe/Berlin")

# почта → каналы (ручной реестр; цифры подтягиваются из yt_stats_{slot})
CHANNELS = [
    ("…10", "OBSCURA: THE SYNDICATE", "obscura", "EN", "технологии / расследования (свои длинные → Shorts)", "работает"),
    ("…10", "Vice City Daily → GTA 6 Theories", "us2", "EN", "теории с озвучкой (NPC — ИИ, мифы) на кадрах трейлеров", "ПАУЗА: клипы 0 просмотров; образец теории готов"),
    ("…10", "ZXC Moments → Дота Угар", "dota1", "RU", "Dota 2: Nix, Старый Бог, ZXCURSED, Solo, Owl, Rostik (без рекламы)", "работает; баннер новый, имя/аватар — в Studio"),
    ("…11", "Chat Went Crazy", "en2", "EN", "GTA 6 клипы стримеров", "ПАУЗА до ~05.12 (спам-фильтр)"),
    ("…11", "GTA 6 Unseen", "us3", "EN", "GTA 6: секреты, пасхалки, баги", "работает"),
    ("…11", "GTA 6 Theories RU / Пасхалки (план)", "—", "RU", "теории и пасхалки с озвучкой", "ждёт подтверждения телефона"),
    ("…12", "Chat Went Crazy fun", "en", "RU", "GTA 6 клипы (12 роликов → 8 просмотров)", "ПАУЗА: канал не показывают; после телефона — RU-имя и новая ниша"),
    ("…12", "GTA 6 Приколы", "ru2", "RU", "GTA 6: баги, NPC, угар (не Бустер)", "работает"),
    ("…12", "резерв (план)", "—", "RU", "по итогам теста теорий", "ждёт подтверждения телефона"),
    ("новая", "GTA 6 Theories (план)", "—", "EN", "теории заговора, мифы, «NPC — это ИИ», жертвоприношения", "нужна почта/телефон"),
    ("новая", "GTA 6 Пасхалки (план)", "—", "RU", "пасхалки, фичи, скрытые детали, мифы", "нужна почта/телефон"),
]

INCOME = [
    ["Playerok «Клипы» (баннер)", "TikTok, Instagram Reels (YouTube НЕТ)", "за просмотры ролика с баннером",
     "ролик от 50 000 просмотров (акция «мидролл»); баннер весь ролик, ≥1/6 экрана; RU-контент для СНГ",
     "зарегистрированы 19.11, привязан TikTok; ролики ~100 просмотров → 0 ₽", "нужен RU TikTok/Reels + баннер на весь ролик"],
    ["GGsel и др. маркетплейсы (баннерка)", "TikTok/Shorts — уточнять", "за просмотры с баннером",
     "условия у каждого свои", "не подключено", "найти бота/менеджера программы, сравнить ставки"],
    ["Content Rewards (кампании стримеров)", "YouTube Shorts, TikTok, Reels, X", "пул или $ за 1000 просмотров",
     "ролик от 500–1000 просмотров, сдать в первые 30 мин; пул от 400–750K суммарно",
     "вступили: Kai, LACY, Clix, YourRAGE; сдано 4 ролика", "сдавать каждый ролик стримера кампании"],
    ["Монетизация YouTube (YPP)", "YouTube Shorts", "доля рекламы Shorts",
     "1 000 подписчиков + 10 млн просмотров Shorts за 90 дней; с 01.02.2027 для новых — 20 млн",
     "далеко", "успеть войти до 01.02.2027 хотя бы одним каналом"],
    ["Партнёрки с продаж (Playerok CPS, Где Слон?, Admitad)", "ссылка в описании/закрепе", "% с покупки (1–15%)",
     "переходы и покупки по ссылке", "не подключено", "зарегистрироваться в CPA-сети, ссылка в описания"],
    ["Ключи GTA 6 / игры (Eneba, G2A, Kinguin — партнёрки)", "ссылка в описании EN-каналов", "% с продажи ключа",
     "аудитория США; переходы", "не подключено", "проверить условия, ссылка в описания EN"],
    ["Прямая реклама в каналах", "все", "фикс за интеграцию", "нужны просмотры и подписчики", "рано", "после 10K+ подписчиков"],
]


def _stats(con, slot):
    vids = json.loads(db.setting(con, f"yt_stats_{slot}") or "[]") if slot != "—" else []
    pub = [v for v in vids if v.get("status") == "public"]
    views = sum(v.get("views", 0) for v in pub)
    best = max(pub, key=lambda v: v.get("views", 0), default=None)
    sm = json.loads(db.setting(con, f"yt_sched_map_{slot}") or "{}") if slot != "—" else {}
    fut = []
    for v in sm.values():
        if v and v[0].isdigit():
            try:
                t = datetime.fromisoformat(v.replace("Z", "+00:00"))
                if t.timestamp() > time.time():
                    fut.append(t.astimezone(TZ).strftime("%d.%m %H:%M"))
            except Exception:
                pass
    return len(pub), views, (f"{best['title'][:40]} — {best['views']}" if best else ""), ", ".join(sorted(fut)[:4])


def add_sheets(wb, con, table, Font, F):
    add_empire(wb, con, Font, F)
    add_invest(wb, Font, F)
    add_potential(wb, Font, F)
    add_scout(wb, con, Font, F)
    ws = wb.create_sheet("Каналы", 4)
    rows = []
    for mail, name, slot, lang, niche, status in CHANNELS:
        n, views, best, fut = _stats(con, slot)
        rows.append([mail, name, lang, niche, status, n, views, best, fut, "2 Shorts/день"])
    table(ws, ["Почта", "Канал", "Язык", "Ниша", "Статус", "Опубликовано", "Просмотров", "Лучший ролик",
               "Ближайшая отложка (DE)", "Лимит"], rows, [8, 24, 6, 44, 30, 12, 12, 40, 30, 14])
    for i, (_, name, slot, *_r) in enumerate(CHANNELS, 2):
        if slot in URLS:
            ws.cell(i, 2).hyperlink = URLS[slot]
            ws.cell(i, 2).font = Font(name=F, size=10, color="0563C1", underline="single")
    k = len(rows) + 3
    ws.cell(k, 1, "Правила: не больше 2 Shorts в сутки на канал; у каждого канала своя очередь (без дублей); "
                  "каналы одной почты — разные ниши. Новые каналы на почтах …11/…12 — после подтверждения телефона.") \
        .font = Font(name=F, size=10, italic=True)
    wi = wb.create_sheet("Заработок", 5)
    table(wi, ["Источник", "Площадки", "Как платят", "Условия", "Сейчас у нас", "Что сделать"], INCOME,
          [32, 28, 22, 50, 38, 40])
    wi.cell(len(INCOME) + 3, 1, f"Обновлено {datetime.now(TZ).strftime('%d.%m %H:%M')}. Главное: Playerok платит только за "
                                "TikTok/Reels от 50K просмотров; на YouTube деньги — Content Rewards и монетизация (до 01.02.2027).") \
        .font = Font(name=F, size=10, italic=True)


# ── Лист «Потенциал дохода»: сценарии по источникам, ставки редактируемые (жёлтые), суммы — формулы ──
URLS = {"ru2": "https://www.youtube.com/channel/UC3pOrHjG3P2vw8IZzlnScnQ", "us3": "https://www.youtube.com/channel/UC8Qhu4JIS1YQEIt88bCW_qQ",
        "us2": "https://www.youtube.com/channel/UCP38FT1worUrMiGlOgvyz-w", "dota1": "https://www.youtube.com/channel/UCWaefm8DFf9TVp7W8Ol5tjw",
        "obscura": "https://www.youtube.com/channel/UCITXIqSv8Q91eSDGeguev7Q"}

# источник, как платят, ставка € за 1000 просмотров (или за единицу), база ставки, просмотров/мес: старт / рост / хит, когда реально, ссылка
POTENTIAL = [
    ("1. Баннеры Playerok (TikTok/Reels RU)", "за ролик от 50K просмотров с баннером", 0.0, "ставку дал бот — впиши в жёлтую ячейку",
     0, 300_000, 2_000_000, "сразу, как RU TikTok/Reels наберут 50K", "https://t.me/playerokclips_bot"),
    ("1. Content Rewards (кампании стримеров)", "$ за 1000 просмотров, пул кампании", 1.0, "ставка у каждой кампании своя (оценка)",
     20_000, 300_000, 1_500_000, "сразу: сдавать каждый ролик стримера кампании", "https://www.contentrewards.com"),
    ("2. YouTube Shorts — монетизация (YPP)", "доля рекламы в ленте Shorts", 0.06, "RPM Shorts $0.02–0.20 (AIR, 274 канала)",
     0, 3_000_000, 15_000_000, "после входа в YPP; с 01.02.2027 новым нужно 20 млн Shorts/90 дн", "https://support.google.com/youtube/answer/72851"),
    ("2. TikTok Creator Rewards (EN/DE аккаунт)", "за просмотры роликов > 1 мин", 0.5, "оценка $0.4–1 за 1000 квалиф. просмотров",
     0, 500_000, 3_000_000, "10K подписчиков + 100K просмотров за 30 дн", "https://www.tiktok.com/creator-academy/en/article/creator-rewards-program"),
    ("3. Лонги GTA EN (Unseen) — реклама", "реклама в длинных роликах, аудитория США", 3.0, "RPM gaming US ~$2–5 (AIR, 1of10)",
     0, 200_000, 1_000_000, "после YPP: 1000 подписчиков + 4000 ч (с 01.02.2027 — 8000 ч)", "https://air.io/en/youtube-glossary/what-is-youtube-rpm-full-breakdown"),
    ("3. Лонги GTA RU (Приколы) — реклама", "реклама в длинных роликах, СНГ", 0.4, "оценка: РУ-реклама в разы дешевле США",
     0, 300_000, 1_500_000, "после YPP", "https://support.google.com/youtube/answer/72851"),
    ("3. Лонги OBSCURA (тех/ИИ, США)", "дорогая реклама: технологии", 6.0, "оценка: тех/ИИ выше гейминга (1of10 по нишам)",
     0, 100_000, 600_000, "после YPP", "https://www.1of10.com/blog/youtube-cpm-rpm-by-niche/"),
    ("4. Партнёрки: ключи игр (Eneba и др.)", "% с покупки по ссылке в описании", 0.3, "≈ € на 1000 просмотров при 0,1% переходов в покупку (оценка)",
     10_000, 300_000, 1_500_000, "сразу после регистрации в партнёрке", "https://www.eneba.com/affiliate"),
    ("4. Прямая реклама / интеграции", "фикс за упоминание", 0.0, "после 10K+ подписчиков, впиши цену",
     0, 0, 0, "после 10K подписчиков", "https://www.youtube.com/creators/"),
]


def add_potential(wb, Font, F):
    from openpyxl.styles import Alignment, PatternFill
    ws = wb.create_sheet("Потенциал дохода", 2)
    head = ["Источник (1 баннеры · 2 монетизация · 3 лонги · 4 прочее)", "Как платят", "€ за 1000 просм. (меняй)", "Откуда ставка",
            "Просмотров/мес: старт", "рост", "хит", "€/мес: старт", "€/мес: рост", "€/мес: хит", "Когда реально", "Ссылка"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(name=F, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F2937")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    yellow = PatternFill("solid", fgColor="FFF3B0")
    for i, (src, how, rate, why, v1, v2, v3, when, url) in enumerate(POTENTIAL, 2):
        ws.append([src, how, rate, why, v1, v2, v3, f"=C{i}*E{i}/1000", f"=C{i}*F{i}/1000", f"=C{i}*G{i}/1000", when, url])
        for col in "CEFG":
            ws[f"{col}{i}"].fill = yellow
        for col in "HIJ":
            ws[f"{col}{i}"].number_format = '#,##0 "€"'
        for col in "EFG":
            ws[f"{col}{i}"].number_format = "#,##0"
        ws[f"L{i}"].hyperlink = url
        ws[f"L{i}"].value = "открыть ↗"
        ws[f"L{i}"].font = Font(name=F, size=10, color="0563C1", underline="single")
        for c in ws[i]:
            if c.column_letter != "L":
                c.font = Font(name=F, size=10)
            c.alignment = Alignment(wrap_text=True, vertical="top")
    t = len(POTENTIAL) + 2
    ws.append(["ИТОГО в месяц", "", "", "", "", "", "", f"=SUM(H2:H{t-1})", f"=SUM(I2:I{t-1})", f"=SUM(J2:J{t-1})", "", ""])
    for c in ws[t]:
        c.font = Font(name=F, bold=True, size=11)
    for col in "HIJ":
        ws[f"{col}{t}"].number_format = '#,##0 "€"'
    for k, w in zip("ABCDEFGHIJKL", [38, 30, 12, 34, 12, 12, 12, 12, 12, 12, 34, 12]):
        ws.column_dimensions[k].width = w
    ws.freeze_panes = "B2"
    r = t + 2
    notes = ["Жёлтые ячейки — меняй ставки и просмотры, суммы пересчитаются сами.",
             "«Старт» — что реально в первые месяцы; «рост» — регулярная выкладка 2 Shorts/день + 2 лонга/неделю; «хит» — 1–2 вирусных ролика в месяц.",
             "Главный риск: с июля 2026 YouTube не монетизирует «шаблонный, повторяющийся» контент целым каналом — поэтому у каждого канала свой формат, номера, главы, озвучка.",
             "С 01.02.2027 вход в YPP для новых: 1000 подписчиков + 8000 часов (было 4000) или 20 млн Shorts. Кто вошёл до 01.02 — остаётся.",
             "1xBet и другие букмекеры — НЕ подключаем: в Германии и РФ без лицензии, YouTube удаляет такую рекламу и банит каналы, аудитория — подростки."]
    for n in notes:
        ws.cell(r, 1, n).font = Font(name=F, size=10, italic=True)
        r += 1
    ws.cell(r + 1, 1, "Каналы:").font = Font(name=F, bold=True)
    for j, (slot, url) in enumerate(URLS.items()):
        c = ws.cell(r + 2 + j, 1, {"ru2": "GTA 6 Приколы", "us3": "GTA 6 Unseen", "us2": "Vice City Daily",
                                   "dota1": "Дота Угар (ZXC Moments)", "obscura": "OBSCURA"}[slot])
        c.hyperlink = url
        c.font = Font(name=F, size=10, color="0563C1", underline="single")


# ── Лист «👑 Империя»: почта → каналы → роль → реклама → прогноз дохода; биржа просмотров по дням (рост %, факт vs прогноз, график) ──
EMPIRE = [  # почта, канал, slot, тема, на чём деньги (роль), реклама/баннеры по плану, € в мес при росте (оценка), статус
    ("…10", "OBSCURA", "obscura", "технологии и ИИ: что от вас скрывают (EN)", "ЛОНГИ → монетизация (дорогая тех-реклама США); Shorts гонят на лонги",
     "партнёрки VPN/приватность в описании; спонсоры-технологии после 10K", 600, "работает: новости ИИ + Weekly"),
    ("…10", "Vice City Daily", "us2", "GTA 6: новости, секреты, пасхалки (EN)", "SHORTS-ВЫСТРЕЛ → потом гайды-лонги",
     "партнёрки ключей игр (Eneba/G2A) в описании", 150, "работает: новости с озвучкой"),
    ("…10", "Дота Угар (ZXC Moments)", "dota1", "Dota 2: моменты топ-стримеров СНГ (RU)", "SHORTS-ВЫСТРЕЛ",
     "Dota-спонсор (ищет владелец); без Playerok", 50, "работает"),
    ("…11", "Chat Went Crazy", "en2", "клипы стримеров GTA 6 (EN)", "Content Rewards (кампании Kai/Lacy/Clix)",
     "без баннера; хэштеги кампаний", 100, "ДОСТУП СГОРЕЛ — нужен Publish app"),
    ("…11", "GTA 6 Unseen", "us3", "лучшие моменты стримеров GTA 6 (EN)", "ЛОНГИ «ТОП недели» → монетизация + Content Rewards",
     "партнёрки ключей игр; кампании стримеров", 600, "работает: Shorts + лонги"),
    ("…12", "Chat Went Crazy fun", "en", "клипы РУ-стримеров GTA 6", "БАННЕРЫ Playerok (если дадут условия на YouTube)",
     "Playerok на весь ролик", 80, "ДОСТУП СГОРЕЛ — нужен Publish app"),
    ("…12", "GTA 6 Приколы", "ru2", "РУ-стримеры в GTA 6: Эвелон, Фрейм Теймер, Ликс (RU)", "ЛОНГИ + SHORTS → монетизация; баннер Playerok",
     "Playerok (баннер), позже — прямые интеграции", 300, "работает: главный РУ"),
    ("…11 (план)", "GTA 6 Пасхалки / Теории RU", "—", "пасхалки, мифы, «NPC — это ИИ», сатанинские ритуалы", "SHORTS-ВЫСТРЕЛ → лонги-разборы",
     "партнёрки ключей", 200, "после подтверждения телефона"),
    ("…12 (план)", "Travel / личный блог (голос владельца)", "—", "путешествия и мысли владельца, его фото и видео", "ЛОНГИ (влоги) + Shorts",
     "туризм: страховки, отели (Travelpayouts)", 150, "нужны материалы владельца"),
]


def _history(con):
    """снимок просмотров каналов раз в день: {дата: {slot: views}}"""
    info = json.loads(db.setting(con, "yt_channels_info") or "{}")
    hist = json.loads(db.setting(con, "chan_hist") or "{}")
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    hist[today] = {s: v.get("views", 0) for s, v in info.items()}
    subs = json.loads(db.setting(con, "chan_subs_hist") or "{}")
    subs[today] = {s: v.get("subs", 0) for s, v in info.items()}
    db.set_setting(con, "chan_subs_hist", json.dumps(dict(sorted(subs.items())[-60:])))
    hist = dict(sorted(hist.items())[-60:])
    db.set_setting(con, "chan_hist", json.dumps(hist))
    return hist


def add_empire(wb, con, Font, F):
    from openpyxl.chart import LineChart, Reference
    from openpyxl.styles import Alignment, PatternFill
    green, red, grey = PatternFill("solid", fgColor="C6F6D5"), PatternFill("solid", fgColor="FED7D7"), PatternFill("solid", fgColor="EDF2F7")
    ws = wb.create_sheet("👑 Империя", 0)
    hist = _history(con)
    days = sorted(hist)
    head = ["Почта", "Канал", "Тема", "На чём деньги", "Реклама / баннеры", "€/мес при росте", "Статус",
            "Просмотров всего", "За сутки", "Рост за сутки %", "Прогноз на сутки", "Факт vs прогноз"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(name=F, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="111827")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    last_mail = None
    for mail, name, slot, theme, money, ads, eur, status in EMPIRE:
        series = [hist[d].get(slot, 0) for d in days] if slot in (hist[days[-1]] if days else {}) else []
        total = series[-1] if series else ""
        day = series[-1] - series[-2] if len(series) >= 2 else ""
        prev = series[-2] - series[-3] if len(series) >= 3 else ""
        growth = (day - prev) / prev * 100 if isinstance(day, int) and isinstance(prev, int) and prev > 0 else ""
        incs = [b - a for a, b in zip(series, series[1:])][-4:-1]
        fc = round(sum(incs) / len(incs) * 1.15) if incs else ""            # цель: +15% к среднему приросту
        verdict = ("🟢 выше прогноза" if day > fc * 1.1 else "🟡 в пределах" if day >= fc * 0.9 else "🔴 ниже прогноза")             if isinstance(day, int) and isinstance(fc, int) and fc > 0 else "нет данных (нужно ≥3 дня)"
        ws.append([mail if mail != last_mail else "", name, theme, money, ads, eur, status, total, day,
                   round(growth, 1) if growth != "" else "", fc, verdict])
        last_mail = mail
        r = ws.max_row
        if slot in URLS:
            ws.cell(r, 2).hyperlink = URLS[slot]
        for c in ws[r]:
            c.font = Font(name=F, size=10, color="0563C1" if (c.column == 2 and slot in URLS) else "000000",
                          underline="single" if (c.column == 2 and slot in URLS) else None, bold=c.column == 1)
            c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 6).number_format = '#,##0 "€"'
        v = ws.cell(r, 12)
        v.fill = green if "🟢" in str(v.value) else red if "🔴" in str(v.value) else PatternFill("solid", fgColor="FEFCBF") if "🟡" in str(v.value) else grey
        g = ws.cell(r, 10)
        if g.value != "":
            g.fill = green if g.value >= 0 else red
    t = ws.max_row + 1
    ws.cell(t, 5, "ИТОГО при росте:").font = Font(name=F, bold=True)
    ws.cell(t, 6, f"=SUM(F2:F{t - 1})").number_format = '#,##0 "€"'
    ws.cell(t, 6).font = Font(name=F, bold=True)
    for k, w in zip("ABCDEFGHIJKL", [9, 24, 32, 34, 30, 11, 26, 12, 10, 10, 11, 16]):
        ws.column_dimensions[k].width = w
    ws.freeze_panes = "C2"
    # биржа: таблица по дням + график
    r0 = t + 3
    ws.cell(r0, 1, "📈 Биржа просмотров по дням (всего на канале)").font = Font(name=F, bold=True, size=12)
    slots = [(n, s) for _, n, s, *_ in EMPIRE if s in URLS]
    ws.cell(r0 + 1, 1, "Дата").font = Font(name=F, bold=True)
    for j, (n, _) in enumerate(slots, 2):
        ws.cell(r0 + 1, j, n).font = Font(name=F, bold=True)
    for i, d in enumerate(days, r0 + 2):
        ws.cell(i, 1, d[5:])
        for j, (_, s) in enumerate(slots, 2):
            ws.cell(i, j, hist[d].get(s, 0))
    if days:
        ch = LineChart()
        ch.title, ch.height, ch.width = "Просмотры каналов — рост по дням", 9, 22
        ch.add_data(Reference(ws, min_col=2, max_col=1 + len(slots), min_row=r0 + 1, max_row=r0 + 1 + len(days)), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=r0 + 2, max_row=r0 + 1 + len(days)))
        ws.add_chart(ch, f"H{r0}")
    n = r0 + 3 + max(len(days), 18)
    for line in ["Сколько каналов можно: до 100 каналов (Brand Accounts) на одну почту; реальный лимит — подтверждение телефона "
                 "(1 номер = 2 аккаунта в год) и разные ниши, чтобы не попасть под «неаутентичный контент».",
                 "Прогноз на сутки = средний прирост за 3 прошлых дня +15% (цель роста). 🟢 — канал перерос прогноз, 🔴 — не дотянул.",
                 "Кнопки, которые может нажать только владелец (пароль, телефон), — в колонке «Статус»."]:
        ws.cell(n, 1, line).font = Font(name=F, size=10, italic=True)
        n += 1


def add_scout(wb, con, Font, F):
    out = json.loads(db.setting(con, "outliers") or "[]")
    ws = wb.create_sheet("🔭 Разведка", 3)
    ws.append(["Во сколько раз перерос канал", "Ниша", "Ролик", "Просмотров", "Подписчиков у канала", "Длина, с", "Канал создан", "Канал"])
    for c in ws[1]:
        c.font = Font(name=F, bold=True)
    for o in out:
        ws.append([o["score"], o["niche"], o["title"], o["views"], o["subs"], o["sec"], o["created"], o["channel"]])
        c = ws.cell(ws.max_row, 3)
        c.hyperlink = o["url"]
        c.font = Font(name=F, size=10, color="0563C1", underline="single")
    for k, w in zip("ABCDEFGH", [12, 18, 60, 12, 12, 9, 12, 28]):
        ws.column_dimensions[k].width = w
    ws.freeze_panes = "A2"


# ── Инвестиционная карта всех активов (не только YouTube). Приоритет: 🟢 высокий · 🟡 эксперимент · 🔴 низкий ──
ASSETS = [  # актив, тип, где лежит, статус, модель дохода, приоритет, затраты, до первых денег, контрольные точки, следующее действие
    ("Ultimate Sudoku", "игра HTML5", "ККЕХо/sudoku", "готова, не монетизирована", "реклама площадок (Яндекс Игры, CrazyGames), rewarded",
     "🟢", "0 € (время агентов)", "2–4 недели после модерации", "7д: SDK+пакет · 14д: загружена · 30д: доход/день",
     "комната games-money: аудит, SDK, пакеты"),
    ("Стихии (Арена/Web/Windows)", "игра", "Рабочий стол/снова все/Стихии_*", "есть сборки, дохода нет", "реклама HTML5-площадок / itch.io платная версия",
     "🟢", "0 €; Steam — 100 $ взнос (только с согласия)", "3–6 недель", "7д: аудит · 14д: площадки · 30д: доход", "комната games-money"),
    ("Книга №1 (психология/сознание)", "книга", "ККЕХо/books", "в работе (комната books)", "роялти KDP 35–70%, Литрес",
     "🟡", "0 € (обложка своя)", "4–8 недель", "7д: рукопись · 14д: редактура+обложка · 30д: опубликована", "комната books"),
    ("База знаний THE HUMAN MIND", "исследования (13 файлов)", "ККЕХо/kb + zip", "лежит без дела", "сырьё для книг и роликов OBSCURA",
     "🟡", "0 €", "—", "передать в books и OBSCURA", "использовать как источник для книги №1"),
    ("Библия-сайт (site/)", "веб-сайт", "ККЕХо/site", "есть код, статус неизвестен", "реклама/донаты — проверить",
     "🔴", "0 €", "—", "аудит", "оценить позже"),
    ("Цифровые продукты (шаблоны, PDF, HTML-утилиты)", "цифровой продукт", "ККЕХо/digital_products", "в работе (комната digital-products)",
     "продажи Payhip/Etsy/Paddle", "🟢", "0 €", "3–6 недель", "7д: 10 продуктов · 14д: магазин · 30д: продажи", "комната digital-products"),
    ("OBSCURA Sleep (1,5–3 ч)", "YouTube-формат", "gta-evolution/media/obscura_long", "в работе (комната obscura-sleep)",
     "часы просмотра → YPP до 31.01.2027", "🟢", "0 €", "после YPP", "7д: первый ролик · 14д: 2/нед · 30д: часы", "комната obscura-sleep"),
    ("Сборники головоломок KDP (крупный шрифт, DE, дети)", "книга (puzzle)", "ККЕХо/puzzle_books", "в работе (комната игр)",
     "роялти KDP", "🟢", "0 €", "4–6 недель", "7д: 3 книги · 14д: загружены · 30д: продажи", "комната games-money"),
    ("ИИ-дубляж (дорожки для лонгов + услуга Fiverr)", "сервис", "gta-evolution/clipper/dub.py", "предложено",
     "+25% времени просмотра; $15–250 за заказ", "🟢", "0 €", "2–4 недели", "7д: конвейер+демо · 14д: гиг · 30д: заказы", "старт по кнопке"),
    ("Музыка / биты", "каталог", "—", "не начато", "BeatStars/Airbit лицензии, сток-музыка",
     "🟡", "0 €; подписки BeatStars — только с согласия", "1–3 месяца", "исследование площадок и правил ИИ-музыки", "исследование"),
    ("Travel / личный блог", "медиа", "фото/видео владельца", "нужны материалы и согласие", "лонги + партнёрки туризма",
     "🟡", "0 €", "2–3 месяца", "после согласия владельца", "ждать материалы"),
]


def add_invest(wb, Font, F):
    from openpyxl.styles import Alignment, PatternFill
    ws = wb.create_sheet("💼 Инвест-карта", 1)
    head = ["Актив", "Тип", "Где лежит", "Статус", "Модель дохода", "Приоритет", "Затраты", "До первых денег", "Контрольные точки 7/14/30",
            "Следующее действие"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(name=F, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="111827")
        c.alignment = Alignment(wrap_text=True)
    fills = {"🟢": "C6F6D5", "🟡": "FEFCBF", "🔴": "FED7D7"}
    rows = [(n, "YouTube-канал", m, st, money, "🟢" if e >= 300 else "🟡", "0 € (своё железо)", "после YPP", "7д/14д/30д: просмотры vs прогноз", "фабрика")
            for m, n, s, t, money, ads, e, st in EMPIRE] + list(ASSETS)
    for r in rows:
        ws.append(list(r))
        i = ws.max_row
        ws.cell(i, 6).fill = PatternFill("solid", fgColor=fills.get(r[5], "FFFFFF"))
        for c in ws[i]:
            c.font = Font(name=F, size=10)
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for k, w in zip("ABCDEFGHIJ", [26, 16, 22, 26, 36, 9, 22, 16, 30, 30]):
        ws.column_dimensions[k].width = w
    ws.freeze_panes = "B2"
