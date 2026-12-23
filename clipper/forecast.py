"""Аналитик прогнозов: прогноз ПО КАЖДОМУ КАНАЛУ из наших реальных цифр, с аргументами.
Для канала: сколько роликов уже вышло и сколько набрали, медиана, доля «залётов» (≥1 000),
сколько роликов в день реально можем выпускать (лимиты!), и 3 сценария на 7 / 30 дней.
Пишет setting «forecast» (Excel-лист «Прогноз»), setting «finance_forecast» (панель) и docs/FORECAST.md.
    python -m clipper.forecast
"""
import html
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db  # noqa: E402

CYR = set("абвгдежзийклмнопрстуфхцчшщыэюя")
MIN_AGE_H = 6          # ролик моложе 6 ч ещё не «отыграл» — в медиану не берём


def _de(fmt):
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Europe/Berlin")).strftime(fmt)


def _age_h(at):
    try:
        return (time.time() - datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp()) / 3600
    except Exception:
        return 99


def channels(con):
    """[(name, audience, views[], fresh_count, rate_per_day, why_rate, extra)]"""
    out = []
    now = time.time()
    for slot, name, aud in (("en2", "YouTube «Chat Went Crazy»", "США"), ("en", "YouTube «Chat Went Crazy fun»", "РУ")):
        st = [v for v in json.loads(db.setting(con, f"yt_stats_{slot}") or "[]") if v["status"] == "public"]
        if slot == "en":
            st = [v for v in st if CYR & set(v["title"].lower())]
        ripe = [v for v in st if _age_h(v.get("at", "")) >= MIN_AGE_H]
        fresh = len(st) - len(ripe)
        blocked = float(db.setting(con, f"yt_upload_block_{slot}") or 0) > now
        if slot == "en2":
            rate, why = (2 if blocked else 3), ("YouTube дал дневной лимит загрузок → пока ~2/день, после снятия 3/день"
                                                if blocked else "3 слота в вечер США (01:30/03:00/04:30 DE)")
        else:
            rate, why = 1, "канал не подтверждён телефоном → лимит загрузок; РУ-контента (Бустер, Эвелон) ~1/день"
        out.append((name, aud, [v["views"] for v in ripe], fresh, rate, why, st))
    tt = json.loads(db.setting(con, "tt_stats_us") or "{}")
    out.append(("TikTok @chatwentcrazy999", "США", list(tt.get("views", [])), 0, 3,
                "выкладываем через TikTok Studio, 3 ролика в вечер США", []))
    return out


def scenario(views, rate, days):
    n = rate * days
    if not views:
        return {"pess": 0, "base": 0, "opt": 0, "median": 0, "hit": 0, "mean": 0, "n": n}
    med = statistics.median(views)
    mean = statistics.mean(views)
    hits = [v for v in views if v >= 1000]
    hit = len(hits) / len(views)
    # база = среднее по факту (оно уже включает залёты), но не больше «медиана + доля залётов × 1 500»
    base_per = min(mean, med + hit * 1500) if hits else mean
    return {"pess": round(n * med * 0.5), "base": round(n * base_per),
            "opt": round(n * base_per * 2 + n * 0.05 * 20000),
            "median": round(med), "hit": round(hit * 100), "mean": round(mean), "n": n}


def argue(name, views, fresh, rate, why, st, s7):
    a = []
    if name.startswith("YouTube «Chat Went Crazy»"):
        a += [f"Факт: {len(views)} отыгравших ролика; два ночных (вечер США) — 1 501 и 741 просмотр, "
              f"все дневные — 0. Значит время выхода решает всё — поэтому теперь только слоты 01:30/03:00/04:30 DE.",
              "Минус: 8 роликов за сутки + повторы одних стримеров → YouTube мог притормозить показы "
              "(«repetitive content»). Продюсер уже ограничил темп и разнообразит ниши.",
              f"Почему {rate}/день: {why}.",
              "Что сдвинет вверх: один залёт Kai/LACY на 50–200 тыс. (у Shorts так бывает с ~1 из 20 роликов)."]
    elif "fun" in name:
        a += [f"Факт: русских роликов вышло {len(views) + fresh}, набрали 0–5 просмотров. Канал новый, без подписчиков, "
              "и первые сутки на нём лежали английские ролики — алгоритм не понял, для кого канал.",
              "Сейчас только РУ (Бустер/Эвелон + баннеры Playerok). Нужно 7–10 роликов подряд одной темы, "
              "чтобы YouTube нашёл русскую аудиторию — до этого почти ноль, это нормально.",
              f"Почему {rate}/день: {why}.",
              "Что сдвинет вверх: подтвердить канал телефоном (снимет лимит) и попасть в момент, "
              "когда Бустер сам стримит GTA 6 — тогда поиск по его имени горячий."]
    else:
        a += [f"Факт: {len(views)} ролика, просмотры {', '.join(map(str, views))} → медиана {s7['median']}. "
              "TikTok даёт каждому ролику стартовую порцию ~100 показов — мы её стабильно получаем, "
              "но ни один пока не пробил выше.",
              "Ролики с 0–2 — выложены днём по США; 89–114 — вечером. Та же закономерность, что на YouTube.",
              f"Почему {rate}/день: {why}.",
              "Что сдвинет вверх: трендовый звук (уже ставим), хук в первую секунду и сдача ролика в кампании "
              "Kai/LACY сразу после выхода."]
    return a


