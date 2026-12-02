"""
OLX.uz -> Telegram kanal boti.
Toshkentdagi kvartira e'lonlarini olib, yangilarini kanalga joylaydi.
Narxi "Kelishilgan" (Договорная) bo'lgan e'lonlar o'tkazib yuboriladi.

GitHub Actions har soatda ishga tushiradi. AI yoki obuna kerak emas.
"""
import html
import json
import os
import re
import sys
import time

import requests

# ====================== SOZLAMALAR ======================

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
CHANNEL_ID = os.environ.get("CHANNEL_ID", "").strip() or "@olx_uy_elonlari"
CHANNEL_TITLE = "OLX uylari | Toshkent"
CHANNEL_LINK = "https://t.me/olx_uy_elonlari"
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"  # 1 bo'lsa kanalga yubormaydi, faqat logga yozadi

# Qidiruv sahifalari (eng yangilari birinchi). Keraksizini o'chirib qo'yishingiz mumkin.
SEARCH_URLS = [
    # Sotuv
    "https://www.olx.uz/nedvizhimost/kvartiry/prodazha/tashkent/?search%5Border%5D=created_at%3Adesc",
    # Uzoq muddatli ijara
    "https://www.olx.uz/nedvizhimost/kvartiry/arenda-dolgosrochnaya/tashkent/?search%5Border%5D=created_at%3Adesc",
]
PAGES_PER_URL = 3          # har bir qidiruvdan nechta sahifa olinadi (2 x 3 = 6 sahifa)
MAX_POSTS_PER_RUN = 15     # bir ishga tushishda ko'pi bilan nechta post
FIRST_RUN_POSTS = 5        # birinchi marta ishga tushganda kanalni to'ldirib yubormaslik uchun
PHOTOS_PER_POST = 8        # har bir postdagi rasm soni (Telegram limiti 10)
SKIP_TORG = False          # True qilsangiz "torg bor" e'lonlar ham o'tkazib yuboriladi
SEEN_FILE = "seen.json"
SEEN_LIMIT = 5000

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "ru-RU,ru;q=0.9,uz;q=0.8",
}

# =======================================================

session = requests.Session()
session.headers.update(HEADERS)


def log(*a):
    print(*a, flush=True)


# ---------------- Ko'rilgan e'lonlar ----------------

def load_seen():
    try:
        with open(SEEN_FILE, encoding="utf-8") as f:
            return [str(x) for x in json.load(f)]
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(seen[-SEEN_LIMIT:], f)


# ---------------- OLX ----------------

def get(url, **kw):
    for attempt in range(3):
        try:
            r = session.get(url, timeout=30, **kw)
            if r.status_code == 200:
                return r
            log(f"  ! {r.status_code} {url}")
        except requests.RequestException as e:
            log(f"  ! xato {url}: {e}")
        time.sleep(3 * (attempt + 1))
    return None


def extract_ids(page_html):
    """Qidiruv sahifasidan e'lon ID'larini (tartibi saqlangan holda) ajratib oladi."""
    ids = []

    # 1) Sahifaga joylangan JSON holat
    m = re.search(r'window\.__PRERENDERED_STATE__\s*=\s*("(?:[^"\\]|\\.)*")\s*;', page_html, re.S)
    if m:
        try:
            state = json.loads(json.loads(m.group(1)))
            ads = state.get("listing", {}).get("listing", {}).get("ads", [])
            ids += [str(a["id"]) for a in ads if a.get("id")]
        except Exception as e:  # noqa: BLE001
            log(f"  ! JSON holatni o'qib bo'lmadi: {e}")

    # 2) Zaxira: e'lon kartochkalari
    if not ids:
        ids += re.findall(r'data-cy="l-card"[^>]*?\bid="(\d+)"', page_html)
        ids += re.findall(r'\bid="(\d+)"[^>]*?data-cy="l-card"', page_html)

    out, seen = [], set()
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def page_url(url, page):
    if page == 1:
        return url
    return url + ("&" if "?" in url else "?") + f"page={page}"


def collect_ids():
    all_ids, seen = [], set()
    for base in SEARCH_URLS:
        for p in range(1, PAGES_PER_URL + 1):
            url = page_url(base, p)
            r = get(url)
            if not r:
                continue
            ids = extract_ids(r.text)
            log(f"  {len(ids):>3} ta e'lon: {url}")
            for i in ids:
                if i not in seen:
                    seen.add(i)
                    all_ids.append(i)
            time.sleep(2)
    return all_ids


def fetch_offer(ad_id):
    r = get(f"https://www.olx.uz/api/v1/offers/{ad_id}/")
    if not r:
        return None
    try:
        return r.json().get("data")
    except ValueError:
        return None


# ---------------- E'lonni tahlil qilish ----------------

