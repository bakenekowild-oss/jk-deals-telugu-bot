#!/usr/bin/env python3
"""Oka product = oka video. Accurate + fully related matrame.

Video lo aa product image, exact title, exact price/MRP/seller matrame
untayi (deal data nunchi). Invented benefit/feature/stock claim ledhu.
Image lekapothe video cheyyamu (gradient/stock photo vadamu) - product
page (destination_url) nunchi og:image theesthe adhe product image.
"""
import asyncio
import math
import struct
import wave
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
VOICE = os.environ.get("TTS_VOICE", "te-IN-MohanNeural")
TTS_RATE = os.environ.get("TTS_RATE", "+18%")
VIDEO_SECONDS = 10.0
TRANSITIONS = ["fade", "slideleft", "circleopen", "wipeleft", "fade"]
TELEGRAM = "@JKDealsTelugu"
# User rule (2026-12-26): voice ON + soft background music under voice.
MUSIC_ENABLED = os.environ.get("DEAL_MUSIC", "1") not in ("0", "false", "False")
MUSIC_VOLUME_DB = float(os.environ.get("DEAL_MUSIC_VOLUME_DB", "-22"))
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
    """10-second fast script. Exact data matrame, last lo bio CTA."""
    d = discount(deal)
    title = " ".join(str(deal["title"]).split())[:70]
    if deal.get("mrp") and d:
        price = (f"MRP {money(deal['mrp'])} rupees, ivvala "
                 f"{money(deal['price'])} rupees ke! {d} percent OFF!")
    else:
        price = f"Ivvala {money(deal['price'])} rupees ke!"
    return f"{title}. {price} Buy link Telegram lo undhi, bio lo link undhi!"


def caption(deal):
    d = discount(deal)
    lines = ["#ad",
             f"🔥 {deal['title']} — ₹{money(deal['price'])} matrame! 😱"]
    if deal.get("mrp") and d:
        lines.append(f"MRP ₹{money(deal['mrp'])} | {d}% OFF | {seller(deal)}")
    elif seller(deal):
        lines.append(seller(deal))
    lines += ["", f"🛍️ Buy link (affiliate): {deal['url']}",
              "📢 Daily deals Telegram lo: https://t.me/JKDealsTelugu",
              "👉 Roju best deals kosam JK Deals Telugu join avandi!",
              "🎬 Telugu 3D Stories: @jkeditalz_ | YouTube @Jkeditalz", "",
              "Prices change avuthayi, buy chese mundu check cheyandi.",
              "#JKDealsTelugu #TeluguDeals #DealOfTheDay #ShoppingDeals "
              "#TeluguShopping #LootDeal #PriceDrop"]
    return "\n".join(lines)


def yt_title(deal):
    d = discount(deal)
    off = f" {d}% OFF" if d else ""
    return f"{deal['title']} ₹{money(deal['price'])} Ke! 🔥{off} | JK Deals Telugu #Shorts"[:100]


async def _tts(text, out):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate=TTS_RATE).save(out)


def make_voice(deal, out_mp3):
    # Voice fail ayithe video post cheyyamu (silent video vadhu).
    asyncio.run(_tts(script_text(deal), out_mp3))
    return out_mp3


def make_background_music(out_wav, seconds=VIDEO_SECONDS, sample_rate=44100):
    """Licence-safe music: original chord pad generated in code.

    No external/downloaded track, sample or melody is used, so there is
    no copyright/licence dependency. Soft C-G-Am-F pad, gentle pulse,
    fade in/out; final level/ducking is applied in the ffmpeg mix.
    """
    chords = [(261.63, 329.63, 392.00), (196.00, 246.94, 293.66),
              (220.00, 261.63, 329.63), (174.61, 220.00, 261.63)]
    total = int(seconds * sample_rate)
    frames = bytearray()
    for i in range(total):
        t = i / sample_rate
        chord = chords[int(t / (seconds / len(chords))) % len(chords)]
        # Crossfade chord changes over 0.4s to avoid clicks.
        pos = (t % (seconds / len(chords)))
        nxt = chords[(int(t / (seconds / len(chords))) + 1) % len(chords)]
        blend = max(0.0, min(1.0, (pos - (seconds / len(chords) - 0.4)) / 0.4))
        val = 0.0
        for a, b in zip(chord, nxt):
            val += (1 - blend) * math.sin(2 * math.pi * a * t)
            val += blend * math.sin(2 * math.pi * b * t)
            val += 0.25 * math.sin(4 * math.pi * a * t)  # soft harmonic
        pulse = 0.82 + 0.18 * math.sin(2 * math.pi * 2 * t)
        fade = min(1.0, t / 0.6, max(0.0, (seconds - t) / 0.8))
        sample = int(max(-1.0, min(1.0, val / 4.5 * pulse * fade)) * 32767)
        frames += struct.pack("<hh", sample, sample)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sample_rate)
        w.writeframes(bytes(frames))
    return out_wav


