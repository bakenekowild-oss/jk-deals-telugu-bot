#!/usr/bin/env python3
"""Oka product = oka video. Accurate + fully related matrame.

Video lo aa product image, exact title, exact price/MRP/seller matrame
untayi (deal data nunchi). Invented benefit/feature/stock claim ledhu.
Image lekapothe video cheyyamu (gradient/stock photo vadamu) - product
page (destination_url) nunchi og:image theesthe adhe product image.
"""
import asyncio
import html
import json
import os
import re
import subprocess
import textwrap
import urllib.parse
import urllib.request

FONT_CANDIDATES = [
    os.environ.get("FONT_PATH", ""),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
]
VOICE = os.environ.get("TTS_VOICE", "te-IN-ShrutiNeural")
TELEGRAM = "@JKDealsTelugu"
UA = "Mozilla/5.0 (compatible; JKDealsTeluguBot/1.0; +https://t.me/JKDealsTelugu)"


def find_font():
    for f in FONT_CANDIDATES:
        if f and os.path.exists(f):
            return f
    out = subprocess.run(["fc-match", "-f", "%{file}", "DejaVu Sans:bold"],
                         capture_output=True, text=True)
    if out.stdout and os.path.exists(out.stdout):
        return out.stdout
    raise SystemExit("Bold font dorakaledhu. FONT_PATH env set cheyandi.")


def money(v):
    v = float(v)
    return str(int(v)) if v == int(v) else f"{v:.2f}"


def discount(deal):
    mrp, price = deal.get("mrp"), deal.get("price")
    if mrp and price and float(mrp) > float(price):
        return round((float(mrp) - float(price)) * 100 / float(mrp))
    return 0


def seller(deal):
    return str(deal.get("merchant") or deal.get("seller") or "").strip()


def script_text(deal):
    """Trendy Telugu script - exact deal data matrame, invented claims levu."""
    d = discount(deal)
    parts = ["Aagandi! Ee deal miss ayithe regret avutharu!",
             f"{deal['title']}."]
    if seller(deal):
        parts.append(f"{seller(deal)} lo undhi.")
    if deal.get("mrp") and d:
        parts.append(f"MRP {money(deal['mrp'])} rupees, kani ivvala "
                     f"{money(deal['price'])} rupees ke! {d} percent OFF!")
    else:
        parts.append(f"Ivvala price {money(deal['price'])} rupees!")
    parts += ["Price mariyu stock change avuthayi, buy chese mundu check cheyandi.",
              "Buy link Telegram lo undhi. JK Deals Telugu join avandi!",
              "Roju best deals akkade!"]
    return " ".join(parts)


def caption(deal):
    d = discount(deal)
    lines = [f"🔥 {deal['title']} — ₹{money(deal['price'])} matrame! 😱"]
    if deal.get("mrp") and d:
        lines.append(f"MRP ₹{money(deal['mrp'])} | {d}% OFF | {seller(deal)}")
    elif seller(deal):
        lines.append(seller(deal))
    lines += ["", "🛍️ Buy link Telegram lo: https://t.me/JKDealsTelugu",
              "👉 Roju best deals kosam JK Deals Telugu join avandi!",
              "🎬 Telugu 3D Stories: @jkeditalz_ | YouTube @Jkeditalz", "",
              "Prices change avuthayi, buy chese mundu check cheyandi. #ad",
              "#JKDealsTelugu #TeluguDeals #DealOfTheDay #ShoppingDeals "
              "#TeluguShopping #LootDeal #PriceDrop"]
    return "\n".join(lines)


def yt_title(deal):
    d = discount(deal)
    off = f" {d}% OFF" if d else ""
    return f"{deal['title']} ₹{money(deal['price'])} Ke! 🔥{off} | JK Deals Telugu #Shorts"[:100]


async def _tts(text, out):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate="+8%").save(out)


def make_voice(deal, out_mp3):
    try:
        asyncio.run(_tts(script_text(deal), out_mp3))
    except Exception as e:  # noqa: BLE001
        print(f"WARNING: edge-tts fail ({type(e).__name__}); silent fallback.")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
             "-t", "27", "-q:a", "9", out_mp3],
            check=True, capture_output=True)
    return out_mp3


def duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "json", path], capture_output=True, text=True, check=True)
    return float(json.loads(out.stdout)["format"]["duration"])


def _fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get_content_type(), r.geturl()


