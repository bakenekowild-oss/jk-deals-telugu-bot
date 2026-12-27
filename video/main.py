#!/usr/bin/env python3
"""Prathi posted product ki separate deals video (same repo job).

Default PLATFORM=youtube: deals Shorts matrame YouTube ki. Instagram
normal 3D Reels kosam separate, deals video ki IG secrets avasaram ledhu.
PLATFORM=instagram leda both kuda support undi.
Source: bot state.json lo posted_deals (Telegram lo post ayina exact deals).
Prathi deal ki thana own video; roju cap 5. Partial success record
state.json video.posted lo untundi, duplicate post avvadhu.
Placeholder/sample/no-image deals reject. Secrets env matrame.
Real mode lo upload mundu fresh stock/price gate: destination_url page
JSON-LD Product offers lo InStock + price (deal price exact ga)
confirm avvakapothe post cheyyamu (check-before-action). Verify avvaleni
page (JSON-LD leni Amazon page laantidi) kuda skip avuthundi.
Usage: python3 -m video.main [--dry-run] [--limit N] [--platform youtube]
       python3 bot.py video-deals [--dry-run] [--limit N]  (PLATFORM env)
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.request

try:
    from .make_video import caption, make_video, seller, yt_title
except ImportError:  # direct script run
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from make_video import caption, make_video, seller, yt_title

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_PER_DAY = 5
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
PLACEHOLDER = ("example.com", "example.org", "placeholder", "replace-with",
               "your-link", "xxxx")
PLATFORM_SECRETS = {
    "instagram": ("IG_USER_ID", "IG_ACCESS_TOKEN"),
    "youtube": ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"),
}
PRICE_TOLERANCE = 0.0  # exact price only; no tolerance
FETCH_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def parse_platform(value=None):
    """PLATFORM value -> ('youtube',) / ('instagram',) / rendu.

    None/empty ante default youtube (deals Shorts matrame; IG normal
    3D Reels kosam). 'both' leda comma list kuda ok. Tappu value ante
    ValueError - tappu platform ki post cheyyamu.
    """
    if value is None:
        value = os.environ.get("PLATFORM", "")
    if isinstance(value, (list, tuple, set)):
        parts = [str(p).strip().lower() for p in value]
    else:
        parts = [p.strip().lower() for p in str(value).split(",")]
    parts = [p for p in parts if p]
    if not parts:
        return ("instagram", "youtube")  # Reel + Short rendu
    selected = []
    for part in parts:
        if part == "both":
            candidates = ("instagram", "youtube")
        elif part in PLATFORM_SECRETS:
            candidates = (part,)
        else:
            raise ValueError(
                f"PLATFORM tappu: {part!r} (youtube/instagram/both matrame)")
        for c in candidates:
            if c not in selected:
                selected.append(c)
    return tuple(selected)


def load_state(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def video_state(state):
    v = state.setdefault("video", {})
    v.setdefault("used", [])
    v.setdefault("posted", {})
    v.setdefault("daily", {"date": "", "count": 0})
    return v


def deal_key(deal):
    return str(deal.get("id") or deal.get("url") or deal.get("title"))


def validate_deal(deal, real_mode=True):
    problems = []
    if not str(deal.get("title") or "").strip():
        problems.append("title ledhu")
    if not seller(deal):
        problems.append("seller/merchant ledhu")
    price, mrp = deal.get("price"), deal.get("mrp")
    if not isinstance(price, (int, float)) or price <= 0:
        problems.append("exact price ledhu")
    if mrp is not None and isinstance(price,(int,float)) and (not isinstance(mrp, (int, float)) or mrp <= price):
        problems.append("MRP price kante ekkuva kaadhu (fake discount vadhu)")
    url = str(deal.get("url") or deal.get("profit_link") or "")
    if not url.startswith("https://"):
        problems.append("buy/profit link https kaadhu")
    if not (str(deal.get("image_url") or "").strip()
            or str(deal.get("destination_url") or "").strip()):
        problems.append("product image ledhu (image_url/destination_url levu)")
    if deal.get("offer_only"):
        problems.append("offer-only deal (exact price ledhu)")
    if deal.get("in_stock") is not True:
        problems.append("stock verify avvaledu / in-stock kaadhu")
    if real_mode:
        if any(m in url.lower() for m in PLACEHOLDER) or \
                str(deal.get("id", "")).lower().startswith("sample"):
            problems.append("sample/placeholder deal - real deal pettali")
    return problems


def _fetch_page(url, timeout=15):
    req = urllib.request.Request(url, headers={
        "User-Agent": FETCH_UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-IN,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(2_000_000).decode("utf-8", "ignore")



def _price_value(value):
    if isinstance(value,bool) or value is None: return None
    if isinstance(value,(int,float)): amount=float(value)
    else:
        text=str(value).strip().replace(',','')
        if not re.fullmatch(r'\d+(?:\.\d{1,2})?',text): return None
        amount=float(text)
    return amount if amount>0 and amount==amount and abs(amount)!=float('inf') else None


def _product_offers(node, offers):
    if isinstance(node, list):
        for item in node:
            _product_offers(item, offers)
    elif isinstance(node, dict):
        types = node.get("@type")
        types = types if isinstance(types, list) else [types]
        if "Product" in types and node.get("offers") is not None:
            raw = node["offers"]
            offers.extend(raw if isinstance(raw, list) else [raw])
        for value in node.values():
            if isinstance(value, (dict, list)):
                _product_offers(value, offers)


def parse_jsonld_offers(html):
    """Page HTML nunchi JSON-LD Product offers list. Parse fail = []."""
    offers = []
    for block in re.findall(
            r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", html or "", re.S | re.I):
        try:
            _product_offers(json.loads(block.strip()), offers)
        except (ValueError, TypeError):
            continue
    return [o for o in offers if isinstance(o, dict)]


def verify_fresh_stock(deal, fetch_fn=None, timeout=15):
    """Upload mundu fresh stock/price gate. Problems list return chestundi;
    empty list ante matrame pass. Verify avvakapothe reject (never upload):
    destination_url ledhu, fetch/parse fail, JSON-LD Product offers levu
    (JSON-LD leni Amazon page laantivi skip avuthayi), availability
    InStock kaadhu, leda page price deal price kante 10% ekkuva teda.
    """
    url = str(deal.get("destination_url") or "").strip()
    if not url.startswith("https://"):
        return ["fresh stock verify avvaledu: destination_url ledhu/https kaadhu"]
    try:
        html = (fetch_fn or _fetch_page)(url, timeout)
    except Exception as e:  # noqa: BLE001 - fetch fail ante verify avvaledu
        return [f"fresh stock verify avvaledu: page fetch fail ({e})"]
    offers = parse_jsonld_offers(html)
    if not offers:
        return ["fresh stock verify avvaledu: page lo JSON-LD Product "
                "offers levu"]
    deal_price = deal.get("price")
    in_stock_prices = []
    saw_availability = False
    for offer in offers:
        availability = str(offer.get("availability") or "").strip()
        if availability:
            saw_availability = True
        if availability.rstrip("/").rsplit("/", 1)[-1].lower() != "instock":
            continue
        if offer.get("lowPrice") is not None or offer.get("highPrice") is not None:
            continue
        if str(offer.get("priceCurrency") or "").strip().upper() != "INR":
            continue
        price = _price_value(offer.get("price"))
        if price is None and isinstance(offer.get("priceSpecification"), dict):
            price = _price_value(offer["priceSpecification"].get("price"))
        in_stock_prices.append(price)
    if not in_stock_prices:
        if saw_availability:
            return ["out of stock: page availability InStock kaadhu"]
        return ["fresh stock verify avvaledu: offers lo availability ledhu"]
    priced = [p for p in in_stock_prices if p is not None and p > 0]
    if not priced:
        return ["fresh stock verify avvaledu: InStock offer lo price ledhu"]
    if (not isinstance(deal_price,bool) and isinstance(deal_price,(int,float))
            and deal_price>0 and len({round(p,2) for p in priced})==1
            and round(priced[0],2)==round(float(deal_price),2)):
        return []
    return [f"price teda ekkuva: page Rs.{priced[0]:g}, deal Rs.{deal_price} "
            f"(exact price kaadhu)"]


def eligible(state):
    v = video_state(state)
    deals = state.get("posted_deals", [])
    pending = [d for d in deals if deal_key(d) in v["posted"]
               and deal_key(d) not in v["used"]]
    fresh = [d for d in deals if deal_key(d) not in v["used"]
             and deal_key(d) not in v["posted"]]
    return pending + fresh


def daily_remaining(v):
    today = datetime.datetime.now(IST).date().isoformat()
    if v["daily"].get("date") != today:
        v["daily"] = {"date": today, "count": 0}
    return max(0, MAX_PER_DAY - v["daily"]["count"])


def process_deal(deal, state, state_path, dry_run=False, video_fn=make_video,
                 ig_fn=None, yt_fn=None, verify_fn=None, platforms=()):
    """ig_fn/yt_fn None ante aa platform select cheyyaledhu, skip chestamu;
    select ayina platform(s) post ayithe deal done ga count avuthundi.
    verify_fn(deal) -> problems list (empty = pass); None ante real fresh
    stock/price gate. Dry-run lo gate ledhu, post ledhu."""
    problems = validate_deal(deal, real_mode=not dry_run)
    if problems:
        return {"id": deal_key(deal), "status": "rejected", "problems": problems}
    if not dry_run:
        if ig_fn is None and yt_fn is None:
            return {"id": deal_key(deal), "status": "rejected",
                    "problems": ["post cheyyadaniki platform ledhu "
                                 "(ig_fn/yt_fn rendu None)"]}
        try:
            gate = (verify_fn or verify_fresh_stock)(deal)
        except Exception as e:  # noqa: BLE001 - gate fail ante post vadhu
            gate = [f"fresh stock verify avvaledu: gate error ({e})"]
        if gate:
            # fresh verify fail = permanent: used ga mark cheyyali, lekapothe
            # next run malli ade deal pick chesi limit slot waste chestundi
            v = video_state(state)
            if deal_key(deal) not in v["used"]:
                v["used"].append(deal_key(deal))
            save_state(state_path, state)
            return {"id": deal_key(deal), "status": "rejected",
                    "problems": [gate] if isinstance(gate, str) else list(gate)}
    key = deal_key(deal)
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in key)
    build = os.path.join(ROOT, "build", "video")
    os.makedirs(build, exist_ok=True)
    try:
        video = video_fn(deal, os.path.join(build, f"{safe}.mp4"),
                         workdir=os.path.join(build, safe))
    except Exception as e:  # noqa: BLE001 - image/ffmpeg fail: post cheyyamu
        return {"id": key, "status": "rejected",
                "problems": [f"video avvaledu: {e}"]}
    print(f"[{key}] {deal['title']} video ready: {video}")
    print(caption(deal))
    if dry_run:
        return {"id": key, "status": "dry-run", "video": video}
    v = video_state(state)
    record = v["posted"].setdefault(key, {})
    errors = []
    posted_now = False
    if ig_fn is not None and "instagram" not in record:
        try:
            record["instagram"] = ig_fn(video, caption(deal))
            posted_now = True
        except Exception as e:  # noqa: BLE001
            errors.append(f"Instagram: {e}")
        save_state(state_path, state)
    if yt_fn is not None and "youtube" not in record:
        try:
            record["youtube"] = yt_fn(video, yt_title(deal), caption(deal))
            posted_now = True
        except Exception as e:  # noqa: BLE001
            errors.append(f"YouTube: {e}")
        save_state(state_path, state)
    missing_platforms = [p for p in platforms if p not in record]
    if errors or missing_platforms:
        # Token/upload error leda oka platform secrets levu: deal used ga
        # mark cheyyamu, next run retry avuthundi; error paina surface
        # avuthundi (silent green vaddu).
        return {"id": key, "status": "partial",
                "errors": errors + [f"{p}: secrets levu, post avvaledu"
                                       for p in missing_platforms],
                "posted": dict(record)}
    if key not in v["used"]:
        v["used"].append(key)
    if posted_now:  # paatha record complete ayithe roju cap malli tinadhu
        v["daily"]["count"] += 1
    save_state(state_path, state)
    return {"id": key, "status": "posted", "posted": dict(record)}


def real_posters(platform=None):
    """Select ayina platform secrets matrame kavali. Default youtube:
    IG secrets lekunda ne deals Short post avuthundi (ig_fn None).
    Return: (ig_fn|None, yt_fn|None, missing_secrets)."""
    selected = parse_platform(platform)
    # Oka platform secrets lekapothe inkoti aagakudadhu: unna dhaniki post,
    # leni dhi partial ga record ayyi tarvatha retry avuthundi.
    available = tuple(name for name in selected
                      if all(os.environ.get(k) for k in PLATFORM_SECRETS[name]))
    missing = [k for name in selected if name not in available
               for k in PLATFORM_SECRETS[name] if not os.environ.get(k)]
    if not available:
        return None, None, missing
    if missing:
        print("WARNING: secrets levu, ee platform skip:", ", ".join(missing))
    selected = available
    ig_fn = yt_fn = None
    if "instagram" in selected:
        try:
            from .post_instagram import post_reel
        except ImportError:
            from post_instagram import post_reel
        ig_fn = post_reel
    if "youtube" in selected:
        try:
            from .post_youtube import post_short
        except ImportError:
            from post_youtube import post_short
        yt_fn = post_short
    return ig_fn, yt_fn, missing


def run(dry_run=False, limit=1, state_file=None, deals=None, platform=None,
        verify_fn=None):
    try:
        selected = parse_platform(platform)  # None ante PLATFORM env/default
    except ValueError as e:
        print(f"ERROR: {e} - emi post cheyyaledhu.", file=sys.stderr)
        return 2
    print("Deals video platform:", ", ".join(selected))
    state_path = state_file or os.path.join(ROOT, "state.json")
    if not os.path.isabs(state_path):
        state_path = os.path.join(ROOT, state_path)
    state = load_state(state_path)
    if deals is not None:  # tests / manual dry sample
        state["posted_deals"] = deals
    v = video_state(state)
    queue = eligible(state)
    if not queue:
        print("Video queue empty - Telegram posted deals levu / anni ayipoyayi.")
        return 0
    limit = max(1, min(int(limit), MAX_PER_DAY))
    ig_fn = yt_fn = None
    if not dry_run:
        ig_fn, yt_fn, missing = real_posters(selected)
        if ig_fn is None and yt_fn is None:
            print("ERROR: secrets levu:", ", ".join(missing),
                  "- emi post cheyyaledhu.", file=sys.stderr)
            return 2
        limit = min(limit, daily_remaining(v))
        if limit <= 0:
            print(f"Roju cap {MAX_PER_DAY} ayipoyindi.")
            return 0
    delay = int(os.environ.get("POST_DELAY_SECONDS", "120"))
    results = []
    posted_count = 0
    for deal in queue:
        if posted_count >= limit:
            break
        # Permanent ga video-eligible kaani deals (offer-only / exact
        # price ledu) head lo block cheyyakudadhu: skipped ga mark chesi
        # next deal ki vellali. Gate/token errors matram surface avvali.
        permanent = validate_deal(deal, real_mode=not dry_run)
        if permanent and not dry_run:
            key = deal_key(deal)
            v.setdefault("skipped", {})[key] = permanent
            if key not in v["used"]:
                v["used"].append(key)
            save_state(state_path, state)
            print(f"[{key}] video skip (permanent): {'; '.join(permanent)}")
            continue
        print(f"\n=== Product: {deal.get('title')} Rs.{deal.get('price')} ===")
        r = process_deal(deal, state, state_path, dry_run=dry_run,
                         ig_fn=ig_fn, yt_fn=yt_fn, verify_fn=verify_fn,
                         platforms=selected if not dry_run else ())
        results.append(r)
        print(f"[{r['id']}] status: {r['status']}",
              "; ".join(r.get("problems", []) + r.get("errors", [])))
        if r["status"] in ("posted", "dry-run"):
            posted_count += 1
        if not dry_run and posted_count < limit and delay > 0:
            time.sleep(delay)
    bad = [r for r in results if r["status"] == "partial"]
    print(f"\nSummary: {len(results)} product(s) tried, "
          f"{posted_count} posted, {len(bad)} upload/token problem.")
    if posted_count == 0 and not bad:
        print("Video-eligible exact-price deal ledu ee run lo - "
              "offer-only deals ki video cheyyamu (false price vadhu).")
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=1)
    ap.add_argument("--state-file", default=None)
    ap.add_argument("--platform", default=None,
                    choices=("youtube", "instagram", "both"),
                    help="default: PLATFORM env, lekapothe youtube")
    a = ap.parse_args(argv)
    return run(dry_run=a.dry_run, limit=a.limit, state_file=a.state_file,
               platform=a.platform)


if __name__ == "__main__":
    sys.exit(main())