def find_param(params, keys=(), names=()):
    for p in params:
        if p.get("key") in keys:
            return p
    for p in params:
        n = (p.get("name") or "").lower()
        if any(s in n for s in names):
            return p
    return None


def param_label(p):
    if not p:
        return None
    v = p.get("value") or {}
    return v.get("label") or v.get("key")


def price_info(offer):
    """(narx matni, yaroqli_mi) qaytaradi. Masalan: ('$68,000 · OLX: у.е.', True)"""
    p = find_param(offer.get("params", []), keys=("price",))
    if not p:
        return None, False
    v = p.get("value") or {}
    label = (v.get("label") or "").strip()
    low = label.lower()
    amount = v.get("value")
    arranged = v.get("arranged") or not amount or "договор" in low or "kelish" in low
    if arranged:
        return label, False
    if SKIP_TORG and v.get("negotiable"):
        return label, False

    cur = (v.get("currency") or "").upper()
    olx_cur = re.sub(r"^[\d\s.,]+", "", label).strip() or cur
    try:
        num = f"{int(float(amount)):,}"
    except (TypeError, ValueError):
        num = str(amount)
    if cur in ("USD", "UYE", "YE") or "у.е" in low or "$" in label:
        text = f"${num}"
    else:
        text = f"{num} so'm"
    if olx_cur:
        text += f" · OLX: {olx_cur}"
    if v.get("negotiable"):
        text += " · torg bor"
    return text, True


def photos(offer):
    out = []
    for ph in offer.get("photos", [])[:PHOTOS_PER_POST]:
        link = ph.get("link")
        if link:
            out.append(link.replace("{width}", "1000").replace("{height}", "750"))
    return out


def clean_description(text):
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).replace("\r", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def tg_len(s):
    """Telegram matn uzunligini (teglarsiz, UTF-16 bo'yicha) hisoblaydi."""
    visible = html.unescape(re.sub(r"<[^>]+>", "", s))
    return len(visible.encode("utf-16-le")) // 2


def short_number(label):
    m = re.search(r"\d+(?:[.,]\d+)?", str(label or ""))
    return m.group(0) if m else None


def format_date(iso):
    m = re.match(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})", iso or "")
    return f"{m.group(1)} {m.group(2)}" if m else None


CAPTION_LIMIT = 1024


def build_caption(offer, price):
    e = html.escape
    params = offer.get("params", [])
    rooms = param_label(find_param(params, ("number_of_rooms", "rooms"), ("количество комнат", "xonalar soni")))
    area = param_label(find_param(params, ("total_area",), ("общая площадь", "umumiy maydon")))
    floor = param_label(find_param(params, ("floor",), ("этаж", "qavat")))
    floors = param_label(find_param(params, ("total_floors", "floors_in_building"), ("этажность", "qavatlar soni")))
    repair = param_label(find_param(params, ("repairs", "repair"), ("ремонт", "ta'mir")))

    loc = offer.get("location") or {}
    district = (loc.get("district") or {}).get("name")
    seller = ((offer.get("user") or {}).get("name") or "").strip()
    date = format_date(offer.get("created_time") or offer.get("last_refresh_time"))
    title = (offer.get("title") or "").strip()

    # --- Yuqori qism ---
    top = ["🏡 <b>SIZ UCHUN YANGI UY</b>"]
    if title:
        top.append(e(title))
    top.append(f"💵 <b>{e(price)}</b>")
    size = []
    if short_number(area):
        size.append(f"📐 {short_number(area)} m²")
    if short_number(rooms):
        size.append(f"🚪 {short_number(rooms)} xona")
    if size:
        top.append("  ·  ".join(size))
    top.append("📍 Toshkent" + (f" · {e(district)}" if district else ""))
    if floor:
        top.append(f"🏢 Qavat: {e(str(floor))}" + (f" / {e(str(floors))}" if floors else ""))
    if repair:
        top.append(f"🛠 {e(str(repair))}")
    if seller:
        top.append(f"👤 {e(seller)}")
    if date:
        top.append(f"📅 {date}")

    # --- Pastki qism ---
    url = e(offer.get("url", ""), quote=True)
    bottom = [
        f'🔗 <a href="{url}">OLX\'da to\'liq ko\'rish</a>',
        f'📢 <a href="{e(CHANNEL_LINK, quote=True)}">{e(CHANNEL_TITLE)} — obuna bo\'ling</a>',
        "<i>Manba: OLX. Narx va mavjudlikni sotuvchidan aniqlashtiring.</i>",
    ]

    # --- Ochiladigan blok: xususiyatlar + tavsif ---
    feats = []
    for p in params:
        if p.get("key") == "price":
            continue
        name, val = p.get("name"), param_label(p)
        if name and val:
            feats.append(f"{e(name)}: {e(str(val))}")
    desc = clean_description(offer.get("description"))

    def assemble(n_feats, desc_text):
        q = ["📋 Xususiyatlar va to'liq tavsifni ochish", ""]
        if n_feats:
            q.append("📋 <b>E'LONDAGI XUSUSIYATLAR</b>")
            q += feats[:n_feats]
        if desc_text:
            q += ["", "📝 <b>SOTUVCHI TAVSIFI</b>", e(desc_text)]
        quote = "<blockquote expandable>" + "\n".join(q) + "</blockquote>"
        return "\n".join(top) + "\n\n" + quote + "\n" + "\n".join(bottom)

    # Telegram rasm izohi 1024 belgi bilan cheklangan: avval tavsifni, keyin xususiyatlarni qisqartiramiz
    n = len(feats)
    while n >= 0:
        base = assemble(n, "")
        room = CAPTION_LIMIT - tg_len(base) - 30  # sarlavhalar va "..." uchun zaxira
        if room >= 0:
            if desc and room > 40:
                d = desc
                while tg_len(e(d)) > room:
                    d = d[: max(0, len(d) - max(10, (tg_len(e(d)) - room)))]
                d = d.rstrip()
                if d != desc:
                    d += "…"
                return assemble(n, d)
            return base
        n -= 1
    return "\n".join(top + [""] + bottom)


