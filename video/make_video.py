#!/usr/bin/env python3
"""Oka product = oka video. Accurate + fully related matrame.

Video lo aa product image, exact title, exact price/MRP/seller matrame
untayi (deal data nunchi). Invented benefit/feature/stock claim ledhu.
Image lekapothe video cheyyamu (gradient/stock photo vadamu) - product
page (destination_url) nunchi og:image theesthe adhe product image.
"""
import asyncio
import hashlib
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


_BAD_IMG = ("logo", "icon", "sprite", "favicon", "avatar", "profile",
            "placeholder", "blank", "loading", "payment", "badge",
            "rating", "star-", "whatsapp", "facebook", "instagram",
            "twitter", "youtube", "app-store", "play-store", "qr-code",
            "captcha", "1x1", "pixel")
_IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")


def _img_ok(url):
    u = url.lower()
    if not u.startswith("http") or u.startswith("data:"):
        return False
    path = urllib.parse.urlparse(u).path
    if path.endswith((".svg", ".gif", ".ico")):
        return False
    if any(b in u for b in _BAD_IMG):
        return False
    # URL lo chinna size hint unte reject (e.g. _50x50, w=80, width=100)
    for pat in (r"[_/-](\d{2,3})x(\d{2,3})(?=[._/-]|$)",
                r"[?&](?:w|width|h|height)=(\d{2,3})(?=&|$)"):
        for m in re.finditer(pat, u):
            if max(int(g) for g in m.groups()) < 250:
                return False
    return True


def _norm_url(url):
    """Dedupe key: size/tracking params teesesi canonical URL."""
    parts = urllib.parse.urlparse(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query)
         if k.lower() not in ("w", "h", "width", "height", "size",
                              "quality", "q", "utm_source", "utm_medium",
                              "utm_campaign", "ref", "srsltid")]
    return urllib.parse.urlunparse(
        (parts.scheme, parts.netloc, parts.path,
         "", urllib.parse.urlencode(q), ""))


def _srcset_best(srcset):
    """srcset nunchi biggest width candidate."""
    best, best_w = "", -1
    for part in srcset.split(","):
        bits = part.strip().split()
        if not bits:
            continue
        w = 0
        if len(bits) > 1 and bits[1].endswith("w"):
            try:
                w = int(bits[1][:-1])
            except ValueError:
                w = 0
        if w >= best_w:
            best, best_w = bits[0], w
    return best


def _jsonld_images(text):
    out = []
    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.lower() in ("image", "images", "thumbnailurl",
                                 "contenturl"):
                    if isinstance(v, str):
                        out.append(v)
                    elif isinstance(v, list):
                        out.extend(x for x in v if isinstance(x, str))
                        for x in v:
                            walk(x)
                    elif isinstance(v, dict):
                        walk(v)
                else:
                    walk(v)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)
    for m in re.finditer(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            text, re.I | re.S):
        try:
            walk(json.loads(html.unescape(m.group(1).strip())))
        except Exception:  # noqa: BLE001 - bad JSON-LD skip
            continue
    return out


def extract_image_urls(page_html, base_url, limit=12):
    """Product page nunchi SAME product gallery images (priority order).

    JSON-LD product image > og/twitter image > img gallery (srcset biggest).
    Logos/icons/sprites/chinna images filter, URL dedupe.
    """
    text = page_html or ""
    found = []
    found += _jsonld_images(text)
    for pat in (r'<meta[^>]+property=["\']og:image(?::url)?["\'][^>]+content=["\']([^"\']+)',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image',
                r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)',
                r'<link[^>]+rel=["\']image_src["\'][^>]+href=["\']([^"\']+)'):
        found += re.findall(pat, text, re.I)
    for tag in re.findall(r"<img\b[^>]*>", text, re.I):
        attrs = dict(re.findall(r'(\w[\w-]*)\s*=\s*["\']([^"\']*)["\']', tag))
        attrs = {k.lower(): v for k, v in attrs.items()}
        try:
            if int(attrs.get("width", 9999)) < 250 or \
               int(attrs.get("height", 9999)) < 250:
                continue
        except ValueError:
            pass
        cand = ""
        if attrs.get("srcset"):
            cand = _srcset_best(attrs["srcset"])
        cand = cand or attrs.get("data-src") or attrs.get("data-original") \
            or attrs.get("src") or ""
        if cand:
            found.append(cand)
    out, seen = [], set()
    for raw in found:
        url = urllib.parse.urljoin(base_url, html.unescape(str(raw).strip()))
        if not _img_ok(url):
            continue
        key = _norm_url(url)
        if key in seen:
            continue
        seen.add(key)
        out.append(url)
        if len(out) >= limit:
            break
    return out


