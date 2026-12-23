# Слой «оригинального вклада» для clipper/editor.py — ПРЕДЛОЖЕНИЕ (не применено)

Дата: 30.11.2026. Статус: только проект. Ни один файл в clipper/ не изменён. Применять после решения владельца,
сначала A/B на одном канале (см. §7).

## 0. Зачем

* С 01.10.2026 YouTube режет показы Shorts у каналов, которые «в основном агрегируют/перезаливают» чужие клипы, и
  оценивает это **по каналу целиком**. Мелкие технические правки, шаблонные изменения и закадровый пересказ того, что
  и так видно, оригинальным вкладом **не считаются**; вклад должен быть заметен **в первые секунды**.
  Источники: https://ppc.land/re-uploaded-shorts-lose-reach-as-youtube-favours-original-clips/ ,
  https://searchenginejournal.com/youtube-original-shorts-reposted-clips-reach/591774/ ,
  https://www.builtbyfoundry.io/blog/youtube-shorts-original-content-2026-3-places-it-counts
* Политика монетизации (reused content) разрешает: реакции **с комментарием**, чужой футаж, смонтированный **с сюжетом и
  комментарием**, клипы для разбора, «видимые или объяснённые добавления»; запрещает: нарезки «с малым сюжетом»,
  «тихие реакции» без голосового комментария, копии без существенных изменений. Действует на канал целиком.
  Источник: https://support.google.com/youtube/answer/1311392?hl=en
* Сейчас editor.py делает: раскладку facecam/геймплей, субтитры Whisper, панчи-зумы, тизер кульминации, луп, заголовок.
  Это и есть «технические правки + шаблон» — по новой логике YouTube их мало. Не хватает **точки зрения канала**:
  контекста, мнения, объяснения, серийности.

Принцип слоя: каждый ролик несёт **3 видимых вклада автора** — (1) карточка контекста в первые 1,2 с,
(2) бегущая строка-комментарий от лица канала (2–4 реплики), (3) финальная карточка «почему это смешно / вердикт»
+ (4) единый визуальный стиль канала и номер серии. Опционально (5) — голосовой комментарий-вставка 1–2 с (TTS)
для каналов, где это уместно (Unseen, ZXC).

## 1. Новые данные: «бит-шит» клипа от LLM

Новая функция в **новом модуле** `clipper/originality.py` нельзя — имя занято (анти-дубли). Предлагаю
`clipper/authorship.py` (новый файл), editor.py только вызывает его.

```python
# clipper/authorship.py  (НОВЫЙ)
import json, re
from pathlib import Path

CHANNEL_VOICE = {
    "ru2":   {"lang": "ru", "persona": "ироничный ведущий рубрики «GTA 6 Приколы», говорит коротко, по-дружески"},
    "dota1": {"lang": "ru", "persona": "дотер с 6k, объясняет, почему момент гениальный/позорный, сленг умеренный"},
    "us3":   {"lang": "en", "persona": "GTA 6 detail hunter; explains the hidden detail the streamer just found"},
    "en2":   {"lang": "en", "persona": "chat-energy narrator; one-line verdicts, ranks reactions"},
    "us2":   {"lang": "en", "persona": "Vice City Daily host: news angle, 'what this means for GTA 6'"},
    "en":    {"lang": "ru", "persona": "ведущий «Чат в шоке»: что произошло и почему чат взорвался"},
}

def beat_sheet(transcript, streamer, top_msgs, game, channel, peak_t, length, words=None):
    """LLM -> {context, notes:[{t, text}], verdict, series_tag}. None при сбое (тогда слой выключается для клипа)."""
    from company import runtimes            # тот же раннер, что в copywriter._llm
    v = CHANNEL_VOICE.get(channel, CHANNEL_VOICE["en2"])
    prompt = (
        f"You are the on-screen voice of a Shorts channel. Persona: {v['persona']}. Language: {v['lang']}.\n"
        f"Clip: streamer {streamer}, game {game}, length {length:.1f}s, climax at {peak_t:.1f}s.\n"
        f"Streamer says (timestamped words): {_timed(words)[:1500] if words else transcript[:900]}\n"
        f"Chat: {top_msgs[:300]}\n"
        "Return ONLY JSON:\n"
        "{\"context\": what is happening BEFORE we see it, max 60 chars, starts with a fact not a hype word,\n"
        " \"notes\": 2-4 items {\"t\": seconds, \"text\": your OWN remark max 38 chars, adds info or opinion, never repeats subtitles},\n"
        " \"verdict\": end card, why it is funny/impressive, max 70 chars,\n"
        " \"series_tag\": 2-3 word rubric name}\n"
        "Rules: no lies about what happens, no slurs, no emoji, notes must not overlap the climax second."
    )
    r = runtimes.run_claude_cli(prompt, tier="fast", timeout=90)
    if not getattr(r, "ok", False):
        return None
    m = re.search(r"\{.*\}", r.text, re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        return None
    return validate(d, length, peak_t)

def _timed(words):
    return " ".join(f"[{w['s']:.1f}]{w['w']}" for w in words if "s" in w)

def validate(d, length, peak_t):
    """Жёсткие рамки: длины, тайминги, нет пересечения с кульминацией (±0.8 с), максимум 4 заметки."""
    if not d or not d.get("context") or not d.get("verdict"):
        return None
    notes = []
    for n in (d.get("notes") or [])[:4]:
        try:
            t = float(n["t"])
        except (KeyError, TypeError, ValueError):
            continue
        if 1.4 < t < length - 2.5 and abs(t - peak_t) > 0.8 and n.get("text"):
            notes.append({"t": t, "text": n["text"][:38]})
    notes.sort(key=lambda n: n["t"])
    return {"context": d["context"][:60], "notes": notes, "verdict": d["verdict"][:70],
            "series_tag": (d.get("series_tag") or "")[:24]}

def offline_sheet(streamer, game, channel, lang):
    """Запасной вариант без LLM: НЕ использовать на A/B-канале (шаблон = ровно то, что YouTube не считает вкладом).
    Только чтобы не ронять конвейер; клип с offline-листом помечается authorship='weak' и не идёт на тест-канал."""
    return None
```

