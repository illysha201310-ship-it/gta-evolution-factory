"""Рекламный блок в описании каждого ролика — уместно и по правилам.
• Игровые каналы → ключи игр (Eneba / Kinguin); OBSCURA → VPN/приватность (NordVPN / Proton / Surfshark).
• Маркировка по немецкому праву: «Werbung / Anzeige» рядом со ссылкой (партнёрская ссылка = реклама).
• Пустая ссылка = блок не добавляется (ничего не выдумываем). Ссылки владелец получает при регистрации в партнёрках,
  вписывает в setting promo_links: {"eneba": "https://…", "nordvpn": "https://…", …}.
"""
import json

from company import db

PLAN = {  # slot → какие партнёрки уместны (по порядку приоритета)
    "ru2": ["eneba", "kinguin"], "en": ["eneba", "kinguin"], "us3": ["eneba", "kinguin"], "us2": ["eneba", "kinguin"],
    "en2": ["eneba", "kinguin"], "dota1": ["skinport", "nordvpn"], "obscura": ["nordvpn", "proton", "surfshark"],
}
TEXT = {
    "eneba": {"ru": "🎮 Ключи игр дешевле (GTA, Steam, PS, Xbox): {u}", "en": "🎮 Cheaper game keys (GTA, Steam, PS, Xbox): {u}"},
    "kinguin": {"ru": "🎮 Игры и ключи со скидкой: {u}", "en": "🎮 Discounted games & keys: {u}"},
    "nordvpn": {"ru": "🛡 Защити приватность в сети — NordVPN: {u}", "en": "🛡 Protect your privacy online — NordVPN: {u}"},
    "proton": {"ru": "🛡 Proton — приватная почта и VPN: {u}", "en": "🛡 Proton — private email & VPN: {u}"},
    "skinport": {"ru": "🗡 Скины Dota 2 / CS2 без переплат — Skinport: {u}", "en": "🗡 Dota 2 / CS2 skins marketplace — Skinport: {u}"},
    "surfshark": {"ru": "🛡 Surfshark VPN: {u}", "en": "🛡 Surfshark VPN: {u}"},
}
LABEL = {"ru": "Werbung / Anzeige — партнёрская ссылка: при покупке канал получает комиссию, для тебя цена не меняется.",
         "en": "Werbung / Ad — affiliate link: we may earn a commission at no extra cost to you."}


def block(con, slot, lang="en"):
    links = json.loads(db.setting(con, "promo_links") or "{}")
    lang = "ru" if (lang or "").startswith("ru") else "en"
    rows = [TEXT[k][lang].format(u=links[k]) for k in PLAN.get(slot, []) if links.get(k)]
    if not rows:
        return ""
    return "\n\n" + "\n".join(rows[:2]) + "\n" + LABEL[lang]


def add(con, slot, desc, lang="en"):
    """добавить блок в описание (не дублируя и не вылезая за 5000 символов)"""
    b = block(con, slot, lang)
    if not b or "Werbung" in (desc or ""):
        return desc
    return ((desc or "") + b)[:4990]