def run(con):
    rows, md = [], [f"# Прогноз аналитика по каналам — {_de('%d.%m.%Y %H:%M')}",
                    "Считается только по нашим реальным цифрам. Ролики моложе 6 часов не учитываются (ещё набирают). "
                    "Это оценка, не обещание: у Shorts/TikTok огромный разброс.", ""]
    fin_rows, total = [], {"pess": 0, "base": 0, "opt": 0}
    total30 = {"pess": 0, "base": 0, "opt": 0}
    for name, aud, views, fresh, rate, why, st in channels(con):
        s7, s30 = scenario(views, rate, 7), scenario(views, rate, 30)
        for k in total:
            total[k] += s7[k]
            total30[k] += s30[k]
        args = argue(name, views, fresh, rate, why, st, s7)
        rows.append([name, len(views), s7["median"], f"{s7['hit']}%", rate, s7["pess"], s7["base"], s7["opt"],
                     s30["pess"], s30["base"], s30["opt"], " ".join(args)])
        md += [f"## {name} ({aud})",
               f"- Отыгравших роликов: {len(views)} (ещё {fresh} набирают) · медиана {s7['median']} · "
               f"среднее {s7['mean']} · доля от 1 000: {s7['hit']}%",
               f"- **7 дней** ({rate}/день): плохо {s7['pess']:,} · база **{s7['base']:,}** · если залетит {s7['opt']:,}",
               f"- **30 дней**: {s30['pess']:,} / **{s30['base']:,}** / {s30['opt']:,}",
               "- Почему так:"] + [f"  - {x}" for x in args] + [""]
        fin_rows.append({"name": f"{name} · {aud}", "assumptions": " ".join(args[:2]),
                         "values": [f"{s7['base']:,}".replace(",", " "), f"{s30['pess']:,} – {s30['opt']:,}".replace(",", " "),
                                    f"{s30['base']:,}".replace(",", " ")]})
    pool = round(total30["base"] * 0.4)    # ~40% роликов США — Kai/LACY
    md += ["## Платные пулы Kai Cenat $10K и LACY $12.5K",
           "- Ролик засчитывается от 1 000 просмотров; пул делится, когда сданные ролики вместе наберут 750 000.",
           f"- База за 30 дней: ролики Kai+LACY ≈ **{pool:,}** из 750 000. Без одного большого залёта "
           "(200–500 тыс.) пул не берём — поэтому ставка на хуки и вечерние слоты, а не на количество.",
           "", "## Деньги",
           "- Монетизации YouTube пока нет (нужно 1 000 подписчиков + 10 млн просмотров Shorts за 90 дней). "
           "Реальный доход ближайших недель — только кампании (Content Rewards) и Playerok, если зайдёт Бустер.",
           f"", f"**Итого все каналы:** 7 дней ≈ {total['base']:,} просмотров (разброс {total['pess']:,}–{total['opt']:,}); "
           f"30 дней ≈ {total30['base']:,}."]
    fc = {"ts": time.time(), "rows": [r[:11] for r in rows], "why": {r[0]: r[11] for r in rows},
          "total7": total, "total30": total30, "pool30": pool}
    db.set_setting(con, "forecast", json.dumps(fc, ensure_ascii=False))
    fin_rows.append({"name": "Итого все каналы", "assumptions": f"пулы Kai/LACY за 30 дн. ≈ {pool:,} из 750 000",
                     "values": [f"{total['base']:,}".replace(",", " "),
                                f"{total30['pess']:,} – {total30['opt']:,}".replace(",", " "),
                                f"{total30['base']:,}".replace(",", " ")]})
    db.set_setting(con, "finance_forecast", json.dumps({
        "columns": ["7 дней (база)", "30 дней: плохо – залёт", "30 дней (база)"], "rows": fin_rows,
        "note": f"Аналитик прогнозов · {_de('%d.%m %H:%M')} · по реальным просмотрам, пересчёт каждые 3 ч · "
                "аргументы целиком — Excel, лист «Прогноз», и docs/FORECAST.md"}, ensure_ascii=False))
    (ROOT / "docs" / "FORECAST.md").write_text("\n".join(md), encoding="utf-8")
    db.log(con, "forecast", f"Прогноз по каналам: 7 дн. ≈ {total['base']:,}, 30 дн. ≈ {total30['base']:,} просмотров; "
                            f"пулы Kai/LACY ≈ {pool:,} из 750 000", "forecast-analyst")
    return md