Кэш: `out_dir/beats.json` — чтобы перемонтаж (patch_title) не дёргал LLM повторно.

## 2. Визуальная идентичность канала

```python
# clipper/authorship.py
BRAND = {   # цвет плашки (RGB), акцент, шрифт заголовка, позиция заметок, подпись серии
    "ru2":   {"bg": (255, 214, 0),  "fg": (20, 20, 20),   "accent": (255, 60, 120), "tag": "ПРИКОЛЫ GTA 6 #{n}"},
    "dota1": {"bg": (180, 0, 20),   "fg": (255, 255, 255), "accent": (0, 0, 0),      "tag": "ZXC РАЗБОР #{n}"},
    "us3":   {"bg": (10, 200, 190), "fg": (5, 10, 20),     "accent": (255, 120, 200), "tag": "UNSEEN DETAIL #{n}"},
    "en2":   {"bg": (130, 60, 255), "fg": (255, 255, 255), "accent": (255, 230, 0),  "tag": "CHAT METER #{n}"},
    "us2":   {"bg": (255, 110, 40), "fg": (255, 255, 255), "accent": (20, 20, 20),   "tag": "VICE CITY DAILY #{n}"},
    "en":    {"bg": (0, 170, 255),  "fg": (255, 255, 255), "accent": (255, 220, 0),  "tag": "ЧАТ В ШОКЕ #{n}"},
}
```

Номер серии `{n}` = счётчик опубликованных роликов канала (из БД, только чтение) + 1. Серийность сама по себе — сигнал
«это рубрика канала», а не перезалив.

## 3. Отрисовка карточек (PIL → PNG, как overlay_png)

Добавить в `clipper/authorship.py` (использует `factory.graphics` — font, pill, text_block, W, H):

```python
from PIL import Image, ImageDraw
from factory.graphics import F_HEAD, F_UI, W, H, font, text_block

def card_png(path, text, brand, kind="context"):
    """Полноэкранная прозрачная PNG: плашка по центру-верху (context) или по центру (verdict)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(F_HEAD, 64 if len(text) < 40 else 54)
    label = {"context": "КОНТЕКСТ" if brand.get("lang") == "ru" else "CONTEXT",
             "verdict": "ВЕРДИКТ" if brand.get("lang") == "ru" else "WHY IT'S FUNNY"}[kind]
    y0 = 300 if kind == "context" else 760
    d.rounded_rectangle((60, y0, W - 60, y0 + 330), radius=36, fill=brand["bg"] + (235,))
    d.text((100, y0 + 28), label, font=font(F_UI, 38), fill=brand["accent"] + (255,))
    text_block(d, text, f, W - 200, y0 + 92, stroke=0)        # fg-цвет: передать параметром, если text_block умеет
    img.save(path)

def note_png(path, text, brand):
    """Узкая плашка-«реплика автора» над субтитрами, слева, со значком канала."""
    img = Image.new("RGBA", (W, 140), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(F_UI, 46)
    tw = int(d.textlength(text, font=f))
    d.rounded_rectangle((40, 10, 40 + tw + 70, 120), radius=28, fill=brand["bg"] + (230,))
    d.text((75, 34), text, font=f, fill=brand["fg"] + (255,))
    img.save(path)

def tag_png(path, tag, brand):
    """Постоянный значок серии в правом верхнем углу (весь ролик)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(F_UI, 34)
    tw = int(d.textlength(tag, font=f))
    d.rounded_rectangle((W - tw - 90, 70, W - 40, 130), radius=20, fill=brand["bg"] + (220,))
    d.text((W - tw - 65, 80), tag, font=f, fill=brand["fg"] + (255,))
    img.save(path)
```

