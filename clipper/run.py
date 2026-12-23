"""Live clipper: watches top streamers, reads their chat, finds the moments chat explodes, cuts 9:16 shorts.

    python -m clipper.run            # run until Ctrl+C
    python -m clipper.run --minutes 30

Everything it does is written to the company DB (events, tasks, clips, chat_stats), so HQ shows only real work.
Nothing is published: every clip waits for the owner's approval in HQ -> «Клипы».
"""
import argparse
import json
import queue
import re
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402
from clipper.capture import Capture, live_info  # noqa: E402
from clipper.chat import TwitchChat  # noqa: E402
from clipper.detector import Detector  # noqa: E402
from clipper import editor  # noqa: E402

CFG = json.loads((ROOT / "clipper" / "config.json").read_text(encoding="utf-8"))
BUF = ROOT / "media" / "live_buffer"
OUT = ROOT / "media" / "clips"
AGENTS = [
    ("stream-watcher", "Радар", "Stream Watcher", "Research", "Следит, кто из стримеров в эфире, держит видеобуфер"),
    ("chat-analyst", "Сейсмограф", "Chat Analyst", "Analytics", "Читает чат, ищет всплески реакции"),
    ("clip-editor", "Клипмейкер", "Clip Editor", "Production", "Режет момент, делает 9:16 с субтитрами"),
    ("clip-qa", "Контролёр", "Clip QA", "Legal & Quality", "Отбраковка скучных клипов, проверка правил кампаний, автоодобрение"),
    ("campaign-manager", "Кэш", "Campaign Manager", "Distribution", "Платные кампании Content Rewards: условия, хэштеги, сдача ссылок"),
    ("owner-assistant", "Ассистент", "Owner Assistant", "Executive", "Сводки владельцу в Telegram: что сделано, деньги, что нужно от него"),
    ("copywriter", "Копирайтер", "Copywriter", "Content", "Уникальные названия, описания, теги и первый коммент для каждого ролика — без шаблонов и повторов"),
    ("distributor", "Распределитель", "Distribution Lead", "Content", "Решает, куда идёт ролик: США TikTok / США Shorts / РУ TikTok / РУ Shorts"),
    ("youtube-agent", "Ютубер", "YouTube Agent", "Content", "Загружает Shorts на канал черновиком и читает просмотры для обучения"),
    ("market-analyst", "Аналитик рынка", "YouTube Market Analyst", "Research", "Раз в день изучает топ Shorts по GTA 6: заголовки, конкуренты, какие стримеры дают просмотры → docs/MARKET.md"),
    ("originality", "Оригинальность", "Originality & Anti-Spam", "Legal & Quality", "Не пускает дубли одного момента, максимум 2 ролика стримера в партии, чередует авторов"),
    ("ccio", "CCIO", "Chief Continuous Improvement", "Executive", "Утренний разбор: что улучшено, что сломано, что дальше — с данными"),
    ("channel-manager", "Менеджер каналов", "YouTube Channel Manager", "Distribution", "Ведёт каналы Chat Went Crazy / fun / ОБСКУРА: пишет в Telegram 🔴 что подтвердить, 🟢 что вышло, 🔥 что залетает"),
    ("channel-analyst", "Аналитик каналов", "Channel Analyst", "Analytics", "Раз в сутки разбирает каждый ролик всех каналов: просмотры, время, что сработало → docs/CHANNELS.md"),
    ("creative-director", "Креативный директор", "Head of Creative", "Creative", "Каждые 6 ч: какие поджанры дают просмотры (наши ролики + рынок) → приоритеты Главреду, серии, список идей docs/IDEAS.md"),
    ("format-developer", "Разработчик форматов", "Format Developer", "Creative", "Новые форматы в производство: ежедневный «TOP 5 GTA 6 STREAMER MOMENTS TODAY» из 5 разных стримеров"),
    ("producer", "Продюсер", "Producer", "Executive", "Каждые 2 ч проверяет каналы по мастер-промптам владельца: конвейер, нули, частота, дубли, слабые хуки → коротко в Telegram"),
    ("tiktok-agent", "ТикТокер", "TikTok Agent", "Distribution", "Кладёт ролики из очереди TikTok США в черновики TikTok (до 4 в день) — остаётся вставить описание и опубликовать"),
    ("attention-hunter", "Охотник за вниманием", "Attention Hunter", "Creative", "Каждые 10 мин: радар того, что взрывается вокруг GTA (новости + слова, которые сразу у ≥3 наших стримеров); куратор ставит такие клипы первыми, новая горячая тема — 🚨 в Telegram"),
    ("ideas-lab", "Креатор", "Ideas Lab", "Creative", "Каждые 6 ч сам придумывает идеи по нашим данным (горячие стримеры, победители, общие моменты, новые форматы); критик отсеивает слабые и рискованные; безопасные внедряет сам, лучшие 3 — в Telegram"),
    ("forecast-analyst", "Аналитик прогнозов", "Forecast Analyst", "Analytics", "Каждые 3 ч пересчитывает прогноз просмотров по реальным цифрам (7/30 дней, 3 сценария, пулы Kai/LACY) → лист «Прогноз» и docs/FORECAST.md"),
    ("criteria-lead", "Критерии", "Clip Criteria Lead", "Legal & Quality", "Решает, что смешно: эмоции стримера ИЛИ чат реально ржёт ИЛИ смешной контекст; отсекает подсказки, спам, сосредоточенную игру"),
    ("emotion-analyst", "Эмоции", "Streamer Emotion Analyst", "Analytics", "Режем только где стример реально угарает: голос, движение в вебке, смех; подсказки и спам чата не считаются"),
    ("pipeline-optimizer", "Турбо", "Pipeline Optimizer", "AI Development", "Держит CPU ниже 75%: меняет число записей, следит за скоростью монтажа"),
    ("montage-director", "Режиссёр", "Montage Director", "Production", "Стиль монтажа: хук, ч/б-вставка реакции, короткие клипы как у вирусных"),
    ("ad-scout", "Баннер", "Ad & Revenue Scout", "Distribution", "Ищет рекламодателей и кампании, которые платят с 0 подписчиков"),
]
LAUGH = re.compile(r"KEKW|LUL|OMEGALUL|ICANT|xdd|KEK|аха|хах|ору|😂|🤣|\){3,}", re.I)
SHOCK = re.compile(r"жест|WTF|😱|😳|monkaS|пздц|капец|ахуе|💀|WAYTOODANK", re.I)
HYPE_W = re.compile(r"Pog|красав|GG|EZ|🔥|\+\+|ИМБА|база", re.I)


