"""Агент оригинальности: the channel must not look like a re-upload farm.
  • duplicates: two clips cut from the same moment (same channel, overlapping source time / same Twitch clip / same
    picture by perceptual hash of the cover) -> only the better one may be posted;
  • diversity: max N clips of one streamer per platform batch, and never two of the same streamer in a row.
Used by the curator when it fills the posting folders; decisions are logged for the CCIO.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_PER_STREAMER = 2
STATS = {"dup": 0, "cap": 0}      # what was blocked in the last curator pass (reported to the journal)
MAX_PER_NICHE = 2                 # sub-niches: first reaction / driving / cops / npc / girls / money / pure laughs
NICHE_RU = {"first": "Первая реакция", "crash": "Вождение и аварии", "police": "Копы и погони", "npc": "Странные NPC",
            "girl": "Девушки и рилсы", "money": "Деньги и ограбления", "scream": "Чистый угар", "any": "Момент дня",
            "radio": "Треки на радио GTA 6", "easter": "Пасхалки и секреты", "graphics": "Графика и детали",
            "glitch": "Баги и глюки", "cars": "Тачки и тюнинг", "vicecity": "Вайс-Сити и Леонида"}


def niche(c):
    """Main sub-niche of a clip (title + transcript + chat); 'first reaction' wins because it is the rarest."""
    try:
        from clipper.copywriter import situation
    except Exception:
        return "any"
    t = (c.get("title") or "").lower()
    if "first" in t or "перв" in t:
        return "first"
    hits = situation(c)
    for k in ("radio", "easter", "glitch", "graphics", "cars", "vicecity", "police", "crash", "money", "girl", "npc",
              "first", "scream"):
        if k in hits:
            return k
    return "any"


def ahash(path, n=8):
    """64-bit average hash of an image (perceptual: survives re-encoding / new title plate)."""
    try:
        from PIL import Image
        im = Image.open(path).convert("L")
        w, h = im.size
        im = im.crop((0, int(h * 0.45), w, int(h * 0.82))).resize((n, n))   # game area only: the webcam room is always the same
        px = list(im.getdata())
        avg = sum(px) / len(px)
        return sum(1 << i for i, v in enumerate(px) if v > avg)
    except Exception:
        return None


def same_moment(a, b):
    if a["channel"] != b["channel"]:
        return False
    if a.get("source_id") and a.get("source_id") == b.get("source_id"):
        return True
    sa, sb = (a.get("source_id") or ""), (b.get("source_id") or "")
    if sa.startswith("tw:") or sb.startswith("tw:"):
        return False
    a0, a1 = a.get("clip_start") or 0, a.get("clip_end") or 0
    b0, b1 = b.get("clip_start") or 0, b.get("clip_end") or 0
    return min(a1, b1) - max(a0, b0) > 5            # >5 s of the same broadcast


def similar_picture(a, b, cache):
    if a["channel"] != b["channel"]:
        return False
    for c in (a, b):                     # hash each cover once (setdefault would re-hash on every comparison)
        if c["id"] not in cache:
            cache[c["id"]] = ahash(ROOT / c["cover_path"]) if c.get("cover_path") else None
    ha, hb = cache[a["id"]], cache[b["id"]]
    return ha is not None and hb is not None and bin(ha ^ hb).count("1") <= 4


def pick(pool, quota, pinned=(), taken=()):
    """pool sorted best-first -> diverse, de-duplicated selection (pinned first, they count towards limits)."""
    cache, out, per, per_niche = {}, [], {}, {}
    for c in list(pinned) + [c for c in pool if c["id"] not in {p["id"] for p in pinned}]:
        if len(out) >= max(quota, len(pinned)):
            break
        is_pin = c in pinned
        c["niche"] = niche(c)
        if not is_pin:
            if per.get(c["streamer"], 0) >= MAX_PER_STREAMER:
                STATS["cap"] += 1
                continue
            if per_niche.get(c["niche"], 0) >= MAX_PER_NICHE:     # variety of sub-niches in every batch
                STATS["cap"] += 1
                continue
            if any(same_moment(c, o) or similar_picture(c, o, cache) for o in out + list(taken)):
                STATS["dup"] += 1
                continue
        out.append(c)
        per[c["streamer"]] = per.get(c["streamer"], 0) + 1
        per_niche[c["niche"]] = per_niche.get(c["niche"], 0) + 1
    # order: never the same streamer twice in a row (keeps the feed varied)
    res = []
    rest = out[:]
    while rest:
        nxt = next((c for c in rest if not res or c["streamer"] != res[-1]["streamer"]), rest[0])
        res.append(nxt)
        rest.remove(nxt)
    return res