## 4. ffmpeg: накладка слоя на готовый clip.mp4

Делаем **отдельным проходом после render_final и ДО add_teaser** (тизер тогда покажет кадры уже с брендом, а карточка
контекста встанет в самое начало после тизера — см. ниже). Это минимально трогает существующий граф `fc`.

```python
def apply_authorship(path, sheet, brand, out_dir, n):
    """Накладывает: значок серии (весь ролик), карточку контекста 0.0–1.2 с, заметки по таймингам,
    финальную карточку последние 1.8 с. Перекодирование одно, nvenc, как в остальном editor.py."""
    from pathlib import Path
    from clipper.editor import sh            # тот же sh с ограничением потоков
    path, out_dir = Path(path), Path(out_dir)
    dur = float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]).strip())
    ctx, ver, tag = out_dir / "a_ctx.png", out_dir / "a_ver.png", out_dir / "a_tag.png"
    card_png(ctx, sheet["context"], brand, "context")
    card_png(ver, sheet["verdict"], brand, "verdict")
    tag_png(tag, brand["tag"].format(n=n), brand)
    inputs = ["-i", str(path), "-loop", "1", "-i", str(tag), "-loop", "1", "-i", str(ctx), "-loop", "1", "-i", str(ver)]
    g = ["[0:v]setpts=PTS-STARTPTS[b0]",
         "[b0][1:v]overlay=0:0:shortest=1[b1]",
         # контекст: 0–1.2 с, плавное появление/исчезновение по альфе
         "[2:v]format=rgba,fade=t=in:st=0:d=0.12:alpha=1,fade=t=out:st=1.05:d=0.15:alpha=1[c]",
         "[b1][c]overlay=0:0:shortest=1:enable='between(t,0,1.2)'[b2]",
         f"[3:v]format=rgba,fade=t=in:st={dur-1.8:.2f}:d=0.15:alpha=1[vr]",
         f"[b2][vr]overlay=0:0:shortest=1:enable='gte(t,{dur-1.8:.2f})'[b3]"]
    cur, k = "b3", 4
    for i, nt in enumerate(sheet["notes"]):
        p = out_dir / f"a_note{i}.png"
        note_png(p, nt["text"], brand)
        inputs += ["-loop", "1", "-i", str(p)]
        t0, t1 = nt["t"], nt["t"] + 1.9
        g.append(f"[{k}:v]format=rgba,fade=t=in:st={t0:.2f}:d=0.12:alpha=1[n{i}]")
        # y=1300: над зоной субтитров ASS; при cam-раскладке субтитры ниже, конфликтов нет
        g.append(f"[{cur}][n{i}]overlay=0:1300:shortest=1:enable='between(t,{t0:.2f},{t1:.2f})'[m{i}]")
        cur, k = f"m{i}", k + 1
    g.append(f"[{cur}]null[v]")
    tmp = path.with_name("auth_tmp.mp4")
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"] + inputs +
       ["-filter_complex", ";".join(g), "-map", "[v]", "-map", "0:a", "-c:a", "copy",
        "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "19", "-maxrate", "12M", "-bufsize", "24M",
        "-movflags", "+faststart", "-t", f"{dur:.2f}", str(tmp)])
    tmp.replace(path)
```

Звуковой маркер карточек (необязательно, усиливает «авторский монтаж»): короткий «вжух» бренда на 0.0 с и «дин» на
вердикте — вход `-i media/sfx/brand_whoosh.wav`, `adelay` + `amix=normalize=0`, как уже сделано для мидроллов в
render_final.

### Порядок с тизером

Сейчас: render_final → add_teaser (кульминация 1,6 с в начало) → loopify. Предлагаемый порядок:

1. render_final (как есть)
2. **apply_authorship** с `sheet["notes"]` в таймингах исходного клипа
3. add_teaser — в тизере уже видны значок и заметки; карточка контекста оказывается на 1,6–2,8 с (сразу после тизера),
   что совпадает с рекомендацией «вклад виден в первые секунды»
4. loopify — **отключить для роликов со слоем**: финальная карточка-вердикт ломает бесшовный луп. Вместо лупа вердикт.