if __name__ == "__main__":
    print("\n".join(run(db.init())))


def trend_report(con):
    """Отчёт владельцу: прогноз + что выросло с прошлого снимка + где алгоритм начал раскручивать (HTML для Telegram)."""
    try:
        from clipper import youtube_agent
        for slot in ("en2", "en"):
            try:
                youtube_agent.stats(con, slot)
            except Exception:
                pass
    except Exception:
        pass
    run(con)
    fc = json.loads(db.setting(con, "forecast") or "{}")
    snap = json.loads(db.setting(con, "views_snapshot") or "{}")
    names = {"en2": "YouTube США", "en": "YouTube РУ"}
    lines, rising, new_snap = [f"📊 <b>Отчёт аналитика — {_de('%d.%m %H:%M')}</b>", ""], [], {}
    for slot, nm in names.items():
        vids = json.loads(db.setting(con, f"yt_stats_{slot}") or "[]")
        tot = sum(v.get("views", 0) for v in vids if v.get("status") == "public")
        prev_tot = snap.get(f"total_{slot}", tot)
        lines.append(f"• {nm}: {tot:,} просмотров всего ({'+' if tot >= prev_tot else ''}{tot - prev_tot:,} с прошлого отчёта)")
        new_snap[f"total_{slot}"] = tot
        for v in vids:
            d = v.get("views", 0) - snap.get(v["id"], v.get("views", 0))
            new_snap[v["id"]] = v.get("views", 0)
            if d >= 15:
                rising.append((d, nm, v["title"][:60], v.get("views", 0)))
    tt = json.loads(db.setting(con, "tt_stats_us") or "{}").get("views", [])
    lines.append(f"• TikTok: {sum(tt):,} просмотров по последнему замеру ({len(tt)} роликов)")
    lines.append("")
    if rising:
        lines.append("🚀 <b>Алгоритм начал раскручивать:</b>")
        lines += [f"  +{d} → {html.escape(t)} ({v} всего, {nm})" for d, nm, t, v in sorted(rising, reverse=True)[:6]]
    else:
        lines.append("🚀 Раскрутка: пока ни один ролик не прибавил ≥15 просмотров с прошлого отчёта — "
                     "ждём вечерние слоты США (там у нас прошлые залёты 741 и 1 501)")
    t7, t30 = fc.get("total7", {}), fc.get("total30", {})
    lines += ["", f"🔮 <b>Прогноз:</b> 7 дней ≈ {t7.get('base', 0):,} просмотров (разброс {t7.get('pess', 0):,}–{t7.get('opt', 0):,}), "
                  f"30 дней ≈ {t30.get('base', 0):,}",
              f"💰 Пулы Kai/LACY за 30 дней ≈ {fc.get('pool30', 0):,} из 750 000",
              "", "✅ <b>Что улучшилось у фабрики:</b>",
              "• горячие темы (радар) встают в отложку раньше обычных роликов",
              "• Moment Map: реакции 5 стримеров на одну тему (Lucia) — наш собственный монтаж",
              "• ролики «ожидание без развязки» больше не попадают в топ",
              "• отложка TikTok и YouTube на вечер США, сдача в кампании в первые 30 мин",
              "", "Подробно — Excel, лист «Прогноз»"]
    new_snap["ts"] = time.time()
    db.set_setting(con, "views_snapshot", json.dumps(new_snap))
    return "\n".join(lines)
