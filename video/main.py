#!/usr/bin/env python3
"""Prathi posted product ki separate Reel + Short (same repo job).

Source: bot state.json lo posted_deals (Telegram lo post ayina exact deals).
Prathi deal ki thana own video; roju cap 5. Partial success record
state.json video.posted lo untundi, duplicate post avvadhu.
Placeholder/sample/no-image deals reject. Secrets env matrame.
Usage: python3 -m video.main [--dry-run] [--limit N]
       python3 bot.py video-deals [--dry-run] [--limit N]
"""
import argparse
import datetime
import json
import os
import sys
import time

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
    if mrp is not None and (not isinstance(mrp, (int, float)) or mrp <= price):
        problems.append("MRP price kante ekkuva kaadhu (fake discount vadhu)")
    url = str(deal.get("url") or deal.get("profit_link") or "")
    if not url.startswith("https://"):
        problems.append("buy/profit link https kaadhu")
    if not (str(deal.get("image_url") or "").strip()
            or str(deal.get("destination_url") or "").strip()):
        problems.append("product image ledhu (image_url/destination_url levu)")
    if deal.get("in_stock") is False:
        problems.append("out of stock")
    if real_mode:
        if any(m in url.lower() for m in PLACEHOLDER) or \
                str(deal.get("id", "")).lower().startswith("sample"):
            problems.append("sample/placeholder deal - real deal pettali")
    return problems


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
                 ig_fn=None, yt_fn=None):
    problems = validate_deal(deal, real_mode=not dry_run)
    if problems:
        return {"id": deal_key(deal), "status": "rejected", "problems": problems}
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
    if "instagram" not in record:
        try:
            record["instagram"] = ig_fn(video, caption(deal))
        except Exception as e:  # noqa: BLE001
            errors.append(f"Instagram: {e}")
        save_state(state_path, state)
    if "youtube" not in record:
        try:
            record["youtube"] = yt_fn(video, yt_title(deal), caption(deal))
        except Exception as e:  # noqa: BLE001
            errors.append(f"YouTube: {e}")
        save_state(state_path, state)
    if errors:
        return {"id": key, "status": "partial", "errors": errors,
                "posted": dict(record)}
    if key not in v["used"]:
        v["used"].append(key)
    v["daily"]["count"] += 1
    save_state(state_path, state)
    return {"id": key, "status": "posted", "posted": dict(record)}


def real_posters():
    missing = [k for k in ("IG_USER_ID", "IG_ACCESS_TOKEN", "YT_CLIENT_ID",
                           "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
               if not os.environ.get(k)]
    if missing:
        return None, None, missing
    try:
        from .post_instagram import post_reel
        from .post_youtube import post_short
    except ImportError:
        from post_instagram import post_reel
        from post_youtube import post_short
    return post_reel, post_short, []


def run(dry_run=False, limit=1, state_file=None, deals=None):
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
        ig_fn, yt_fn, missing = real_posters()
        if missing:
            print("ERROR: secrets levu:", ", ".join(missing),
                  "- emi post cheyyaledhu.", file=sys.stderr)
            return 2
        limit = min(limit, daily_remaining(v))
        if limit <= 0:
            print(f"Roju cap {MAX_PER_DAY} ayipoyindi.")
            return 0
    delay = int(os.environ.get("POST_DELAY_SECONDS", "120"))
    results = []
    for i, deal in enumerate(queue[:limit]):
        print(f"\n=== Product {i+1}: {deal.get('title')} Rs.{deal.get('price')} ===")
        r = process_deal(deal, state, state_path, dry_run=dry_run,
                         ig_fn=ig_fn, yt_fn=yt_fn)
        results.append(r)
        print(f"[{r['id']}] status: {r['status']}",
              "; ".join(r.get("problems", []) + r.get("errors", [])))
        if not dry_run and i + 1 < min(limit, len(queue)) and delay > 0:
            time.sleep(delay)
    bad = [r for r in results if r["status"] in ("rejected", "partial")]
    print(f"\nSummary: {len(results)} product(s), "
          f"{sum(r['status']=='posted' for r in results)} posted, "
          f"{sum(r['status']=='dry-run' for r in results)} dry-run, {len(bad)} problem.")
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=1)
    ap.add_argument("--state-file", default=None)
    a = ap.parse_args(argv)
    return run(dry_run=a.dry_run, limit=a.limit, state_file=a.state_file)


if __name__ == "__main__":
    sys.exit(main())