Альтернатива для каналов-«объяснялок» (Unseen, ZXC): тизер не делать вовсе, ролик открывается карточкой контекста.
Это и есть переменная A/B №2 (см. §7).

### Опционально: голосовой вклад (TTS 1–2 с)

Политика прямо называет «тихие реакции без голосового комментария» неподходящими, а голос автора — сильнейший сигнал.
Но закадровый пересказ того, что видно, по словам Ритчи вкладом НЕ является. Поэтому голос — только для **вердикта**
(мнение/объяснение), не для пересказа: TTS-файл 1,5–2,5 с поверх финальной карточки, основной звук приглушить
`volume=0.25` на этом отрезке (`volume=enable='gte(t,X)':volume=0.25`).

## 5. Изменения в editor.make_clip (минимальные, 6 строк)

```python
def make_clip(..., channel=None, series_n=None, authorship=False):
    ...
    render_final(raw, ov, fc, out, ads, length, burst_off, (cam_h if cam else None), out_dir)
    sheet = None
    if authorship and channel:
        try:
            from clipper import authorship as _au
            sheet = _au.beat_sheet(" ".join(w["w"] for w in words), credit, "", category, channel, rs, length, words)
            if sheet:
                _au.apply_authorship(out, sheet, _au.BRAND[channel] | {"lang": lang}, out_dir, series_n or 1)
                (out_dir / "beats.json").write_text(json.dumps(sheet, ensure_ascii=False), encoding="utf-8")
        except Exception:
            sheet = None                      # слой никогда не роняет конвейер
    if rs > 5: ... add_teaser ...
    if not sheet:
        loopify(out)
    return {..., "authorship": bool(sheet), "beats": sheet}
```

Кто передаёт `channel/series_n/authorship=True`: тот, кто знает целевой канал (curator → перемонтаж из raw, raw хранится 7
дней). Проще всего: **перемонтаж уже одобренных клипов** под тест-канал отдельной командой
`python -m clipper.authorship remake <clip_id> --channel ru2`, не трогая живой run.py.

## 6. Копирайт (copywriter.py) — согласовать с роликом

* Заголовок поста = мнение/вывод канала, а не цитата стримера («Эвелон впервые увидел полицию GTA 6 — и сдался за 4 секунды»).
* Описание: 1 строка контекста + «Наш разбор: …» (вердикт) + кредит стримера со ссылкой на Twitch.
* Описание канала и названия — тоже проверяются ревьюерами (политика упоминает titles/descriptions/channel description).

## 7. Безопасный rollout

| Шаг | Что | Критерий перехода |
|---|---|---|
| 0 | Сухой прогон: `remake` 10 уже опубликованных/отклонённых клипов в docs-папку, ручной просмотр кадров (0,5 / 1,2 / 3 / конец) | нет наложений на субтитры/лицо, тексты не врут, рендер ≤ +25 с на клип |
| 1 | A/B на **GTA 6 Unseen (us3)**: чередование через день — нечётные ролики со слоем, чётные без. 14 роликов (7+7) | см. метрики ниже |
| 2 | Если выигрыш — включить на us3 всегда + ZXC Moments (dota1) | 2 недели без падения |
| 3 | GTA 6 Приколы (ru2) — **последним**: канал работает (~900 медиана), рисковать им нельзя первым. Там 5+5 через день | не хуже контроля |
| 4 | Перезапуск мёртвых каналов (en2, us2, en) только с первого ролика со слоем | — |

Почему us3: живой (медиана ~94, хиты ~1100), EN-рынок, формат «деталь/секрет» лучше всего выигрывает от объяснения, и
потеря там дешёвая. Метрики (YouTube Analytics, 48 ч после публикации): просмотры, % «смотрели / пролистнули»
(viewed vs swiped away), средний % досмотра, подписки на 1000 просмотров. Решение: слой оставляем, если медиана просмотров
и доля «смотрели» ≥ контроля; при n=7 смотреть на медиану, не среднее (один хит ломает среднее).

Откат: флаг `authorship=False` (по умолчанию) — поведение editor.py полностью прежнее.

Риски: (1) LLM-заметки могут врать о происходящем → validate + ручная проверка первых 20; (2) лишний текст на экране
перекрывает лицо в cam-раскладке → заметки только в зоне геймплея (y≥1300), контекст — сверху до начала реакции;
(3) время рендера: +1 проход nvenc ≈ 10–20 с на клип; (4) Claude CLI разлогинен (см. AUDIT 3.1) — без LLM слой выключается,
шаблонный offline-вариант на тест-канал НЕ пускать.
