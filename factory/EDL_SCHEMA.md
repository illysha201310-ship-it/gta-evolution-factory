# EDL schema (edit decision list) — contract between Production Manager and Video Editor

```json
{
  "title": "GTA: полиция тогда и сейчас",
  "lang": "ru",
  "voice": "ru-RU-DmitryNeural",          // edge-tts voice; en-US-GuyNeural, de-DE-ConradNeural ...
  "music": null,                           // path to licensed/own track or null (synth bed is used)
  "segments": [
    {
      "type": "card",                      // generated graphic (no footage needed)
      "kicker": "GTA EVOLUTION",           // small label on top
      "headline": "Полиция 2004 → 2026",   // big text
      "sub": "Сколько звёзд выдержишь?",   // optional
      "year": "2004",                      // optional big year badge
      "voice": "Text read by the narrator during this segment",
      "min_sec": 2.5                       // segment lasts max(voice length, min_sec)
    },
    {
      "type": "compare",                   // the signature THEN | NOW split screen
      "top":    {"src": "media/library/sa_police.mp4", "in": 3.0, "label": "GTA SA · 2004"},
      "bottom": {"src": "media/library/gta5_police.mp4", "in": 10.0, "label": "GTA V · 2013"},
      "voice": "...", "min_sec": 4
    },
    {
      "type": "clip",                      // single full-screen clip, auto-cropped to 9:16
      "src": "media/library/x.mp4", "in": 0, "label": "GTA IV · 2008",
      "voice": "...", "min_sec": 3
    }
  ],
  "cta": "А ты помнишь первую погоню? Пиши в комментариях"
}
```

Rules: missing `src` files fall back to a branded card that states which shot is missing
(the render never silently invents footage). Captions are generated from the voice track
word timings. Output: 1080x1920, 30 fps, H.264, AAC, loudness normalized to -14 LUFS.