def ensure_agents(con):
    """19.12: штат 12 агентов (data: таблица agents), «слушателей» и пустые должности больше не создаём"""


def set_agent(con, aid, status, task_id=None):
    con.execute("UPDATE agents SET status=?, current_task_id=? WHERE id=?", (status, task_id, aid))
    con.commit()


def auto_title(name, top, lang="ru"):
    blob = " ".join(top)
    scores = {"laugh": len(LAUGH.findall(blob)), "shock": len(SHOCK.findall(blob)), "hype": len(HYPE_W.findall(blob))}
    kind = max(scores, key=scores.get) if any(scores.values()) else "hype"
    if lang == "en":
        import random
        en = {"laugh": [f"{name} had chat dying 😭", f"{name} couldn't stop laughing", f"chat lost it at {name}",
                        f"{name} did NOT expect this", f"this {name} moment is too funny"],
              "shock": [f"{name} was NOT ready 😳", f"{name} can't believe what just happened", f"nobody expected this from {name}",
                        f"{name}'s reaction says it all"],
              "hype": [f"{name} went crazy 🔥", f"{name} lost his mind", f"{name} really did that"]}
        return random.choice(en[kind]), kind
    import random
    ru = {"laugh": [f"{name} положил чат 😂", f"{name} не может перестать ржать", f"чат умер со смеху", f"{name} такого не ожидал"],
          "shock": [f"{name} в шоке 😳", f"{name} не поверил своим глазам", f"такого никто не ждал", f"реакция {name} 💀"],
          "hype": [f"{name} разнёс 🔥", f"{name} выдал базу", f"{name} сошёл с ума"]}
    return random.choice(ru[kind]), kind



