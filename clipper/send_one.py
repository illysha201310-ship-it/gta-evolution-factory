"""Send one clip to the owner's group for a platform as soon as that group is bound.
    python -m clipper.send_one 260 tiktok [dm]"""
import json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from company import db
from clipper import curator, publish
from clipper.tg_assistant import call, tg_video, quiet_net, LABEL

cid, platform = int(sys.argv[1]), sys.argv[2]
con = db.init(); conf = publish.cfg()
c = dict(con.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone())
lang = c["lang"] or "ru"
slot = ("tg_group_ru_yt" if platform == "shorts" else "tg_group_ru") if lang == "ru" else \
    ("tg_group_us_yt" if platform == "shorts" else "tg_group_us_tt")
folder = curator.FOLDERS[(lang, platform)]
dm = len(sys.argv) > 3 and sys.argv[3] == "dm"     # urgent: owner's private chat, don't wait for the group
t0 = time.time()
while not dm and not db.setting(con, slot) and time.time() - t0 < 6 * 3600:
    time.sleep(5)
target = db.setting(con, "tg_chat_id") if dm else db.setting(con, slot)
c["vs"] = curator.viral_score(c, conf)
pack = curator.hype_pack(c, platform, conf, 1)
head = f"👉 ВЫКЛАДЫВАТЬ В: {LABEL[slot]}\n🎬 #{cid} {c['streamer']}\n\n"
tok = db.setting(con, "tg_token")
vid = tg_video(ROOT / c["file_path"])
for attempt in range(12):                       # busy upload line: keep trying for ~1 h
    try:
        with quiet_net():
            res = call(tok, "sendVideo", {"chat_id": target, "caption": (head + pack)[:1020]}, {"video": vid}, timeout=300)
        break
    except Exception as e:
        print("retry", attempt, str(e)[:80], flush=True)
        time.sleep(240)
else:
    sys.exit("not sent")
if len(head + pack) > 1020:
    call(tok, "sendMessage", {"chat_id": target, "text": pack[:4000]})
mm = json.loads(db.setting(con, "tg_msgmap") or "{}")
mm[f"{target}:{res['result']['message_id']}"] = [cid, folder]
db.set_setting(con, "tg_msgmap", json.dumps(mm))
sent = json.loads(db.setting(con, "tg_sent") or "[]"); sent.append(f"{cid}:{folder}")
db.set_setting(con, "tg_sent", json.dumps(sent))
print("sent", cid, "->", folder)