def og_image_url(page_url):
    """Product page og:image (adhe product image). Ledante None."""
    raw, ctype, final = _fetch(page_url)
    if ctype and "html" not in ctype:
        return None
    urls = extract_image_urls(raw[:900_000].decode("utf-8", errors="replace"),
                              final, limit=1)
    return urls[0] if urls else None


def _image_dims(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
        capture_output=True, text=True)
    try:
        w, h = out.stdout.strip().split(",")[:2]
        return int(w), int(h)
    except Exception:  # noqa: BLE001
        return 0, 0


def collect_product_images(deal, workdir, limit=5):
    """Same product pictures matrame: deal image(s) + page gallery.

    Hash dedupe, chinna/logo images reject. Okka real image kuda lekapothe
    error - vere/gradient image tho video cheyyamu.
    """
    os.makedirs(workdir, exist_ok=True)
    candidates = []
    for key in ("image_urls", "images"):
        v = deal.get(key)
        if isinstance(v, list):
            candidates += [str(x) for x in v if x]
    if deal.get("image_url"):
        candidates.append(str(deal["image_url"]))
    if deal.get("destination_url"):
        try:
            raw, ctype, final = _fetch(deal["destination_url"])
            if not ctype or "html" in ctype:
                candidates += extract_image_urls(
                    raw[:900_000].decode("utf-8", errors="replace"), final)
        except Exception as e:  # noqa: BLE001 - page fail ayina deal image undachu
            print(f"WARNING: product page gallery fail ({type(e).__name__})")
    paths, seen_hash, seen_url = [], set(), set()
    for src in candidates:
        if len(paths) >= limit:
            break
        src = src.strip()
        if src.startswith("http"):
            if not _img_ok(src) or _norm_url(src) in seen_url:
                continue
            seen_url.add(_norm_url(src))
            try:
                raw, ctype, _ = _fetch(src)
            except Exception:  # noqa: BLE001
                continue
            if ctype and not ctype.startswith("image/"):
                continue
            if len(raw) < 8000:
                continue
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen_hash:
                continue
            dst = os.path.join(workdir, f"product{len(paths)}.jpg")
            with open(dst, "wb") as f:
                f.write(raw)
        elif os.path.exists(src):
            with open(src, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()
            if digest in seen_hash:
                continue
            dst = src
        else:
            continue
        w, h = _image_dims(dst)
        if min(w, h) < 300:
            continue
        seen_hash.add(digest)
        paths.append(dst)
    if not paths:
        raise ValueError("Real product image dorakaledhu - accurate video "
                         "kosam aapesthunnanu (vere/gradient image vadamu).")
    return paths


def get_image(deal, workdir):
    """Compat: first same-product image."""
    return collect_product_images(deal, workdir, limit=1)[0]


def scene_images(images, scenes=5):
    """Prathi scene ki vere same-product picture; takkuva unte cycle."""
    return [images[i % len(images)] for i in range(scenes)]


def _textfile(workdir, name, text, width):
    path = os.path.join(workdir, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(textwrap.wrap(text, width=width)) or text)
    return path


def make_video(deal, out_mp4, workdir="build"):
    os.makedirs(workdir, exist_ok=True)
    font = find_font()
    images = collect_product_images(deal, workdir, limit=5)
    scene_imgs = scene_images(images, 5)
    voice = make_voice(deal, os.path.join(workdir, "voice.mp3"))
    dur = max(20.0, min(32.0, duration(voice) + 0.6))
    d = discount(deal)
    fps = 30
    xfade_d = 0.4
    seg = (dur + xfade_d * 4) / 5
    frames = int(seg * fps)
    price_scene = (f"MRP Rs.{money(deal['mrp'])}\nIVVALA Rs.{money(deal['price'])} MATRAME!"
                   if deal.get("mrp") and d else
                   f"IVVALA Rs.{money(deal['price'])} MATRAME!")
    title_scene = deal["title"] + (f"\n{seller(deal)}" if seller(deal) else "")
    scenes = [
        ("AAGANDI!\nEe deal miss ayithe\nregret avutharu!", 78, 150, "yellow", 17),
        (title_scene, 62, 170, "white", 20),
        (price_scene, 84, 170, "yellow", 16),
        ("Price/stock change avuthayi!\nBuy mundu check cheyandi!", 68, 190, "white", 20),
        ("Buy link Telegram lo!\nJK Deals Telugu\nJOIN AVANDI!", 76, 170, "yellow", 24),
    ]
    # Zoom/pan directions prathi scene ki vere (same image cycle ayina fresh)
    moves = [("min(1+0.0016*on,1.18)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
             ("1.16", "(iw-iw/zoom)*on/%d" % frames, "ih/2-(ih/zoom/2)"),
             ("min(1.18-0.0016*on,1.18)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
             ("1.16", "(iw-iw/zoom)*(1-on/%d)" % frames, "(ih-ih/zoom)*on/%d" % frames),
             ("min(1+0.0012*on,1.14)", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*(1-on/%d)" % frames)]
    filters = []
    for i, (text, size, y, color, wrap) in enumerate(scenes):
        tf = _textfile(workdir, f"scene{i}.txt", text, wrap)
        z, zx, zy = moves[i]
        chain = (
            f"[{i}:v]split=2[bg{i}][fg{i}];"
            f"[bg{i}]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,gblur=sigma=45,eq=brightness=-0.22:saturation=1.25,"
            f"vignette=PI/4[bgb{i}];"
            f"[fg{i}]scale=1080:1080:force_original_aspect_ratio=increase,"
            f"crop=1080:1080,zoompan=z='{z}':x='{zx}':y='{zy}':d={frames}:"
            f"s=1000x1000:fps={fps}[fgz{i}];"
            f"[bgb{i}][fgz{i}]overlay=(W-w)/2:600,"
            f"drawbox=x=40:y=520:w=1000:h=8:color=yellow@0.9:t=fill")
        # Discount sticker (exact discount matrame) prathi scene paina
        if d:
            chain += (f",drawtext=expansion=none:fontfile={font}:"
                      f"text='-{d}% OFF':fontsize=64:fontcolor=white:"
                      f"box=1:boxcolor=red@0.92:boxborderw=22:x=w-text_w-50:y=60")
        # Price badge kindha (exact price)
        chain += (f",drawtext=expansion=none:fontfile={font}:"
                  f"text='Rs.{money(deal['price'])}':fontsize=72:fontcolor=black:"
                  f"box=1:boxcolor=yellow@0.95:boxborderw=24:"
                  f"x=(w-text_w)/2:y=1660")
        chain += (f",drawtext=expansion=none:fontfile={font}:textfile={tf}:"
                  f"fontsize={size}:fontcolor={color}:borderw=7:bordercolor=black:"
                  f"box=1:boxcolor=black@0.42:boxborderw=18:line_spacing=14:"
                  f"x=(w-text_w)/2:y={y},"
                  f"trim=duration={seg:.3f},setpts=PTS-STARTPTS,fps={fps},"
                  f"format=yuv420p[s{i}]")
        filters.append(chain)
    transitions = ["fade", "slideleft", "fade", "slideright"]
    cur = "s0"
    for i in range(1, 5):
        offset = i * seg - xfade_d * i
        nxt = f"x{i}"
        filters.append(
            f"[{cur}][s{i}]xfade=transition={transitions[i-1]}:"
            f"duration={xfade_d}:offset={offset:.3f}[{nxt}]")
        cur = nxt
    bar = _textfile(workdir, "bar.txt", f"Telegram: {TELEGRAM}   |   #ad", 40)
    filters.append(
        f"[{cur}]drawbox=x=0:y=ih-150:w=iw:h=150:color=black@0.72:t=fill,"
        f"drawtext=expansion=none:fontfile={font}:textfile={bar}:fontsize=46:"
        f"fontcolor=white:x=(w-text_w)/2:y=h-100[vout]")
    cmd = ["ffmpeg", "-y"]
    for img in scene_imgs:
        cmd += ["-loop", "1", "-t", f"{seg:.3f}", "-i", img]
    cmd += ["-i", voice, "-filter_complex", ";".join(filters),
            "-map", "[vout]", "-map", "5:a", "-t", f"{dur:.2f}", "-r", str(fps),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
            "-shortest", out_mp4]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out_mp4