def cpu_percent(_prev=[None]):
    """System CPU load (Windows GetSystemTimes), averaged since the previous call."""
    import ctypes
    from ctypes import wintypes
    i, k, u = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
    t = lambda f: (f.dwHighDateTime << 32) | f.dwLowDateTime
    cur = (t(i), t(k), t(u))
    prev, _prev[0] = _prev[0], cur
    if not prev:
        return 0.0
    idle, total = cur[0] - prev[0], (cur[1] - prev[1]) + (cur[2] - prev[2])
    return max(0.0, min(100.0, 100.0 * (1 - idle / total))) if total else 0.0


class Channel:
    def __init__(self, c):
        self.c = c
        self.login = c["login"]
        self.det = Detector(CFG["threshold"], CFG["min_msgs_window"], CFG["cooldown_sec"])
        self.chat = TwitchChat(self.login, self.det.add)
        self.lang = c.get("lang", "ru")
        self.cap = Capture(self.login, BUF, CFG["quality"], CFG["segment_sec"], CFG["buffer_sec"])
        self.tier = 1
        self.want = False   # selected for video capture by the energy-saving rebalancer
        self.live = None
        self.checked = 0
        self.checking = False

    def check_live(self):
        self.checking = True
        try:
            self.live = live_info(self.login)
        finally:
            self.checked = time.time()
            self.checking = False