def og_image_url(page_url):
    """Product page og:image (adhe product image). Ledante None."""
    raw, ctype, final = _fetch(page_url)
    if ctype and "html" not in ctype:
        return None
    text = raw[:600_000].decode("utf-8", errors="replace")
    for pat in (r'<meta[^>]+property=["\']og:image(?::url)?["\'][^>]+content=["\']([^"\']+)',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image',
                r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)'):
        m = re.search(pat, text, re.I)
        if m:
            return urllib.parse.urljoin(final, html.unescape(m.group(1)))
    return None


def get_image(deal, workdir):
    """Exact product image matrame; lekapothe error (video aaguthundi)."""
    src = str(deal.get("image_url") or "").strip()
    if not src and deal.get("destination_url"):
        src = og_image_url(deal["destination_url"]) or ""
    if not src:
        raise ValueError("Product image ledhu - accurate video kosam aapesthunnanu "
                         "(vere/gradient image vadamu).")
    dst = os.path.join(workdir, "product.jpg")
    if src.startswith("http"):
        raw, ctype, _ = _fetch(src)
        if ctype and not ctype.startswith("image/"):
            raise ValueError(f"Image URL image kaadhu ({ctype}) - aapesthunnanu.")
        if len(raw) < 3000:
            raise ValueError("Product image chala chinnadhi - aapesthunnanu.")
        with open(dst, "wb") as f:
            f.write(raw)
        return dst
    if os.path.exists(src):
        return src
    raise ValueError("Product image dorakaledhu - aapesthunnanu.")


def _textfile(workdir, name, text, width):
    path = os.path.join(workdir, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(textwrap.wrap(text, width=width)) or text)
    return path


def make_video(deal, out_mp4, workdir="build"):
    os.makedirs(workdir, exist_ok=True)
    font = find_font()
    img = get_image(deal, workdir)
    voice = make_voice(deal, os.path.join(workdir, "voice.mp3"))
    dur = max(20.0, min(32.0, duration(voice) + 0.6))
    d = discount(deal)
    fps, frames = 30, int(dur * 30)
    t1, t2, t3, t4 = dur * 0.12, dur * 0.32, dur * 0.58, dur * 0.82
    price_scene = (f"MRP Rs.{money(deal['mrp'])}\nIVVALA Rs.{money(deal['price'])} MATRAME!\n{d}% OFF"
                   if deal.get("mrp") and d else
                   f"IVVALA Rs.{money(deal['price'])} MATRAME!")
    title_scene = deal["title"] + (f"\n{seller(deal)}" if seller(deal) else "")
    scenes = [
        ("AAGANDI!\nEe deal miss ayithe\nregret avutharu!", 76, 180, "yellow", 0, t1, 17),
        (title_scene, 60, 220, "white", t1, t2, 20),
        (price_scene, 80, 200, "yellow", t2, t3, 16),
        ("Price/stock change avuthayi!\nBuy mundu check cheyandi!\nLate cheyyakandi!",
         72, 220, "white", t3, t4, 18),
        ("Buy link Telegram lo!\nJK Deals Telugu\nJOIN AVANDI!", 76, 200, "yellow", t4, dur, 17),
    ]
    # Product image full-frame related ga: blurred bg + sharp product centre.
    filters = [
        "[0:v]split=2[bg0][fg0]",
        "[bg0]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        "gblur=sigma=40,eq=brightness=-0.25[bg]",
        "[fg0]scale=980:980:force_original_aspect_ratio=decrease[fg]",
        "[bg][fg]overlay=(W-w)/2:620[base]",
    ]
    cur = "base"
    for i, (text, size, y, color, start, end, wrap) in enumerate(scenes):
        tf = _textfile(workdir, f"scene{i}.txt", text, wrap)
        nxt = f"v{i}"
        filters.append(
            f"[{cur}]drawtext=expansion=none:fontfile={font}:textfile={tf}:fontsize={size}:"
            f"fontcolor={color}:borderw=6:bordercolor=black:line_spacing=14:"
            f"x=(w-text_w)/2:y={y}:enable='between(t,{start:.2f},{end:.2f})'[{nxt}]")
        cur = nxt
    bar = _textfile(workdir, "bar.txt", f"Telegram: {TELEGRAM}   |   #ad", 40)
    filters.append(
        f"[{cur}]drawbox=x=0:y=ih-190:w=iw:h=190:color=black@0.65:t=fill,"
        f"drawtext=expansion=none:fontfile={font}:textfile={bar}:fontsize=44:"
        f"fontcolor=white:x=(w-text_w)/2:y=h-125[vout]")
    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", img, "-i", voice,
           "-filter_complex", ";".join(filters),
           "-map", "[vout]", "-map", "1:a", "-t", f"{dur:.2f}", "-r", str(fps),
           "-c:v", "libx264", "-preset", "medium", "-crf", "20",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
           "-shortest", out_mp4]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out_mp4