# ---------------- Telegram ----------------

def tg(method, payload):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    for _ in range(4):
        r = requests.post(url, json=payload, timeout=60)
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if data.get("ok"):
            return True
        retry = (data.get("parameters") or {}).get("retry_after")
        if retry:
            log(f"  Telegram kutishni so'radi: {retry}s")
            time.sleep(retry + 1)
            continue
        log(f"  ! Telegram {method}: {data.get('description') or r.text[:200]}")
        return False
    return False


def post(offer, caption, pics):
    if DRY_RUN:
        log("---- DRY RUN ----\n" + caption + f"\n[{len(pics)} ta rasm]\n")
        return True
    if len(pics) >= 2:
        media = [{"type": "photo", "media": u} for u in pics]
        media[0].update(caption=caption, parse_mode="HTML")
        if tg("sendMediaGroup", {"chat_id": CHANNEL_ID, "media": media}):
            return True
    if len(pics) >= 1:
        if tg("sendPhoto", {"chat_id": CHANNEL_ID, "photo": pics[0], "caption": caption, "parse_mode": "HTML"}):
            return True
    return tg("sendMessage", {"chat_id": CHANNEL_ID, "text": caption, "parse_mode": "HTML"})


# ---------------- Asosiy ----------------

def main():
    if not BOT_TOKEN and not DRY_RUN:
        log("BOT_TOKEN topilmadi. GitHub > Settings > Secrets > Actions ga qo'shing.")
        sys.exit(1)

    seen = load_seen()
    seen_set = set(seen)
    first_run = not seen
    log(f"Ko'rilgan e'lonlar: {len(seen)}. Birinchi ishga tushish: {first_run}")

    ids = collect_ids()
    if not ids:
        log("OLX'dan birorta ham e'lon olinmadi (sayt bloklagan yoki tuzilishi o'zgargan bo'lishi mumkin).")
        sys.exit(1)

    new_ids = [i for i in ids if i not in seen_set]
    log(f"Jami: {len(ids)}, yangi: {len(new_ids)}")

    limit = FIRST_RUN_POSTS if first_run else MAX_POSTS_PER_RUN
    to_post = new_ids[:limit]
    # Qolganlarini (birinchi ishga tushishda) ko'rilgan deb belgilaymiz
    if first_run:
        for i in new_ids[limit:]:
            seen.append(i)
            seen_set.add(i)

    posted = skipped = 0
    for ad_id in reversed(to_post):  # eskisidan yangisiga — kanalda tartib to'g'ri bo'ladi
        offer = fetch_offer(ad_id)
        time.sleep(1)
        if not offer:
            log(f"  ? {ad_id}: ma'lumot olinmadi, keyingi safar qayta uriniladi")
            continue
        price, ok = price_info(offer)
        if not ok:
            log(f"  - {ad_id}: o'tkazildi (narx: {price})")
            skipped += 1
        else:
            if not post(offer, build_caption(offer, price), photos(offer)):
                log(f"  ! {ad_id}: yuborilmadi, keyingi safar qayta uriniladi")
                continue
            posted += 1
            log(f"  + {ad_id}: joylandi")
            time.sleep(3)
        seen.append(ad_id)
        seen_set.add(ad_id)
        if not DRY_RUN:
            save_seen(seen)

    if not DRY_RUN:
        save_seen(seen)
    log(f"Tayyor. Joylandi: {posted}, kelishilgan narx tufayli o'tkazildi: {skipped}")


if __name__ == "__main__":
    main()