class Clipper:
    def __init__(self):
        self.con = db.init()
        ensure_agents(self.con)
        # a previous run that was killed leaves its watch tasks "running" and unfinished clips behind
        self.con.execute("UPDATE tasks SET status='done', finished_at=? WHERE kind IN ('stream_watch','chat_watch') "
                         "AND status='running'", (db.now(),))
        self.con.execute("UPDATE tasks SET status='failed', error='клиппер перезапущен до монтажа', finished_at=? "
                         "WHERE kind='clip' AND status IN ('running','queued')", (db.now(),))
        self.con.execute("UPDATE clips SET status='failed', error='клиппер перезапущен до монтажа' WHERE status='rendering' "
                         "AND source_id IS NULL")     # VOD/hunter clips belong to other workers
        self.con.commit()
        self.chans = [Channel(c) for c in CFG["channels"]]
        self.jobs = queue.Queue()
        self.rendering = set()
        self.last_rebalance, self.last_live, self.last_top = 0, set(), None
        self.stop = False
        self.watch_task = db.insert(self.con, "tasks", title="Слежу за эфирами", kind="stream_watch", agent_id="stream-watcher",
                                    status="running", started_at=db.now(), created_by="clipper", depends_on=[])
        self.chat_task = db.insert(self.con, "tasks", title="Читаю чаты стримеров", kind="chat_watch", agent_id="chat-analyst",
                                   status="running", started_at=db.now(), created_by="clipper", depends_on=[])
        set_agent(self.con, "stream-watcher", "Researching", self.watch_task)
        set_agent(self.con, "chat-analyst", "Reviewing", self.chat_task)
        db.log(self.con, "clipper", f"Клиппер запущен: {len(self.chans)} каналов", "stream-watcher", self.watch_task)

    # ------------------------------------------------------------------ main loop
    def run(self, minutes=None):
        for ch in self.chans:
            ch.chat.start()
        threading.Thread(target=self.worker, daemon=True).start()
        end = time.time() + minutes * 60 if minutes else None
        last_min = int(time.time() // 60)
        try:
            while not self.stop and (end is None or time.time() < end):
                if db.setting(self.con, "kill_switch") == "on":
                    for ch in self.chans:
                        if ch.cap and ch.cap.alive():
                            ch.cap.stop()
                    self.heartbeat(paused=True)
                    time.sleep(3)
                    continue
                now = time.time()
                for ch in self.chans:
                    if not ch.checking and now - ch.checked > (90 if ch.live else 180):
                        threading.Thread(target=self._check, args=(ch,), daemon=True).start()
                live_now = {ch.login for ch in self.chans if ch.live}
                if now - self.last_rebalance > CFG.get("rebalance_sec", 120) or live_now != self.last_live:
                    self.rebalance(now)
                    self.last_live = live_now
                if now - getattr(self, "last_net", 0) > 30:
                    self.net_govern(now)
                for ch in self.chans:
                    if ch.live and ch.want and not ch.cap.alive():
                        ch.cap.start()
                        db.log(self.con, "capture", f"Пишу буфер эфира {ch.c['name']} ({ch.live.get('category') or '—'})",
                               "stream-watcher", self.watch_task)
                    elif (not ch.live or not ch.want) and ch.cap.alive() and ch.login not in self.rendering:
                        ch.cap.stop()
                    ch.cap.prune()
                    burst = ch.det.step(now)
                    if burst:
                        self.on_burst(ch, burst)
                m = int(now // 60)
                if m != last_min:
                    for ch in self.chans:
                        n, peak = ch.det.pop_minute()
                        self.con.execute("INSERT OR REPLACE INTO chat_stats VALUES(?,?,?,?,?)",
                                         (ch.login, last_min * 60, n, round(peak, 2), 1 if ch.live else 0))
                    self.con.execute("DELETE FROM chat_stats WHERE minute < ?", (now - 3 * 86400,))
                    self.con.commit()
                    last_min = m
                self.heartbeat()
                time.sleep(1)
        finally:
            self.shutdown()

    def rebalance(self, now):
        """Energy saving: record video only for the max_captures most active live streams (chat msgs/sec)."""
        self.last_rebalance = now
        for ch in self.chans:
            r = self.con.execute("SELECT COUNT(*), SUM(status='rejected') FROM clips WHERE channel=? AND created_at>?",
                                 (ch.login, now - 86400)).fetchone()
            n, bad = r[0] or 0, r[1] or 0
            base = CFG["threshold"]
            new_t = base * 1.25 if n >= 5 and bad / n > 0.5 else base * 0.9 if n >= 5 and bad / n < 0.15 else base
            if abs(new_t - ch.det.threshold) > 0.01:
                ch.det.threshold = new_t
                db.log(self.con, "learning", f"Обучение: порог всплеска для {ch.c['name']} → x{new_t:.2f} "
                       f"(QC отбраковал {bad} из {n} за сутки)", f"listen-{ch.login}")
        live = sorted((ch for ch in self.chans if ch.live), key=lambda ch: ch.det.last.get("baseline", 0), reverse=True)
        if CFG.get("only_gta"):                         # owner: GTA only
            live = [ch for ch in live if "Grand Theft Auto" in (ch.live.get("category") or "")
                    or (ch.c.get("game") and ch.c["game"] in (ch.live.get("category") or ""))]   # Dota-стримеры: только Dota 2
        caps = dict(CFG.get("captures_per_lang", {"ru": 3, "en": 3}))
        # Optimizer agent: keep the laptop under ~75% CPU by trading capture slots
        load = cpu_percent()
        self.slot_cut = getattr(self, "slot_cut", 0)
        if load > 75 and self.slot_cut < 4:
            self.slot_cut += 1
        elif load < 45 and self.slot_cut > 0:
            self.slot_cut -= 1
        for i in range(self.slot_cut):
            lang = max(caps, key=caps.get)
            caps[lang] = max(1, caps[lang] - 1)
        if self.slot_cut != getattr(self, "_last_cut", 0):
            self._last_cut = self.slot_cut
            db.log(self.con, "optimizer", f"Оптимизатор: CPU {load:.0f}% → записываю эфиров: "
                   f"{', '.join(f'{k} {v}' for k, v in caps.items())}", "pipeline-optimizer")
        picked = []
        for lang, n in caps.items():
            pri = CFG.get("priority", [])
            pool = sorted((ch for ch in live if ch.lang == lang), key=lambda ch: ch.login not in pri)
            picked += pool[:n]
        picked = self.allocate_bandwidth(picked)
        top = {ch.login for ch in picked}
        for ch in self.chans:
            ch.want = ch.login in top
        names = ", ".join(ch.c["name"] for ch in picked)
        if names != self.last_top:
            self.last_top = names
            db.log(self.con, "capture", f"Энергосбережение: пишу видео только у самых активных: {names or 'никого'}",
                   "stream-watcher", self.watch_task)

    # ------------------------------------------------------------------ network governor ("Турбо")
    TIERS = [("1080p60", "1080p60,1080p,best", 6.5), ("720p60", "720p60,720p,720p30,best", 3.3),
             ("480p", "480p,480p30,best", 1.6)]

    def allocate_bandwidth(self, picked):
        """The internet line is the real limit: 8 x 1080p60 needs 50 Mbps. Give money streams (priority/campaign)
        720p60 first, one RU stream next, then upgrade to 1080p60 while the learned line capacity allows."""
        cap = float(db.setting(self.con, "net_capacity_mbps") or 10) * 0.92
        pri = CFG.get("priority", [])
        camp = {s for k in CFG.get("campaigns", []) for s in k.get("streamers", [])}
        rank = lambda ch: (ch.login not in camp, ch.login not in pri, pri.index(ch.login) if ch.login in pri else 99)
        en = sorted((c for c in picked if c.lang != "ru"), key=rank)
        ru = sorted((c for c in picked if c.lang == "ru"), key=rank)
        order = en[:2] + ru[:1] + en[2:] + ru[1:]
        kept, left = [], cap
        for ch in order:                                   # pass 1: everyone 720p60 while it fits
            if left >= self.TIERS[1][2]:
                ch.tier, left = 1, left - self.TIERS[1][2]
                kept.append(ch)
            elif ch.lang == "ru" and not any(k.lang == "ru" for k in kept) and left >= self.TIERS[2][2]:
                ch.tier, left = 2, left - self.TIERS[2][2]     # never lose RU completely: one RU stream at 480p
                kept.append(ch)
        if not kept and order:                             # very slow line: one stream at 480p
            order[0].tier, kept = 2, [order[0]]
        for ch in kept:                                    # pass 2: upgrade the money streams to 1080p60
            extra = self.TIERS[0][2] - self.TIERS[1][2]
            if ch.tier == 1 and left >= extra:
                ch.tier, left = 0, left - extra
        for ch in kept:
            q = self.TIERS[ch.tier][1]
            if ch.cap.quality != q:
                ch.cap.quality = q
                if ch.cap.alive() and ch.login not in self.rendering:
                    ch.cap.stop()                          # main loop restarts it with the new quality
        plan = ", ".join(f"{c.c['name']} {self.TIERS[c.tier][0]}" for c in kept)
        if plan != getattr(self, "_net_plan", None):
            self._net_plan = plan
            db.log(self.con, "optimizer", f"Турбо: канал ~{cap / 0.92:.0f} Мбит/с → пишу {plan or 'никого'}"
                   + (f" (не влезли: {', '.join(c.c['name'] for c in order if c not in kept)})" if len(kept) < len(order) else ""),
                   "pipeline-optimizer")
        return kept

    def net_govern(self, now):
        """Every 30 s: measure whether each recording keeps up with real time. Lagging = line is full ->
        learn a lower capacity and re-plan; all smooth -> slowly probe for more. Stalled recordings restart."""
        self.last_net = now
        if now < float(db.setting(self.con, "net_quiet_until") or 0):
            return                                   # recorders are frozen on purpose (Telegram upload) — not a slow line
        cap = float(db.setting(self.con, "net_capacity_mbps") or 10)
        hs = []
        for ch in self.chans:
            if ch.cap.alive():
                h = ch.cap.health()
                if h:
                    hs.append((ch, *h))
                    if h[2] > 45 and ch.login not in self.rendering:
                        ch.cap.stop()
                        db.log(self.con, "capture", f"Турбо: запись {ch.c['name']} зависла ({h[2]:.0f} с без данных) — перезапуск",
                               "pipeline-optimizer")
        if not hs:
            return
        total = sum(h[2] for h in hs)
        worst = min(h[1] for h in hs)
        if worst < 0.85:
            new = max(6.0, min(cap * 0.9, total * 0.95))   # measured line is 11–16 Mbit/s: never learn below 6
            db.set_setting(self.con, "net_capacity_mbps", f"{new:.1f}")
            db.log(self.con, "optimizer", f"Турбо: запись отстаёт (x{worst:.2f} от реального времени, {total:.1f} Мбит/с) — "
                   f"снижаю нагрузку", "pipeline-optimizer")
            self.rebalance(now)
        elif worst > 0.97 and now - getattr(self, "_net_probe", 0) > 600:
            self._net_probe = now
            db.set_setting(self.con, "net_capacity_mbps", f"{min(200.0, max(cap, total) * 1.05):.1f}")

    def lagging(self, ch):
        h = ch.cap.health() if ch.cap.alive() else None
        return bool(h and h[0] < 0.85)

    def _check(self, ch):
        was = ch.live
        ch.check_live()
        if bool(was) != bool(ch.live):
            msg = f"{ch.c['name']} в эфире: {ch.live.get('category') or ''} — {ch.live.get('title') or ''}" if ch.live \
                else f"{ch.c['name']} закончил эфир"
            con = db.connect()
            db.log(con, "stream", msg[:200], "stream-watcher", self.watch_task)
            con.close()

    def heartbeat(self, paused=False):
        live = [ch for ch in self.chans if ch.live]
        if time.time() - getattr(self, "_hb_agents", 0) > 10:
            self._hb_agents = time.time()
            for ch in self.chans:
                st = ("Editing" if ch.cap.alive() else "Researching") if ch.live and ch.chat.connected else "Waiting"
                self.con.execute("UPDATE agents SET status=? WHERE id=?", (st, f"listen-{ch.login}"))
            self.con.commit()
        state = {"ts": time.time(), "paused": paused, "channels": [{
            "login": ch.login, "name": ch.c["name"], "audience": ch.c.get("audience"), "permission": ch.c.get("permission"),
            "live": bool(ch.live), "category": (ch.live or {}).get("category"), "title": (ch.live or {}).get("title"),
            "chat": ch.chat.connected, "msgs_total": ch.chat.total, "capturing": bool(ch.cap and ch.cap.alive()),
            "capture_enabled": ch.want, "lang": ch.lang, "burst_open": ch.det.burst is not None, **ch.det.last} for ch in self.chans]}
        db.set_setting(self.con, "clipper_state", json.dumps(state, ensure_ascii=False))
        title = f"Слежу за эфирами: {len(live)} в эфире ({', '.join(ch.c['name'] for ch in live[:4]) or 'никого'})"
        self.con.execute("UPDATE tasks SET title=? WHERE id=?", (title, self.watch_task))
        self.con.commit()

    # ------------------------------------------------------------------ bursts -> clips
    def on_burst(self, ch, b):
        name = ch.c["name"]
        title, kind = auto_title(name, b["top"], ch.lang)
        info = (f"всплеск x{b['peak']:.1f} к норме, {b['n_msgs']} сообщений от {b['n_users']} зрителей; "
                f"чат: {' | '.join(b['top'][:4])}")
        if not ch.cap.alive():
            db.log(self.con, "burst", f"{name}: {info} — видео не пишется, клип не сделать", "chat-analyst", self.chat_task)
            return
        a = b["start"] - CFG["pre_sec"]
        e = max(b["start"] + CFG["post_sec"], b["peak_ts"] + 3)
        e = min(e, a + CFG["max_clip_sec"])
        a = max(a, ch.cap.started + 3)
        if e - a < 12:
            db.log(self.con, "burst", f"{name}: {info} — буфер ещё короткий, пропускаю", "chat-analyst", self.chat_task)
            return
        tid = db.insert(self.con, "tasks", title=f"Клип: {name} — {title}", kind="clip", agent_id="clip-editor",
                        status="queued", input=info, created_by="chat-analyst", depends_on=[])
        cid = db.insert(self.con, "clips", channel=ch.login, streamer=name, category=(ch.live or {}).get("category"),
                        stream_title=(ch.live or {}).get("title"), burst_ts=b["start"], clip_start=a, clip_end=e,
                        score=round(b["peak"], 2), rate=round(b["rate"], 2), baseline=round(b["baseline"], 2),
                        hype=round(b["hype"], 2), n_msgs=b["n_msgs"], n_users=b["n_users"], top_msgs=b["top"], lang=ch.lang,
                        title=title, status="rendering", task_id=tid)
        db.log(self.con, "burst", f"{name}: {info} → клип #{cid}", "chat-analyst", tid, {"clip_id": cid, "kind": kind})
        self.rendering.add(ch.login)
        self.jobs.put((ch, cid, tid, a, e, title))

    def worker(self):
        con = db.connect()
        while not self.stop:
            try:
                ch, cid, tid, a, e, title = self.jobs.get(timeout=1)
            except queue.Empty:
                if time.time() - getattr(self, "_backlog_ts", 0) > 300:      # QA sweeps anything left waiting
                    self._backlog_ts = time.time()
                    try:
                        from clipper import publish
                        publish.backlog(con, older_sec=120)
                    except Exception as ex:
                        db.log(con, "error", f"QA-проход не удался: {str(ex)[:150]}", "clip-qa")
                continue
            t0 = time.time()
            while ch.cap and ch.cap.covered_until() < e + 1 and time.time() - t0 < 90:
                time.sleep(1)
            con.execute("UPDATE tasks SET status='running', started_at=? WHERE id=?", (db.now(), tid))
            set_agent(con, "clip-editor", "Editing", tid)
            try:
                segs, off = ch.cap.window(a, e)
                if not segs:
                    raise RuntimeError("в буфере нет нужных сегментов")
                burst_ts = con.execute("SELECT burst_ts FROM clips WHERE id=?", (cid,)).fetchone()[0]
                name = ch.c["name"]
                r = editor.make_clip(segs, off, e - a, OUT / f"{cid:05d}_{ch.login}", title,
                                     f"twitch.tv/{ch.login}", (ch.live or {}).get("category") or "", CFG["whisper_model"],
                                     burst_off=burst_ts - a,
                                     title_fn=(lambda ph: f"{name}: «{ph}»" if ph else None) if ch.lang == "ru"
                                     else (lambda ph: f"{name}: “{ph}”" if ph else None), lang=ch.lang,
                                     banner=None if any(ch.login in k.get("streamers", []) for k in CFG.get("campaigns", [])) else (CFG.get("banner") or {}).get(ch.lang),
                                     ads=None if any(ch.login in k.get("streamers", []) for k in CFG.get("campaigns", [])) else (None if ch.c.get("game") else (CFG.get("ads") or {}).get(ch.lang)))   # Dota: без рекламы, пока нет спонсора
                rel = lambda p: str(Path(p).relative_to(ROOT)).replace("\\", "/")
                db.update(con, "clips", cid, file_path=rel(r["file"]), cover_path=rel(r["cover"]), duration=round(e - a, 1),
                          transcript=r["transcript"][:4000], emotion=(r.get("emotion") or {}).get("score"), status="pending", title=r["title"])
                db.update(con, "tasks", tid, status="done", finished_at=db.now(), runtime_used="local",
                          output=f"{rel(r['file'])} · {e - a:.0f} сек · субтитров: {r['words']} слов")
                db.log(con, "clip_ready", f"Клип #{cid} готов ({e - a:.0f} сек, {time.time() - t0:.0f} сек на монтаж)",
                       "clip-editor", tid, {"clip_id": cid})
                self.review(con, cid, r)
            except Exception as ex:
                db.update(con, "clips", cid, status="failed", error=str(ex)[:1000])
                db.update(con, "tasks", tid, status="failed", finished_at=db.now(), error=traceback.format_exc()[-1500:])
                db.log(con, "error", f"Клип #{cid} не собран: {str(ex)[:160]}", "clip-editor", tid)
            self.rendering.discard(ch.login)
            set_agent(con, "clip-editor", "Waiting" if self.jobs.empty() else "Editing")

    def review(self, con, cid, r):
        """Clip QA agent: automatic quality gate; passing clips are approved and exported without the owner."""
        from clipper import publish
        clip = dict(con.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone())
        conf = publish.cfg()
        ok, why = publish.quality_gate(clip, r, conf)
        if not ok:
            db.update(con, "clips", cid, status="rejected", error="QC: " + why, decided_at=db.now())
            db.log(con, "qc_reject", f"Клип #{cid} отбракован контролем качества: {why}", "clip-qa")
            return
        if conf.get("auto_approve"):
            publish.export(con, cid, actor="clip-qa")

    def shutdown(self):
        self.stop = True
        for ch in self.chans:
            ch.chat.stop_flag = True
            if ch.cap:
                ch.cap.stop()
        for t in (self.watch_task, self.chat_task):
            db.update(self.con, "tasks", t, status="done", finished_at=db.now())
        for aid, *_ in AGENTS:
            set_agent(self.con, aid, "Waiting")
        db.log(self.con, "clipper", "Клиппер остановлен", "stream-watcher")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float)
    args = ap.parse_args()
    try:
        Clipper().run(args.minutes)
    except KeyboardInterrupt:
        pass