def audio_filters(voice_idx, music_idx, tempo, dur):
    """Voice first; music low (-22dB default) and sidechain-ducked."""
    if music_idx is None:
        return [f"[{voice_idx}:a]atempo={tempo:.3f},apad,atrim=0:{dur:.2f},"
                f"loudnorm=I=-16:TP=-1.5:LRA=11[aout]"]
    vol = max(-36.0, min(-12.0, MUSIC_VOLUME_DB))
    return [
        f"[{voice_idx}:a]atempo={tempo:.3f},apad,atrim=0:{dur:.2f},"
        f"asplit=2[voice][voicekey]",
        f"[{music_idx}:a]atrim=0:{dur:.2f},asetpts=PTS-STARTPTS,"
        f"volume={vol:.1f}dB,afade=t=in:st=0:d=0.6,"
        f"afade=t=out:st={max(0.0, dur-0.8):.2f}:d=0.8[music]",
        "[music][voicekey]sidechaincompress=threshold=0.02:ratio=8:"
        "attack=20:release=350:makeup=1[ducked]",
        "[voice][ducked]amix=inputs=2:duration=first:normalize=0,"
        "loudnorm=I=-16:TP=-1.5:LRA=11,alimiter=limit=0.95[aout]",
    ]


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
    """v3 style: 10 sec exact, anni product pictures, effects/transitions,
    blurred background, fast zoom, last lo red bio CTA."""
    os.makedirs(workdir, exist_ok=True)
    font = find_font()
    images = collect_product_images(deal, workdir, limit=6)
    n = max(3, min(6, len(images)))  # unna pictures anni display avuthayi
    scene_imgs = scene_images(images, n)
    voice = make_voice(deal, os.path.join(workdir, "voice.mp3"))  # voice ON, mandatory
    music = (make_background_music(os.path.join(workdir, "music.wav"))
             if MUSIC_ENABLED else None)
    vdur = duration(voice)
    tempo = max(1.0, min(1.4, vdur / 9.7)) if vdur > 9.7 else 1.0
    dur = VIDEO_SECONDS
    d = discount(deal)
    fps, xfade_d = 30, 0.35
    seg = (dur + xfade_d * (n - 1)) / n
    frames = int(seg * fps)
    price_scene = (f"MRP Rs.{money(deal['mrp'])}  |  {d}% OFF"
                   if deal.get("mrp") and d else "Ivvala price")
    all_scenes = [
        ("Ee deal chudandi!", 64),
        (deal["title"] + (f"\n{seller(deal)}" if seller(deal) else ""), 52),
        (price_scene, 58),
        ("Price/stock change avuthayi\nBuy mundu check cheyandi", 50),
        (deal["title"], 52),
        ("Telegram link BIO lo undi!", 62),
    ]
    scenes = all_scenes[:n - 1] + [all_scenes[-1]]  # last scene eppudu bio CTA
    filters = []
    for i, (text, size) in enumerate(scenes):
        tf = _textfile(workdir, f"scene{i}.txt", text, 24)
        last = i == n - 1
        chain = (
            f"[{i}:v]split=2[fg{i}][bg{i}];"
            f"[bg{i}]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,boxblur=28:2,eq=brightness=-0.08[blur{i}];"
            f"[fg{i}]scale=1000:1120:force_original_aspect_ratio=decrease[fgc{i}];"
            f"[blur{i}][fgc{i}]overlay=(W-w)/2:430,"
            f"zoompan=z='min(1+0.0012*on,1.18)':x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps={fps},"
            f"drawbox=x=0:y=0:w=iw:h=110:color=0x131921:t=fill,"
            f"drawtext=expansion=none:fontfile={font}:"
            f"text='JK Deals Telugu':fontsize=44:fontcolor=white:"
            f"x=(w-text_w)/2:y=32")
        if last:
            chain += (f",drawbox=x=40:y=150:y2=0:w=1000:h=170:color=0xC00000:t=fill"
                      .replace(":y2=0", ""))
            chain += (f",drawtext=expansion=none:fontfile={font}:textfile={tf}:"
                      f"fontsize={size}:fontcolor=white:line_spacing=10:"
                      f"text_align=center:x=(w-text_w)/2:y=195")
        else:
            chain += (f",drawtext=expansion=none:fontfile={font}:textfile={tf}:"
                      f"fontsize={size}:fontcolor=white:borderw=3:"
                      f"bordercolor=black:line_spacing=12:text_align=center:"
                      f"x=(w-text_w)/2:y=150")
        price_txt = f"Rs.{money(deal['price'])}" + (f"   {d}% OFF" if d else "")
        chain += (f",drawtext=expansion=none:fontfile={font}:"
                  f"text='{price_txt}':fontsize=84:fontcolor=0xFFE600:"
                  f"borderw=4:bordercolor=black:x=(w-text_w)/2:y=1620")
        chain += (f",trim=duration={seg:.3f},setpts=PTS-STARTPTS,"
                  f"fps={fps},format=yuv420p[s{i}]")
        filters.append(chain)
    cur = "s0"
    for i in range(1, n):
        offset = i * seg - xfade_d * i
        filters.append(
            f"[{cur}][s{i}]xfade=transition={TRANSITIONS[(i-1) % len(TRANSITIONS)]}:"
            f"duration={xfade_d}:offset={offset:.3f}[x{i}]")
        cur = f"x{i}"
    bar = _textfile(workdir, "bar.txt", f"Telegram: {TELEGRAM}   |   #ad", 40)
    filters.append(
        f"[{cur}]drawbox=x=0:y=ih-150:w=iw:h=150:color=0x131921:t=fill,"
        f"drawtext=expansion=none:fontfile={font}:textfile={bar}:fontsize=46:"
        f"fontcolor=white:x=(w-text_w)/2:y=h-100[vout]")
    filters += audio_filters(n, n + 1 if music else None, tempo, dur)
    cmd = ["ffmpeg", "-y"]
    for img in scene_imgs:
        cmd += ["-loop", "1", "-t", f"{seg:.3f}", "-i", img]
    cmd += ["-i", voice]
    if music:
        cmd += ["-i", music]
    cmd += ["-filter_complex", ";".join(filters),
            "-map", "[vout]", "-map", "[aout]", "-t", f"{dur:.2f}",
            "-r", str(fps), "-c:v", "libx264", "-preset", "medium",
            "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-b:a", "160k", out_mp4]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out_mp4
