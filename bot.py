#!/usr/bin/env python3
"""
Telegram shopping-deals channel automation.

Standard library only. Two honest run modes:
  poll      24/7 long polling: owner commands, instant join-request
            auto-approve, and scheduled queue posting.
  post-due  One-shot: post every queued deal whose time has come, then exit.
            This is the mode GitHub Actions / cron can run. It cannot
            auto-approve join requests (nothing is listening between runs).

Secrets come from environment variables only. The bot token is never logged.

Automatic deal search (fetch-deals) uses only legitimate, free affiliate
sources: the Flipkart Affiliate API (registered affiliates) and/or free
affiliate-network feeds the owner joins (EarnKaro/Cuelinks/Admitad style
JSON/RSS). It never scrapes Flipkart/Amazon and never copies other channels.
Cuelinks V3 API (free publisher account) discovers live offers and converts
product URLs to tracked affiliate links; only affiliated=true links queue.
Groq AI (free tier, optional) rewrites the Telegram message in trendy Telugu
Roman; without it a built-in template is used. Both run on GitHub Actions,
so no Muse quota is used. Amazon automatic search is NOT promised: the Amazon Creators API
(replacing PA-API 5) needs Associates enrollment plus qualifying-sales gates.
Until then Amazon deals come from owner-sent links via /add, with the owner's
Associate tag appended when configured and a price-as-of disclosure.
"""
from __future__ import annotations

import argparse
import html
import json
import logging
import os
import re
import sys
import time
import urllib.error
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import deal_verify

IST = ZoneInfo("Asia/Kolkata")
log = logging.getLogger("telegram-shopping-bot")

DEFAULT_POST_TIMES = "09:00,12:00,15:00,18:00,21:00"
DEFAULT_DISCLOSURE = (
    "Note: Ee link affiliate link undochu. Meeru konnapudu naaku chinna "
    "commission ravochu, meeku extra cost undadu."
)
DEFAULT_FLIPKART_KEYWORDS = (
    "washing machine,refrigerator,television,air conditioner,mobile phone,"
    "laptop,headphones,kitchen appliance,home appliance,fashion shoes"
)
FLIPKART_SEARCH_URL = "https://affiliate-api.flipkart.net/affiliate/1.0/search.json"
CUELINKS_BASE_URL = "https://developers.cuelinks.com/pub_api/v3"
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
BUY_LINK_PLACEHOLDER = "{BUY_LINK}"
# All deal categories the channel covers (instruments, gadgets, tools,
# music, home, fashion, mobile accessories, everything genuine).
DEAL_CATEGORIES = (
    "instruments", "gadgets", "tools", "music", "home", "fashion",
    "mobile accessories", "electronics", "appliances", "washing machine",
    "refrigerator", "television", "air conditioner", "kitchen", "beauty",
    "furniture", "sports", "baby", "grocery", "automotive",
)


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------
def _clean_api_key(raw):
    """Secret paste mistakes clean: quotes/space/'Token ' prefix teeseyandi.

    GitHub Secret lo key ni "Token xxx" leda quotes tho paste chesthe
    Cuelinks 401/403 istundi; ikkada normalise chestham. Value log avvadu.
    """
    key = str(raw or "").strip().strip('"').strip("'").strip()
    if key.lower().startswith("token "):
        key = key[6:].strip()
    return key

@dataclass
class Config:
    bot_token: str = ""
    owner_id: int = 0
    channel_id: str = ""          # numeric -100... id or @username
    post_times: list = field(default_factory=list)  # list[(hour, minute)]
    state_file: Path = Path("state.json")
    disclosure: str = DEFAULT_DISCLOSURE
    welcome_text: str = ""
    auto_approve: bool = True
    poll_timeout: int = 10
    # Automatic deal search (affiliate sources only; secrets via env)
    flipkart_affiliate_id: str = ""
    flipkart_affiliate_token: str = ""
    flipkart_keywords: list = field(default_factory=list)
    deal_feed_urls: list = field(default_factory=list)
    deal_feed_auth_header: str = ""
    max_price_inr: float = 0.0  # 0 = no price cap; best deals at any price
    fetch_max_queue: int = 5
    fetch_interval_hours: float = 6.0
    telegram_channel_link: str = ""
    amazon_associate_tag: str = ""
    # Cuelinks + Groq free external automation (secrets via env only)
    cuelinks_api_key: str = ""
    cuelinks_channel_id: str = ""
    cuelinks_keywords: list = field(default_factory=list)
    groq_api_key: str = ""
    groq_model: str = DEFAULT_GROQ_MODEL

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        owner_raw = (env.get("OWNER_ID") or "").strip()
        try:
            owner_id = int(owner_raw) if owner_raw else 0
        except ValueError:
            raise ValueError("OWNER_ID must be a number (your Telegram user id).")
        try:
            max_price = float(env.get("MAX_PRICE_INR") or 0)
        except ValueError:
            raise ValueError("MAX_PRICE_INR must be a number; 0 means no cap")
        if max_price < 0:
            raise ValueError("MAX_PRICE_INR cannot be negative; 0 means no cap.")
        try:
            fetch_max_queue = int(env.get("FETCH_MAX_QUEUE") or 5)
            fetch_interval = float(env.get("FETCH_INTERVAL_HOURS") or 6)
        except ValueError:
            raise ValueError("FETCH_MAX_QUEUE / FETCH_INTERVAL_HOURS must be numbers.")
        keywords_raw = (env.get("FLIPKART_KEYWORDS") or "").strip() or DEFAULT_FLIPKART_KEYWORDS
        return cls(
            bot_token=(env.get("BOT_TOKEN") or "").strip(),
            owner_id=owner_id,
            channel_id=(env.get("CHANNEL_ID") or "").strip(),
            post_times=parse_post_times(env.get("POST_TIMES_IST") or DEFAULT_POST_TIMES),
            state_file=Path(env.get("STATE_FILE") or "state.json"),
            disclosure=(env.get("AFFILIATE_DISCLOSURE", DEFAULT_DISCLOSURE) or "").strip(),
            welcome_text=(env.get("WELCOME_TEXT") or "").strip(),
            auto_approve=(env.get("AUTO_APPROVE") or "true").strip().lower()
            in ("1", "true", "yes", "on"),
            poll_timeout=max(1, min(50, int(env.get("POLL_TIMEOUT") or "10"))),
            flipkart_affiliate_id=(env.get("FLIPKART_AFFILIATE_ID") or "").strip(),
            flipkart_affiliate_token=(env.get("FLIPKART_AFFILIATE_TOKEN") or "").strip(),
            flipkart_keywords=[k.strip() for k in keywords_raw.split(",") if k.strip()],
            deal_feed_urls=[
                u.strip()
                for u in (env.get("DEAL_FEED_URLS") or "").split(",")
                if u.strip()
            ],
            deal_feed_auth_header=(env.get("DEAL_FEED_AUTH_HEADER") or "").strip(),
            max_price_inr=max_price,
            fetch_max_queue=max(1, fetch_max_queue),
            fetch_interval_hours=max(0.0, fetch_interval),
            telegram_channel_link=(env.get("TELEGRAM_CHANNEL_LINK") or "").strip(),
            amazon_associate_tag=(env.get("AMAZON_ASSOCIATE_TAG") or "").strip(),
            cuelinks_api_key=_clean_api_key(env.get("CUELINKS_API_KEY")),
            cuelinks_channel_id=(env.get("CUELINKS_CHANNEL_ID") or "").strip(),
            cuelinks_keywords=[
                k.strip()
                for k in (env.get("CUELINKS_KEYWORDS") or "").split(",")
                if k.strip()
            ],
            groq_api_key=(env.get("GROQ_API_KEY") or "").strip(),
            groq_model=(env.get("GROQ_MODEL") or "").strip() or DEFAULT_GROQ_MODEL,
        )

    @property
    def flipkart_configured(self):
        return bool(self.flipkart_affiliate_id and self.flipkart_affiliate_token)

    @property
    def cuelinks_configured(self):
        return bool(self.cuelinks_api_key)

    @property
    def groq_configured(self):
        return bool(self.groq_api_key)

    @property
    def fetch_configured(self):
        return (self.cuelinks_configured or self.flipkart_configured
                or bool(self.deal_feed_urls))

    def require(self, *names):
        missing = [n for n in names if not getattr(self, n)]
        if missing:
            env_names = {
                "bot_token": "BOT_TOKEN",
                "owner_id": "OWNER_ID",
                "channel_id": "CHANNEL_ID",
            }
            raise ValueError(
                "Missing environment variable(s): "
                + ", ".join(env_names[m] for m in missing)
                + ". See .env.example / README."
            )


def parse_post_times(raw):
    times = []
    for part in str(raw).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            hh, mm = part.split(":")
            hour, minute = int(hh), int(mm)
        except ValueError:
            raise ValueError(f"POST_TIMES_IST entry {part!r} is not HH:MM.")
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError(f"POST_TIMES_IST entry {part!r} is out of range.")
        times.append((hour, minute))
    if not times:
        raise ValueError("POST_TIMES_IST must contain at least one HH:MM time.")
    return sorted(set(times))


# --------------------------------------------------------------------------
# Deal validation / formatting (pure functions, unit-tested)
# --------------------------------------------------------------------------
def _is_http_url(url):
    try:
        p = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return p.scheme in ("http", "https") and bool(p.netloc)


def normalize_url(url):
    p = urllib.parse.urlparse(str(url).strip())
    path = p.path.rstrip("/") or "/"
    return urllib.parse.urlunparse(
        (p.scheme.lower(), p.netloc.lower(), path, "", p.query, "")
    )


def validate_deal(title, price, mrp, url, image_url="", allow_no_price=False):
    """Return a clean deal dict or raise ValueError with a user-facing reason.

    allow_no_price: Cuelinks coupon/offer deals ki exact product price
    undadu. Appudu price=None ga unchutham, fake price eppudu invent
    cheyyamu; post lo discount text matrame chupistham.
    """
    title = " ".join(str(title or "").split())
    if not title:
        raise ValueError("Title empty undakudadu.")
    if len(title) > 200:
        raise ValueError("Title 200 characters lopu undali.")
    if price in (None, "", "-") and allow_no_price:
        price = None
        mrp = None  # price lekunda MRP chupinchamu (fake discount vadhu)
    else:
        try:
            price = float(price)
        except (TypeError, ValueError):
            raise ValueError("Price number ga ivvandi, example: 299")
        if price <= 0:
            raise ValueError("Price 0 kanna ekkuva undali.")
    if mrp in (None, "", "-"):
        mrp_val = None
    else:
        try:
            mrp_val = float(mrp)
        except (TypeError, ValueError):
            raise ValueError("MRP number ga ivvandi, leda '-' pettandi.")
        if mrp_val < price:
            raise ValueError(
                "MRP price kanna takkuva undakudadu. Fake discount pettakandi."
            )
        if mrp_val == price:
            mrp_val = None  # no real discount; do not show one
    url = str(url or "").strip()
    if not _is_http_url(url):
        raise ValueError("Buy URL http:// leda https:// tho start avvali.")
    image_url = str(image_url or "").strip()
    if image_url == "-":
        image_url = ""
    if image_url and not _is_http_url(image_url):
        raise ValueError("Image URL http:// leda https:// tho start avvali, leda '-' pettandi.")
    return {
        "title": title,
        "price": price,
        "mrp": mrp_val,
        "url": url,
        "image_url": image_url,
        # Owner add chesina exact deal = owner verify chesadu.
        "in_stock": price is not None,
        "offer_only": price is None,
    }


def discount_percent(price, mrp):
    if not price or not mrp or mrp <= price:
        return 0
    return round((mrp - price) * 100 / mrp)


def _money(value):
    value = float(value)
    if value == int(value):
        return f"₹{int(value):,}"
    return f"₹{value:,.2f}"



_CURRENCY_AMOUNT_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]*(?:\.[0-9]+)?)", re.IGNORECASE)


def _strip_conflicting_amounts(text, deal):
    """Drop sentences carrying a price that is not the verified price/MRP.

    Cuelinks notes embed stale prices ("Only Rs. 2799") while the verified
    destination price is different (₹2,699 on 26 Dec). Exact-price rule:
    a conflicting amount must never reach the post.
    """
    allowed = set()
    for key in ("price", "mrp"):
        if deal.get(key):
            allowed.add(int(float(deal[key])))
    if not allowed:
        # No proven price (offer deal): any amount in the note is an
        # unproven/false price claim, so drop those sentences.
        text = re.sub(r"\bRs\.\s*(?=[0-9])", "Rs ", text, flags=re.IGNORECASE)
        kept = [sent for sent in re.split(r"(?<=[.!])\s+", text)
                if not _CURRENCY_AMOUNT_RE.search(sent)]
        return " ".join(kept).strip()
    # "Rs. 2799" must stay one sentence, or the amount loses its marker.
    text = re.sub(r"\bRs\.\s*(?=[0-9])", "Rs ", text, flags=re.IGNORECASE)
    kept = []
    for sentence in re.split(r"(?<=[.!])\s+", text):
        amounts = [int(float(a.replace(",", "")))
                   for a in _CURRENCY_AMOUNT_RE.findall(sentence)]
        if amounts and any(a not in allowed for a in amounts):
            continue
        kept.append(sentence)
    return " ".join(kept).strip()


def format_deal(deal, disclosure=DEFAULT_DISCLOSURE):
    """Trendy LOOT DEAL ALERT post, Telegram HTML. Title/note escaped.

    This is also the fallback when Groq AI is absent or fails — the post
    never depends on an AI call succeeding.
    """
    # message_text raw ga eppudu post cheyyamu: plain-link post bug
    # (22 Dec) malli rakudadhu. Prathi sari full template format.
    pct = discount_percent(deal.get("price"), deal.get("mrp")) \
        or int(deal.get("percent_off") or 0)
    lines = [
        "🚨 <b>LOOT DEAL ALERT</b> 🚨",
        "",
        f"🔥 <b>{html.escape(deal['title'])}</b> 🔥",
    ]
    note = " ".join(str(deal.get("note") or "").split())
    note = _strip_conflicting_amounts(note, deal)
    lines.append(f"✨ {html.escape(note[:300])}" if note
                 else "✨ Daily use ki super useful deal!")
    lines.append("")
    if deal.get("price"):
        if deal.get("mrp") and pct:
            lines.append(f"💸 MRP: <s>{_money(deal['mrp'])}</s>")
            lines.append(
                f"✅ <b>Ivvala Price: {_money(deal['price'])} matrame!</b> ({pct}% OFF)"
            )
        elif pct:
            lines.append(
                f"✅ <b>Ivvala Price: {_money(deal['price'])} matrame!</b> ({pct}% OFF)"
            )
        else:
            lines.append(f"✅ <b>Ivvala Price: {_money(deal['price'])} matrame!</b>")
    else:
        # Offer/coupon deal: exact price teliyadu, invent cheyyamu.
        offer_text = " ".join(str(deal.get("discount_text") or "").split())
        if not offer_text and pct:
            offer_text = f"{pct}% OFF"
        if offer_text:
            lines.append(f"🎁 <b>Offer: {html.escape(offer_text)}</b>")
        lines.append("✅ <b>Exact price link lo chudandi — offer chudandi!</b>")
    if deal.get("stock_unknown") or deal.get("in_stock") is not True:
        lines.append("⚠️ <b>Stock/price link lo check cheyandi</b>")
    merchant = " ".join(str(deal.get("merchant") or "").split())
    if merchant:
        lines.append(f"🛒 {html.escape(merchant)} lo available")
    as_of_raw = (deal.get("price_as_of") or deal.get("fetched_at")) \
        if deal.get("price") else None
    if as_of_raw:
        try:
            as_of = datetime.fromisoformat(str(as_of_raw))
            if as_of.tzinfo is None:
                as_of = as_of.replace(tzinfo=IST)
            lines.append(
                f"🕐 Price at this time ({as_of.astimezone(IST):%d %b %Y, %I:%M %p} IST) — tarvatha price maarochu, maa responsibility kaadhu"
            )
        except ValueError:
            pass
    lines += [
        "",
        f"👉 <b>{'BUY NOW' if deal.get('price') else 'OFFER CHUDANDI'}:</b> "
        f"{html.escape(deal['url'])}",
        "",
        "⏰ Price/stock change avuthayi — buy chese mundu check cheyandi!",
        "👥 Friends ki share cheyandi, vallu kuda save chestharu!",
        "#JKDealsTelugu #LootDeal #ad",
    ]
    if disclosure:
        lines += ["", f"<i>{html.escape(disclosure)}</i>"]
    return "\n".join(lines)


def buy_keyboard(deal):
    label = "🛒 Buy Now" if deal.get("price") else "🎁 Offer Chudandi"
    return {"inline_keyboard": [[{"text": label, "url": deal["url"]}]]}


def parse_add_command(text):
    """
    /add Title | price | mrp-or- | url | image-or- | note (optional)
    Returns (deal_dict, note). Raises ValueError with a user-facing reason.
    """
    body = text.split(None, 1)[1] if len(text.split(None, 1)) > 1 else ""
    parts = [p.strip() for p in body.split("|")]
    if len(parts) < 4:
        raise ValueError(
            "Format: /add Title | price | MRP leda - | buy URL | image URL leda - | note\n"
            "Example: /add Mini USB Fan | 299 | 599 | https://example.com/fan | - | Hostel ki useful"
        )
    allow_plain = bool(parts and parts[-1].strip().upper() == "PLAIN-OK")
    if allow_plain:
        parts = parts[:-1]
    if len(parts) < 4:
        raise ValueError(
            "Format: /add Title | price | MRP leda - | buy URL | image URL leda - | note"
        )
    title, price, mrp, url = parts[0], parts[1], parts[2], parts[3]
    image_url = parts[4] if len(parts) > 4 else ""
    note = " | ".join(parts[5:]) if len(parts) > 5 else ""
    deal = validate_deal(title, price, mrp, url, image_url)
    deal["note"] = note.strip()
    deal["allow_plain"] = allow_plain
    return deal


def is_amazon_url(url):
    host = (urllib.parse.urlparse(str(url or "")).hostname or "").lower()
    return host == "amzn.to" or "amazon." in host or host.startswith("amazon.")


def is_flipkart_url(url):
    host = (urllib.parse.urlparse(str(url or "")).hostname or "").lower()
    return host == "flipkart.com" or host.endswith(".flipkart.com") or host == "fkrt.it"


def get_query_param(url, key):
    query = dict(urllib.parse.parse_qsl(
        urllib.parse.urlparse(str(url or "")).query, keep_blank_values=True
    ))
    return query.get(key) or ""


def prepare_affiliate_deal(deal, amazon_tag="", flipkart_id="", now=None,
                           allow_plain=False):
    """Affiliate safeguard: every Amazon/Flipkart post must earn for the owner.

    - Plain product link + configured ID -> append the owner's tag/affid.
    - Plain product link + no ID -> refuse (plain links earn nothing),
      unless the owner explicitly overrides with PLAIN-OK / --allow-plain.
    - Link already carrying a DIFFERENT tag -> never overwrite it silently;
      refuse unless explicitly overridden (then it is kept, with a warning,
      because commission would go to that other tag's owner).
    - Link carrying a tag but no configured ID to compare -> allow with an
      unverified-tag warning.
    Network links (EarnKaro/Cuelinks/etc., non-Amazon/Flipkart hosts) pass.
    Returns (deal, warnings).
    """
    deal = dict(deal)
    allow_plain = allow_plain or bool(deal.pop("allow_plain", False))
    warnings = []
    if is_amazon_url(deal.get("url")):
        merchant, param, configured = "Amazon", "tag", (amazon_tag or "").strip()
        env_name = "AMAZON_ASSOCIATE_TAG"
    elif is_flipkart_url(deal.get("url")):
        merchant, param, configured = "Flipkart", "affid", (flipkart_id or "").strip()
        env_name = "FLIPKART_AFFILIATE_ID"
    else:
        return deal, warnings

    existing = get_query_param(deal["url"], param)
    if existing and configured and existing != configured:
        if not allow_plain:
            raise ValueError(
                f"⚠️ Ee {merchant} link lo vere affiliate tag undi. "
                "Nenu danni silent ga marchanu — aa link tho konnapudu "
                "commission aa tag owner ki velthundi, meeku kadu. "
                "Mee own affiliate link pampandi, leda telisi kuda post "
                "cheyyali ante chivarlo | PLAIN-OK add cheyandi."
            )
        warnings.append(
            f"{merchant} link lo vere affiliate tag undi, meeru PLAIN-OK "
            "icharu kabatti alane unchanu — commission meeku radu."
        )
    elif existing and not configured:
        warnings.append(
            f"{merchant} link lo affiliate tag undi kaani {env_name} set "
            "cheyyaledu, andhuke adhi mee tag ena nenu verify cheyyalenu. "
            f"{env_name} set chesthe prathi link check chesthanu."
        )
    elif not existing and configured:
        deal["url"] = append_query_param(deal["url"], param, configured)
    elif not existing and not configured:
        if not allow_plain:
            raise ValueError(
                f"⚠️ Idhi plain {merchant} product link — affiliate tag ledu, "
                "ee link tho evaru konna meeku commission radu. "
                f"{env_name} env/GitHub Secrets lo pettandi (bot automatic ga "
                "mee tag add chestundi), leda EarnKaro/Cuelinks lanti mediator "
                "nundi mee profit/affiliate link teesukuni adhi pampandi. "
                "Telisi kuda plain link post cheyyali ante chivarlo "
                "| PLAIN-OK add cheyandi."
            )
        warnings.append(
            f"Plain {merchant} link PLAIN-OK override tho queue chesanu — "
            "ee link tho konnapudu meeku commission radu."
        )

    deal["merchant"] = deal.get("merchant") or merchant
    deal["source"] = deal.get("source") or f"{merchant.lower()}-owner-link"
    if merchant == "Amazon":
        # Day-one Amazon deals are owner-verified links (Creators API has
        # qualifying-sales gates); stamp when the price was verified.
        deal["price_as_of"] = (now or datetime.now(IST)).isoformat()
    if not deal.get("note"):
        deal["note"] = f"{merchant} deal"
    return deal, warnings


def apply_amazon_tag(deal, associate_tag, now=None):
    """Backward-compatible wrapper: append tag only if absent, never overwrite."""
    prepared, _warnings = prepare_affiliate_deal(
        deal, amazon_tag=associate_tag, now=now, allow_plain=True
    )
    return prepared


# --------------------------------------------------------------------------
# State (persistent JSON)
# --------------------------------------------------------------------------
def empty_state():
    return {"paused": False, "queue": [], "posted_urls": [], "next_id": 1,
            "posted_deals": [], "last_support_promo_at": None, "video": {"used": [], "posted": {},
                                          "daily": {"date": "", "count": 0}}}


class StateStore:
    def __init__(self, path):
        self.path = Path(path)
        self.state = self._load()

    def _load(self):
        if not self.path.exists():
            return empty_state()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"State file {self.path} chadavalemu: {exc}")
        state = empty_state()
        state.update({k: data.get(k, state[k]) for k in state})
        return state

    def save(self):
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(self.state, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp.replace(self.path)  # atomic on the same filesystem


def is_duplicate(state, url):
    norm = normalize_url(url)
    if any(normalize_url(u) == norm for u in state.get("posted_urls", [])):
        return True
    return any(normalize_url(d["url"]) == norm for d in state.get("queue", []))


def next_slot(post_times, occupied_iso, now):
    """First configured IST slot after `now` that no queued deal occupies."""
    occupied = set(occupied_iso)
    for day_offset in range(0, 60):
        day = (now + timedelta(days=day_offset)).date()
        for hour, minute in post_times:
            slot = datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)
            if slot > now and slot.isoformat() not in occupied:
                return slot
    raise ValueError("Queue full: next 60 days slots anni nindipoyayi.")


def add_deal(state, deal, post_times, now):
    """Validate duplicate, assign id + schedule slot, append. Returns stored deal."""
    if is_duplicate(state, deal["url"]):
        raise ValueError("Ee URL already queue lo leda post ayyindi. Duplicate deal pettakandi.")
    occupied = [d["scheduled_for"] for d in state["queue"] if d.get("scheduled_for")]
    slot = next_slot(post_times, occupied, now)
    stored = dict(deal)
    stored.update(
        id=state["next_id"],
        created_at=now.isoformat(),
        scheduled_for=slot.isoformat(),
    )
    state["next_id"] += 1
    state["queue"].append(stored)
    state["queue"].sort(key=lambda d: d["scheduled_for"])
    return stored


def _future_slots(post_times, now, count):
    """Next `count` configured IST slots strictly after `now`."""
    slots = []
    day_offset = 0
    while len(slots) < count and day_offset < 60:
        day = (now + timedelta(days=day_offset)).date()
        for hour, minute in post_times:
            slot = datetime(day.year, day.month, day.day, hour, minute,
                            tzinfo=IST)
            if slot > now:
                slots.append(slot)
                if len(slots) >= count:
                    break
        day_offset += 1
    return slots


def reschedule_queue(state, post_times, now):
    """Compact queued deals into the earliest slots, preserving order.

    Bug fix (2026-12-19): purge 09:00/12:00 slot deals teesesthe migilina
    first deal 15:00 lone undipoyindi, manual run 0 post chesindi. Ippudu
    purge/fetch/post-due start lo queue compact avuthundi: gaps undavu.

    Missed-slot catch-up: ivvala oka slot gadichipoyi, aa slot ki post
    avvakapothe (posted_deals lo aa slot tarvatha post lekapothe) first
    deal ni immediate ga (now) schedule chestham — post-due ade run lo
    post chestundi. Max 1 catch-up matrame; migilinavi future slots ki
    velthayi, burst undadu. Aa slot ki already post ayithe catch-up
    ledu, next deal thana future slot lone untundi.
    Returns number of deals whose scheduled_for changed.
    """
    queue = sorted(
        state.get("queue", []),
        key=lambda d: (d.get("scheduled_for") or "9999", d.get("id") or 0),
    )
    if not queue:
        state["queue"] = queue
        return 0
    today = now.date()
    passed = [
        datetime(today.year, today.month, today.day, hour, minute, tzinfo=IST)
        for hour, minute in post_times
    ]
    passed = [slot for slot in passed if slot <= now]
    catch_up = False
    if passed:
        latest_passed = max(passed)
        posted_for_slot = False
        for record in state.get("posted_deals", []):
            posted_at = record.get("telegram_posted_at")
            if not posted_at:
                continue
            try:
                when = datetime.fromisoformat(posted_at)
            except ValueError:
                continue
            if when >= latest_passed:
                posted_for_slot = True
                break
        catch_up = not posted_for_slot
    targets = []
    if catch_up:
        targets.append(now)
    targets.extend(_future_slots(post_times, now, len(queue) - len(targets)))
    changed = 0
    for deal, slot in zip(queue, targets):
        iso = slot.isoformat()
        if deal.get("scheduled_for") != iso:
            deal["scheduled_for"] = iso
            changed += 1
    state["queue"] = queue
    if changed:
        log.info(
            "Queue reschedule: %d deal(s) earliest slots ki move ayyayi "
            "(catch-up=%s, first=%s).",
            changed, catch_up, queue[0].get("scheduled_for"),
        )
    return changed


def select_due(state, now):
    if state.get("paused"):
        return []
    due = []
    for deal in state.get("queue", []):
        when = deal.get("scheduled_for")
        if when and datetime.fromisoformat(when) <= now:
            due.append(deal)
    return sorted(due, key=lambda d: d["scheduled_for"])


def find_deal(state, deal_id):
    for deal in state.get("queue", []):
        if deal["id"] == deal_id:
            return deal
    return None


def remove_deal(state, deal_id):
    deal = find_deal(state, deal_id)
    if deal is None:
        return None
    state["queue"] = [d for d in state["queue"] if d["id"] != deal_id]
    return deal


# --------------------------------------------------------------------------
# Automatic deal search: Flipkart Affiliate API + affiliate-network feeds
# (legitimate affiliate sources only — no scraping, no copying channels)
# --------------------------------------------------------------------------
def parse_money_value(value):
    """Parse 299 / '₹1,299' / {'amount': 299} / {'value': '299'} -> float|None."""
    if value is None:
        return None
    if isinstance(value, dict):
        for key in ("amount", "value", "price", "sellingPrice"):
            if key in value:
                return parse_money_value(value[key])
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[^0-9.]", "", str(value).replace(",", ""))
    if not text or text == ".":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _first_present(mapping, keys):
    for key in keys:
        if isinstance(mapping, dict) and mapping.get(key) not in (None, ""):
            return mapping[key]
    return None



_TRUE_STOCK = (True, "true", "True", 1, "1", "yes", "in_stock", "available")
_FALSE_STOCK = (False, "false", "False", 0, "0", "no", "out_of_stock",
                "outofstock", "sold_out", "unavailable")


def _stock_state(raw):
    """Tri-state stock: True / False / None(unknown, field absent).

    Unknown must never be counted as out-of-stock (that filtered
    29/29 Cuelinks candidates); unknown candidates go through
    destination-page verification instead.
    """
    if raw in _TRUE_STOCK:
        return True
    if raw in _FALSE_STOCK:
        return False
    return None


def parse_expiry(value):
    """Parse ISO / RFC-822 / YYYY-MM-DD / epoch expiry -> aware datetime|None."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=IST)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=IST)
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=IST)
    except (TypeError, ValueError):
        return None


def _http_error_detail(exc):
    """Server error body nunchi chinna safe message. Key eppudu raadhu.

    Cuelinks 403 body lo exact reason untundi (e.g. missing scope);
    adhi log chesthe secret/scope problem ventane telustundi.
    """
    try:
        raw = exc.read(2048)
    except Exception:  # noqa: BLE001 - body lekapothe code matrame
        return ""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
    try:
        payload = json.loads(text)
        if isinstance(payload, dict):
            text = str(payload.get("error") or payload.get("message")
                       or payload.get("detail") or text)
    except (json.JSONDecodeError, ValueError):
        pass
    text = " ".join(text.split())[:300]
    # Token/key lanti long strings eppudu log cheyyamu.
    text = re.sub(r"(?i)(token|api[_-]?key|authorization)\s*[:=]?\s*\S+", r"\1 [redacted]", text)
    text = re.sub(r"\b[A-Za-z0-9_\-]{32,}\b", "[redacted]", text)
    return text


def _http_error(source_label, exc):
    detail = _http_error_detail(exc)
    msg = f"{source_label} HTTP {exc.code} error vachindi."
    if detail:
        msg += f" Server cheppindi: {detail}"
    if exc.code == 403 and "Cuelinks" in source_label:
        msg += (" 403 ante samanyanga API key ki scope ledhu "
                "(offers ki read:offers, convert ki write:links) leda "
                "GitHub Secret lo paatha/wrong key undi. Cuelinks lo key "
                "scopes check chesi, kotha key tho CUELINKS_API_KEY secret "
                "update cheyandi.")
    if exc.code == 401 and "Cuelinks" in source_label:
        msg += " Key invalid/expired; CUELINKS_API_KEY secret update cheyandi."
    return ValueError(msg)


def _http_get_bytes(url, headers, opener, source_label):
    """GET bytes. Errors name source + server reason, never URL/secrets."""
    req = urllib.request.Request(url, headers=headers or {})
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=30) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        raise _http_error(source_label, exc)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError(f"{source_label} network error: {type(exc).__name__}")


def append_query_param(url, key, value):
    parts = urllib.parse.urlparse(url)
    query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
    query[key] = value
    return urllib.parse.urlunparse(
        parts._replace(query=urllib.parse.urlencode(query))
    )


def _clean_candidate(title, price, mrp, url, image_url="", note="",
                     source="", merchant="", expires_at=None, in_stock=True,
                     category="", require_discount=False, percent_off=0,
                     discount_text="", offer_only=False, rating=None,
                     review_count=0, popularity=0):
    price_val = parse_money_value(price)
    mrp_val = parse_money_value(mrp)
    if mrp_val is not None and price_val is not None and mrp_val <= price_val:
        mrp_val = None  # no real discount; never show a fake one
    image = str(image_url or "").strip()
    if image and not _is_http_url(image):
        image = ""
    expiry = parse_expiry(expires_at)
    return {
        "title": " ".join(str(title or "").split())[:200],
        "price": price_val,
        "mrp": mrp_val,
        "url": str(url or "").strip(),
        "image_url": image,
        "note": " ".join(str(note or "").split())[:500],
        "source": source,
        "merchant": str(merchant or "").strip(),
        "expires_at": expiry.isoformat() if expiry else None,
        "in_stock": in_stock,
        "category": " ".join(str(category or "").split()),
        "require_discount": bool(require_discount),
        "percent_off": int(percent_off or 0),
        "discount_text": " ".join(str(discount_text or "").split())[:120],
        "offer_only": bool(offer_only),
        "rating": parse_money_value(rating),
        "review_count": int(parse_money_value(review_count) or 0),
        "popularity": parse_money_value(popularity) or 0,
    }


def parse_flipkart_products(payload, affiliate_id):
    """Parse Flipkart Affiliate API search payload -> candidate list.

    Documented shape: {"products": [{"productBaseInfoV1": {...}}, ...]}.
    Parsed defensively; an unexpected shape raises a clear ValueError.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("products"), list):
        keys = sorted(payload.keys()) if isinstance(payload, dict) else type(payload).__name__
        raise ValueError(
            f"Flipkart API response shape artham kaledu (keys: {keys}). "
            "Affiliate account/API access check cheyandi."
        )
    candidates = []
    for entry in payload["products"]:
        if not isinstance(entry, dict):
            continue
        info = (
            entry.get("productBaseInfoV1")
            or entry.get("productBaseInfo")
            or entry.get("productInfo")
            or entry
        )
        if not isinstance(info, dict):
            continue
        image = _first_present(info, ("imageUrl", "image_url", "image"))
        image_urls = info.get("imageUrls") or info.get("image_urls")
        if not image and isinstance(image_urls, dict) and image_urls:
            def _size_key(item):
                digits = re.sub(r"[^0-9]", "", str(item[0]))
                return int(digits) if digits else 0
            image = sorted(image_urls.items(), key=_size_key)[-1][1]
        elif not image and isinstance(image_urls, list) and image_urls:
            image = image_urls[0]
        url = _first_present(info, ("productUrl", "product_url", "url", "link")) or ""
        if url and affiliate_id and _is_http_url(str(url)) \
                and not get_query_param(str(url), "affid"):
            url = append_query_param(str(url), "affid", affiliate_id)
        in_stock = _stock_state(
            _first_present(info, ("inStock", "in_stock", "available")))
        candidates.append(_clean_candidate(
            title=_first_present(info, ("title", "productTitle", "name")),
            price=_first_present(info, (
                "flipkartSpecialPrice", "flipkartSellingPrice",
                "specialPrice", "sellingPrice", "price",
            )),
            mrp=_first_present(info, ("maximumRetailPrice", "mrp", "retailPrice")),
            url=url,
            image_url=image,
            note="Flipkart deal",
            source="flipkart",
            merchant="Flipkart",
            in_stock=in_stock,
        ))
    return candidates


def fetch_flipkart_candidates(config, opener=None):
    """Keyword search via the Flipkart Affiliate API (registered affiliates)."""
    if not config.flipkart_configured:
        raise ValueError(
            "Flipkart Affiliate credentials ledu: FLIPKART_AFFILIATE_ID mariyu "
            "FLIPKART_AFFILIATE_TOKEN env/GitHub Secrets lo pettandi "
            "(chat lo pampoddu). Mundu Flipkart Affiliate program lo register avandi."
        )
    headers = {
        "Fk-Affiliate-Id": config.flipkart_affiliate_id,
        "Fk-Affiliate-Token": config.flipkart_affiliate_token,
        "Accept": "application/json",
    }
    candidates, errors = [], []
    for keyword in config.flipkart_keywords:
        query = urllib.parse.urlencode({"query": keyword, "resultCount": 10})
        try:
            raw = _http_get_bytes(
                f"{FLIPKART_SEARCH_URL}?{query}", headers, opener, "Flipkart API"
            )
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            errors.append(f"Flipkart API '{keyword}': invalid JSON response.")
            continue
        except ValueError as exc:
            errors.append(str(exc))
            continue
        candidates.extend(parse_flipkart_products(payload, config.flipkart_affiliate_id))
    if errors and not candidates:
        raise ValueError(" ".join(errors))
    for error in errors:
        log.warning("%s", error)
    return candidates


_FEED_TITLE_KEYS = ("title", "name", "product_name", "productName", "deal_title")
_FEED_PRICE_KEYS = ("price", "sale_price", "selling_price", "offer_price",
                    "current_price", "discounted_price")
_FEED_MRP_KEYS = ("mrp", "old_price", "original_price", "retail_price",
                  "maximum_retail_price", "list_price")
_FEED_URL_KEYS = ("url", "link", "deal_url", "affiliate_url", "product_url",
                  "tracking_url", "goto_url")
_FEED_IMAGE_KEYS = ("image", "image_url", "imageUrl", "thumbnail", "picture")
_FEED_MERCHANT_KEYS = ("merchant", "store", "advertiser", "brand_store", "site")
_FEED_EXPIRY_KEYS = ("expiry", "expires_at", "expiration_date", "valid_until",
                     "end_date", "valid_till")


def _candidate_from_mapping(item, source):
    merchant = _first_present(item, _FEED_MERCHANT_KEYS) or ""
    note = _first_present(item, ("note", "description", "short_description")) or ""
    if merchant and merchant.lower() not in str(note).lower():
        note = f"{merchant} deal" + (f" — {note}" if note else "")
    return _clean_candidate(
        title=_first_present(item, _FEED_TITLE_KEYS),
        price=_first_present(item, _FEED_PRICE_KEYS),
        mrp=_first_present(item, _FEED_MRP_KEYS),
        url=_first_present(item, _FEED_URL_KEYS),
        image_url=_first_present(item, _FEED_IMAGE_KEYS),
        note=note,
        source=source,
        merchant=merchant,
        expires_at=_first_present(item, _FEED_EXPIRY_KEYS),
        in_stock=_stock_state(
            _first_present(item, ("in_stock", "inStock", "available"))),
        category=_first_present(item, ("category", "categories")) or "",
        rating=_first_present(item, ("rating", "average_rating", "stars")),
        review_count=_first_present(
            item, ("review_count", "reviews", "rating_count", "ratings")),
        popularity=_first_present(
            item, ("popularity", "sales", "orders", "units_sold")),
    )


def _extract_json_items(payload, depth=0):
    """Find the list of deal dicts inside common feed JSON shapes."""
    if depth > 4:
        return []
    if isinstance(payload, list):
        return [i for i in payload if isinstance(i, dict)]
    if isinstance(payload, dict):
        for key in ("deals", "products", "items", "results", "offers", "data", "feed"):
            if key in payload:
                items = _extract_json_items(payload[key], depth + 1)
                if items:
                    return items
        if _first_present(payload, _FEED_TITLE_KEYS) and _first_present(payload, _FEED_URL_KEYS):
            return [payload]
    return []


def _local_tag(tag):
    return str(tag).rsplit("}", 1)[-1].lower()


def _parse_xml_feed(raw, source):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError(f"Feed XML parse avvaledu: {exc}")
    candidates = []
    for node in root.iter():
        if _local_tag(node.tag) not in ("item", "entry", "offer", "product"):
            continue
        fields = {}
        for child in node:
            name = _local_tag(child.tag)
            text = (child.text or "").strip()
            if name == "link" and child.get("href"):
                fields.setdefault("link", child.get("href"))
            elif name in ("enclosure", "content", "thumbnail") and child.get("url"):
                fields.setdefault("image", child.get("url"))
            elif text:
                fields.setdefault(name, text)
        if fields:
            candidates.append(_candidate_from_mapping(fields, source))
    return candidates


def parse_feed_payload(raw, source="feed"):
    """Parse a JSON or RSS/XML affiliate feed payload -> candidate list."""
    text = raw.decode("utf-8", errors="replace").strip() if isinstance(raw, bytes) else str(raw)
    if text.startswith(("{", "[")):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Feed JSON parse avvaledu: {exc}")
        items = _extract_json_items(payload)
        if not items:
            raise ValueError(
                "Feed JSON lo deals list kanipinchaledu "
                "(deals/products/items/results/offers/data key expect chestunnanu)."
            )
        return [_candidate_from_mapping(item, source) for item in items]
    if text.startswith("<"):
        return _parse_xml_feed(raw if isinstance(raw, bytes) else text.encode(), source)
    raise ValueError("Feed format artham kaledu: JSON leda RSS/XML feed URL ivvandi.")


def _feed_headers(config):
    headers = {"Accept": "application/json, application/rss+xml, application/xml, text/xml"}
    raw = config.deal_feed_auth_header
    if raw:
        if ":" in raw:
            name, value = raw.split(":", 1)
            headers[name.strip()] = value.strip()
        else:
            headers["Authorization"] = raw
    return headers


def fetch_feed_candidates(config, opener=None):
    """Fetch every DEAL_FEED_URLS feed (network feeds the owner joined)."""
    if not config.deal_feed_urls:
        raise ValueError(
            "DEAL_FEED_URLS ledu. EarnKaro/Cuelinks/Admitad lanti free "
            "affiliate network lo join ayyi, vallu ichina JSON/RSS feed URL ni "
            "env/GitHub Secrets lo pettandi (chat lo secret pampoddu)."
        )
    candidates, errors = [], []
    for index, url in enumerate(config.deal_feed_urls, start=1):
        label = f"Deal feed #{index}"
        try:
            raw = _http_get_bytes(url, _feed_headers(config), opener, label)
            candidates.extend(parse_feed_payload(raw, source=f"feed{index}"))
        except ValueError as exc:
            errors.append(str(exc))
    if errors and not candidates:
        raise ValueError(" ".join(errors))
    for error in errors:
        log.warning("%s", error)
    return candidates


def _candidate_discount(cand):
    return (discount_percent(cand.get("price"), cand.get("mrp"))
            or int(cand.get("percent_off") or 0))


# Shopping relevance: channel niche anni shopping categories (instruments,
# gadgets, tools, music, home, fashion, mobile accessories...). Software/
# hosting/subscription/VPN/course/finance offers shopping kaadhu — Cuelinks
# lo Picwish subscription, DreamHost lanti offers vachayi, avi block.
# Owner rule 2027-01-02: ONLY these trusted sites, specific product only.
ALLOWED_MERCHANTS = ("flipkart", "amazon", "meesho", "myntra", "ajio")
ALLOWED_HOSTS = ("flipkart.com", "amazon.in", "amazon.com", "meesho.com",
                 "myntra.com", "ajio.com")

def allowed_merchant(deal):
    merchant = str(deal.get("merchant") or "").lower()
    if any(m in merchant for m in ALLOWED_MERCHANTS):
        return True
    dest = str(deal.get("destination_url") or deal.get("url") or "").lower()
    return any(h in dest for h in ALLOWED_HOSTS)

NON_SHOPPING_KEYWORDS = (
    # software / online services
    "software", "saas", "antivirus", "vpn", "photo editor",
    "video editor", "ai tool", "ai tools", "website builder",
    "web design", "logo maker", "resume builder", "email marketing",
    "seo tool", "crm", "accounting software", "cloud storage",
    "picwish", "canva pro",
    # hosting / domains
    "web hosting", "hosting", "domain name", "domain registration",
    "domain", "dreamhost", "hostinger", "godaddy", "namecheap",
    "bluehost", "nordvpn", "expressvpn", "surfshark",
    # subscriptions / recharge / bills
    "subscription", "subscriptions", "recharge", "bill payment",
    "dth", "broadband",
    # courses / education services
    "online course", "course", "courses", "e learning", "coursera",
    "udemy", "unacademy", "byju",
    # finance / gambling / other services
    "loan", "loans", "credit card", "debit card", "insurance",
    "mutual fund", "demat", "stock market", "trading app", "crypto",
    "bitcoin", "betting", "casino", "rummy", "fantasy sports",
    "matrimony", "astrology", "horoscope",
)

# Ranking preference matrame (block kaadhu): telisina shopping merchant/
# category/title unna deal mundu vastundi; teliyani deal kuda queue avvachu.
SHOPPING_MERCHANTS = (
    "flipkart", "amazon", "myntra", "ajio", "nykaa", "snapdeal",
    "tatacliq", "croma", "reliance digital", "vijay sales", "decathlon",
    "firstcry", "limeroad", "bewakoof", "boat", "noise", "fire boltt",
    "zebronics", "portronics", "realme", "oneplus", "samsung", "lg",
    "whirlpool", "puma", "nike", "adidas", "bata", "lifestyle",
    "westside", "pantaloons", "shoppers stop", "bigbasket", "blinkit",
    "zepto", "jiomart",
)
SHOPPING_KEYWORDS = (
    "fashion", "clothing", "apparel", "footwear", "shoes", "sneakers",
    "electronics", "gadget", "gadgets", "mobile", "smartphone", "phone",
    "accessories", "earbuds", "headphones", "speaker", "smartwatch",
    "home", "kitchen", "appliance", "appliances", "washing machine",
    "refrigerator", "fridge", "television", "tv", "air conditioner",
    "laptop", "computer", "microwave", "oven", "geyser", "fan",
    "furniture", "decor",
    "tools", "hardware", "music", "instrument", "instruments", "guitar",
    "keyboard", "drum", "beauty", "skincare", "makeup", "personal care",
    "toys", "baby", "sports", "fitness", "gym", "luggage", "bag", "bags",
    "watch", "watches", "jewellery", "jewelry", "sunglasses", "grocery",
    "snacks", "cycle", "bicycle", "car accessories", "bike accessories",
    "pet supplies", "stationery", "books",
)


def _relevance_text(deal, fields=("title", "merchant", "category",
                                   "categories", "note", "url",
                                   "destination_url")):
    """Lowercase word text for keyword matching (URLs split into words)."""
    blob = " ".join(str((deal or {}).get(f) or "") for f in fields)
    return " " + re.sub(r"[^a-z0-9]+", " ", blob.lower()).strip() + " "


def _keyword_hits(text, keywords):
    return [k for k in keywords if f" {k} " in text]


def non_shopping_match(deal):
    """Blocklist keyword that makes this deal non-shopping, else ''."""
    hits = _keyword_hits(_relevance_text(deal), NON_SHOPPING_KEYWORDS)
    return hits[0] if hits else ""


def is_shopping_relevant(deal):
    return not non_shopping_match(deal)


_GENERIC_DEST_RE = re.compile(
    r"/(collections?|category|categories|search|brands?|region|shop|"
    r"home|index)(/|\?|$)", re.I)


def destination_quality(deal):
    """'product' / 'generic' / 'homepage' for the affiliate destination.

    Cuelinks coupon offers often land on a merchant homepage, brand
    page or collection (Uniqlo home, Nykaa brand page) — user ki
    product kanipinchadhu, generic website open avuthundi. Homepage
    destinations never queue; generic pages rank below product pages.
    """
    url = str(deal.get("destination_url") or "")
    if not url.startswith("http"):
        return "generic"
    path = urllib.parse.urlparse(url).path.rstrip("/")
    segments = [s for s in path.split("/") if s]
    # / , /in , /in/en  -> homepage (locale segments only)
    if len(segments) <= 2 and all(len(s) <= 3 for s in segments):
        return "homepage"
    if _GENERIC_DEST_RE.search(path):
        return "generic"
    return "product" if len(segments) >= 2 else "generic"


def shopping_score(deal):
    """Higher = more clearly shopping (merchant > category > title)."""
    merchant = _relevance_text(deal, ("merchant", "url", "destination_url"))
    category = _relevance_text(deal, ("category", "categories"))
    title = _relevance_text(deal, ("title",))
    score = 0
    if _keyword_hits(merchant, SHOPPING_MERCHANTS):
        score += 4
    score += min(3, len(_keyword_hits(category, SHOPPING_KEYWORDS)))
    score += min(3, len(_keyword_hits(title, SHOPPING_KEYWORDS)))
    return score


def purge_queue(state, dry_run=False, post_times=None, now=None):
    """Remove queued non-shopping deals (blocklist). Returns removed list.

    Actions lo state.json clean cheyyadaniki: `bot.py purge-queue`.
    Unknown-shopping deals teeyamu — blocklist match ayinavi matrame.
    Purge tarvatha migilina deals earliest slots ki compact ga
    reschedule avuthayi (slot gaps undavu); dry-run lo mutation ledu.
    """
    removed = [d for d in state.get("queue", []) if non_shopping_match(d) or not allowed_merchant(d) or not d.get("price") or destination_quality(d) != "product"]
    if not dry_run:
        if removed:
            state["queue"] = [d for d in state.get("queue", [])
                              if d not in removed]
        reschedule_queue(
            state,
            post_times or parse_post_times(DEFAULT_POST_TIMES),
            now or datetime.now(IST),
        )
    return removed


def deal_score(cand):
    """Rank genuine value at any price.

    Discount % matters most, then absolute ₹ savings (log-scaled so a
    washing machine does not automatically beat every small deal),
    rating/review popularity when the feed provides it, and shopping
    relevance. Price itself is never a cap or a penalty.
    """
    import math
    price = cand.get("price") or 0
    mrp = cand.get("mrp") or 0
    savings = max(0.0, mrp - price) if mrp and price else 0.0
    rating = cand.get("rating") or 0
    reviews = cand.get("review_count") or 0
    popularity = cand.get("popularity") or 0
    return (
        _candidate_discount(cand) * 2.0
        + math.log10(savings + 1) * 12.0
        + min(float(rating), 5.0) * 4.0
        + math.log10(max(reviews, popularity) + 1) * 3.0
        + shopping_score(cand)
    )


def rank_candidates(candidates):
    """Best first by genuine discount/savings/rating, any price/category."""
    return sorted(candidates, key=lambda c: -deal_score(c))


def process_candidates(state, candidates, post_times, now, max_price_inr=0.0,
                       dry_run=False, limit=5, amazon_tag="", flipkart_id="",
                       verify_fn=None):
    """Filter/dedupe/rank candidates and queue the best into IST slots.

    Stage counts report + log lo untayi (seen/not_shopping/expired/
    out_of_stock/no_discount/no_price/over_price/not_affiliated/
    duplicate) — 0 deals vasthe ye stage lo anni poyayo ventane
    telustundi. Secrets log avvavu. Non-shopping (software/hosting/
    subscription/VPN/course/finance) deals queue avvavu.

    No price cap by default (max_price_inr=0): washing machines,
    electronics and every shopping category compete on genuine
    discount %, ₹ savings and rating/popularity. Relaxed (26 Dec):
    exact INR price when the destination proves it; coupon/offer deals
    queue as offer-only with affiliate link + #ad and no price claim;
    stock unknown queues labelled check-price. Proven non-INR currency,
    proven out-of-stock and collection false prices never queue.
    Returns a report dict. In dry-run the state is not mutated.
    """
    # Total queue cap: `limit` (FETCH_MAX_QUEUE, default 5) queue motham
    # size cap, prathi fetch ki kotthaga add chese count kadhu. Queue
    # already cap daggara unte fetch emi add cheyyadu (bloat avvadhu).
    queue_before = len(state.get("queue", []))
    room = max(0, limit - queue_before)
    report = {
        "seen": len(candidates), "filtered": 0, "expired": 0,
        "invalid": 0, "duplicates": 0, "queued": 0, "selected": [],
        "affiliate_blocked": 0, "warnings": [],
        "out_of_stock": 0, "no_discount": 0, "no_price": 0,
        "over_price": 0, "offer_only": 0, "fallback_over_price": 0,
        "not_shopping": 0, "unverified": 0, "verified": 0, "relaxed": 0,
        "queue_before": queue_before,
        "queue_cap": limit, "queue_room": room, "rescheduled": 0,
    }
    if not dry_run:
        # Fetch start lone gaps compact cheyyandi (purge tarvatha kuda).
        report["rescheduled"] = reschedule_queue(state, post_times, now)
    tiers = {1: [], 2: [], 3: []}
    for cand in candidates:
        if not allowed_merchant(cand):
            report["filtered"] += 1
            report["not_allowed_merchant"] = report.get("not_allowed_merchant", 0) + 1
            continue
        if destination_quality(cand) != "product":
            report["filtered"] += 1
            report["generic_destination"] = report.get("generic_destination", 0) + 1
            continue
        if non_shopping_match(cand):
            # Shopping niche kaadhu (software/hosting/subscription...).
            report["not_shopping"] += 1
            report["filtered"] += 1
            continue
        if destination_quality(cand) == "homepage":
            # Link click chesthe merchant homepage matrame open
            # avuthundi, product/deal kanipinchadhu — queue cheyyamu.
            report["generic_destination"] = \
                report.get("generic_destination", 0) + 1
            report["filtered"] += 1
            continue
        expiry = parse_expiry(cand.get("expires_at"))
        if expiry and expiry <= now:
            report["expired"] += 1
            report["filtered"] += 1
            continue
        if cand.get("in_stock") is False:
            report["out_of_stock"] += 1
            report["filtered"] += 1
            continue
        # Unknown stock / no exact price / no real image: destination
        # check. 'verified' (exact INR+stock) and relaxed 'offer'
        # (coupon/offer, no false price, stock unknown labelled) queue;
        # proven out-of-stock / wrong currency never queue.
        if (cand.get("in_stock") is not True or cand.get("price") is None
                or not cand.get("image_url")):
            verify = verify_fn or deal_verify.verify_candidate
            status, cand = verify(cand)
            if status == "out_of_stock":
                report["out_of_stock"] += 1
                report["filtered"] += 1
                continue
            # Owner 2027-01-02: price at search time is the post price;
            # destination recheck stripping it (Flipkart bot-block) must
            # not kill an allowed specific-product deal. Later price
            # change is not our responsibility (message says so).
            if status in ("offer", "unverified") and cand.get("price") and allowed_merchant(cand) and destination_quality(cand) == "product":
                cand = dict(cand, offer_only=False, stock_unknown=True)
                status = "offer"
            elif status not in ("verified", "offer"):
                report["unverified"] += 1
                report["filtered"] += 1
                continue
            report["verified" if status == "verified" else "relaxed"] += 1
            if cand.get("mrp") is not None and cand.get("price") is not None \
                    and cand["mrp"] <= cand["price"]:
                cand = dict(cand, mrp=None)
        if cand.get("require_discount") and not _candidate_discount(cand) \
                and not cand.get("discount_text"):
            # Check-before-post: no genuine discount, no post.
            report["no_discount"] += 1
            report["filtered"] += 1
            continue
        price = cand.get("price")
        offer_only = bool(cand.get("offer_only")) or price is None
        if price is not None and price <= 0:
            report["invalid"] += 1
            report["filtered"] += 1
            continue
        if offer_only:
            # Owner rule 2027-01-02: specific product + exact price at
            # search time matrame. Offer/website deals queue avvavu.
            report["no_price"] += 1
            report["filtered"] += 1
            continue
        # No price cap ever (owner rule 26 Dec: best deals any price).
        # MAX_PRICE_INR env inka ekkadaina 499 unna kuda ignore chestham;
        # 28 Dec runs lo over_price=7 valla queue starve ayyindi.
        else:
            tier = 1
        try:
            deal = validate_deal(cand.get("title"), price, cand.get("mrp"),
                                 cand.get("url"), cand.get("image_url") or "",
                                 allow_no_price=offer_only)
        except ValueError:
            report["invalid"] += 1
            report["filtered"] += 1
            continue
        deal["note"] = cand.get("note") or ""
        deal["source"] = cand.get("source") or ""
        deal["merchant"] = cand.get("merchant") or ""
        deal["expires_at"] = cand.get("expires_at")
        deal["category"] = cand.get("category") or ""
        deal["destination_url"] = cand.get("destination_url") or ""
        deal["dest_quality"] = destination_quality(cand)
        deal["percent_off"] = int(cand.get("percent_off") or 0)
        deal["discount_text"] = cand.get("discount_text") or ""
        deal["offer_only"] = offer_only
        deal["stock_unknown"] = bool(cand.get("stock_unknown")) or \
            cand.get("in_stock") is not True
        deal["rating"] = cand.get("rating")
        deal["review_count"] = cand.get("review_count") or 0
        deal["popularity"] = cand.get("popularity") or 0
        deal["deal_score"] = round(deal_score(cand), 2)
        deal["in_stock"] = cand.get("in_stock")
        deal["fetched_at"] = now.isoformat()
        try:
            deal, warnings = prepare_affiliate_deal(
                deal, amazon_tag=amazon_tag, flipkart_id=flipkart_id, now=now
            )
        except ValueError as exc:
            # Plain/foreign-tag Amazon/Flipkart feed link: earns nothing
            # for the owner, so it is never queued automatically.
            report["affiliate_blocked"] += 1
            report["filtered"] += 1
            report["warnings"].append(f"{deal['title']}: {exc}")
            continue
        report["warnings"].extend(warnings)
        tiers[tier].append(deal)

    eligible = list(tiers[1])
    # Offer-only deals fill remaining slots (exact price ledu ani post
    # lo clear ga untundi); priced deals ki first preference, tarvatha
    # product-page offers, chivara generic collection/brand offers.
    eligible.extend(tiers[2])
    eligible.extend(tiers[3])

    # Category diversity: best deal of each category first (instruments,
    # gadgets, tools, music, home, fashion...), then the rest by rank.
    # Tier order matram break cheyyamu: priced mundu, offer-only tarvatha.
    priced = [d for d in eligible if d.get("price")]
    offers = [d for d in eligible if not d.get("price")]
    diverse = []
    for group in (priced, offers):
        ranked = rank_candidates(group)
        if group is offers:
            # Product-page destination offers generic collection/brand
            # offers kante mundu (link product ke vellali).
            ranked.sort(key=lambda d: d.get("dest_quality") != "product")
        seen_categories = set()
        for deal in ranked:
            cat = (deal.get("category") or "").lower()
            if cat and cat not in seen_categories:
                seen_categories.add(cat)
                diverse.append(deal)
        diverse.extend(d for d in ranked if d not in diverse)
    seen_urls = set()
    for deal in diverse:
        norm = normalize_url(deal["url"])
        if norm in seen_urls or is_duplicate(state, deal["url"]):
            report["duplicates"] += 1
            continue
        seen_urls.add(norm)
        if len(report["selected"]) >= room:
            report["filtered"] += 1
            continue
        if deal.get("offer_only"):
            report["offer_only"] += 1
        if dry_run:
            report["selected"].append(deal)
        else:
            stored = add_deal(state, deal, post_times, now)
            report["selected"].append(stored)
            report["queued"] += 1
    if dry_run:
        report["queued"] = 0
    log.info(
        "Deal filter stages: seen=%d not_shopping=%d expired=%d "
        "out_of_stock=%d no_discount=%d no_price=%d over_price=%d "
        "invalid=%d not_affiliated=%d duplicates=%d unverified=%d verified=%d relaxed=%d "
        "offer_only_selected=%d selected=%d queued=%d "
        "queue_before=%d queue_cap=%d rescheduled=%d",
        report["seen"], report["not_shopping"], report["expired"],
        report["out_of_stock"],
        report["no_discount"], report["no_price"], report["over_price"],
        report["invalid"], report["affiliate_blocked"],
        report["duplicates"], report["unverified"], report["verified"],
        report["relaxed"],
        report["offer_only"], len(report["selected"]),
        report["queued"], report["queue_before"], report["queue_cap"],
        report["rescheduled"],
    )
    return report


def fetch_deals(config, store, opener=None, dry_run=False, now=None, limit=None):
    """Fetch from configured affiliate sources and queue the best deals."""
    now = now or datetime.now(IST)
    if not config.fetch_configured:
        raise ValueError(
            "Automatic search ki source ledu Guruvu garu: Cuelinks API key "
            "(CUELINKS_API_KEY), Flipkart Affiliate credentials "
            "(FLIPKART_AFFILIATE_ID + FLIPKART_AFFILIATE_TOKEN) leda affiliate "
            "network feed (DEAL_FEED_URLS) env/GitHub Secrets lo pettandi. "
            "Credentials lekunda bot anni shopping sites ni magic ga search "
            "cheyyaledu. Secrets chat lo pampoddu."
        )
    # Queued plain allowed-product links ni automation ye affiliate
    # link ga convert chestundi (fetch step lo Cuelinks env untundi).
    converted_any = False
    if config.cuelinks_configured and not dry_run:
        for deal in store.state.get("queue", []):
            if deal.get("destination_url") and deal.get("url") == deal.get("destination_url") and allowed_merchant(deal):
                try:
                    converted = cuelinks_convert(config, deal["destination_url"], opener=opener)
                except ValueError:
                    converted = None
                if converted:
                    deal["url"] = converted["url"]
                    converted_any = True
        if converted_any:
            store.save()
    candidates, errors, sources = [], [], []
    if config.cuelinks_configured:
        try:
            found = fetch_cuelinks_candidates(config, opener=opener, now=now)
            candidates.extend(found)
            sources.append(f"Cuelinks API ({len(found)} candidates)")
        except ValueError as exc:
            errors.append(str(exc))
    if config.flipkart_configured:
        try:
            found = fetch_flipkart_candidates(config, opener=opener)
            candidates.extend(found)
            sources.append(f"Flipkart Affiliate API ({len(found)} candidates)")
        except ValueError as exc:
            errors.append(str(exc))
    if config.deal_feed_urls:
        try:
            found = fetch_feed_candidates(config, opener=opener)
            candidates.extend(found)
            sources.append(f"Affiliate feed(s) ({len(found)} candidates)")
        except ValueError as exc:
            errors.append(str(exc))
    if errors and not sources:
        raise ValueError(" ".join(errors))
    report = process_candidates(
        store.state, candidates, config.post_times, now,
        max_price_inr=config.max_price_inr, dry_run=dry_run,
        limit=limit or config.fetch_max_queue,
        amazon_tag=config.amazon_associate_tag,
        flipkart_id=config.flipkart_affiliate_id,
    )
    report["sources"] = sources
    report["errors"] = errors
    report["dry_run"] = dry_run
    # Groq trendy message per selected deal (template fallback inside).
    # Stored on the deal so post-due needs no AI call or key.
    for deal in report["selected"]:
        deal["message_text"] = format_deal_message(config, deal, opener=opener)
    if not dry_run and (report["queued"] or report.get("rescheduled")):
        store.save()
    return report


def fetch_cuelinks_deals(config, store, opener=None, dry_run=False,
                         now=None, limit=None):
    """Cuelinks-only fetch (fetch-cuelinks CLI). Same checks as fetch_deals."""
    now = now or datetime.now(IST)
    if not config.cuelinks_configured:
        raise ValueError(
            "CUELINKS_API_KEY ledu. Cuelinks free publisher account create "
            "chesi, API key ni env/GitHub Secrets lo pettandi (chat lo "
            "pampoddu). README lo steps unnayi."
        )
    candidates = fetch_cuelinks_candidates(config, opener=opener, now=now)
    report = process_candidates(
        store.state, candidates, config.post_times, now,
        max_price_inr=config.max_price_inr, dry_run=dry_run,
        limit=limit or config.fetch_max_queue,
        amazon_tag=config.amazon_associate_tag,
        flipkart_id=config.flipkart_affiliate_id,
    )
    report["sources"] = [f"Cuelinks API ({len(candidates)} candidates)"]
    report["errors"] = []
    report["dry_run"] = dry_run
    for deal in report["selected"]:
        deal["message_text"] = format_deal_message(config, deal, opener=opener)
    if not dry_run and (report["queued"] or report.get("rescheduled")):
        store.save()
    return report


def format_fetch_report(report):
    lines = [
        "🔎 <b>Deal fetch report</b>" + (" (dry-run, queue cheyyaledu)" if report.get("dry_run") else ""),
        f"Sources: {'; '.join(report.get('sources') or ['-'])}",
        f"Seen: {report['seen']} | Filtered: {report['filtered']} "
        f"(not-shopping {report.get('not_shopping', 0)}, "
        f"expired {report['expired']}, out-of-stock "
        f"{report.get('out_of_stock', 0)}, no-discount "
        f"{report.get('no_discount', 0)}, no-price "
        f"{report.get('no_price', 0)}, over-price "
        f"{report.get('over_price', 0)}, invalid {report['invalid']}, "
        f"not-affiliated {report.get('affiliate_blocked', 0)}, "
        f"unverified {report.get('unverified', 0)}) | "
        f"Duplicates: {report['duplicates']} | "
        f"Offer-only: {report.get('offer_only', 0)} | "
        f"Queued: {report['queued']}",
    ]
    for deal in report.get("selected", []):
        pct = discount_percent(deal.get("price"), deal.get("mrp")) \
            or int(deal.get("percent_off") or 0)
        if deal.get("price"):
            suffix = f" ({pct}% OFF)" if pct else ""
            lines.append(
                f"• {html.escape(deal['title'])} — {_money(deal['price'])}{suffix}")
        else:
            offer = deal.get("discount_text") or (f"{pct}% OFF" if pct else "offer")
            lines.append(
                f"• {html.escape(deal['title'])} — {html.escape(offer)} "
                "(exact price link lo)")
    for warning in report.get("warnings", []):
        lines.append(f"⚠️ {html.escape(warning)}")
    for error in report.get("errors", []):
        lines.append(f"⚠️ {html.escape(error)}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Cuelinks V3 API (free publisher account) + Groq AI formatter (free tier)
# Runs on GitHub Actions; zero Muse quota. Keys via env only, never logged.
# --------------------------------------------------------------------------
def _http_post_json(url, payload, headers, opener, source_label):
    """POST JSON, return parsed JSON. Errors name source only, never secrets."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={**(headers or {}), "Content-Type": "application/json"},
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=30) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raise _http_error(source_label, exc)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError(f"{source_label} network error: {type(exc).__name__}")
    try:
        return json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError(f"{source_label} invalid JSON response ichindi.")


def _cuelinks_headers(config):
    # Docs: Authorization: Token <key> (Bearer kaadhu). Browser-lanti
    # User-Agent kuda: default Python-urllib UA ni konni CDNs 403 tho
    # block chestayi, anduke explicit UA peduthunnam.
    return {
        "Authorization": f"Token {config.cuelinks_api_key}",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (compatible; JKDealsTeluguBot/1.0; "
                      "+https://t.me/JKDealsTelugu)",
    }


def _destination_url(tracking_url):
    """Merchant URL inside a Cuelinks tracking_url (?url=...), else itself."""
    url = str(tracking_url or "").strip()
    inner = get_query_param(url, "url")
    return inner if inner and _is_http_url(inner) else url


def _parse_discount_text(*texts):
    """Discount text nunchi (percent, clean_text). Invent cheyyamu.

    'Flat 40% OFF', 'Up to 70% off', 'Rs.200 OFF', '₹150 cashback' lanti
    API ichina text matrame parse chestham.
    """
    blob = " ".join(str(t or "") for t in texts)
    blob = " ".join(blob.split())
    m = re.search(r"(\d{1,3})\s*%\s*(?:off|discount|cashback)?", blob, re.I)
    if m and 0 < int(m.group(1)) <= 95:
        pct = int(m.group(1))
        upto = "Up to " if re.search(r"up\s*to\s*$", blob[:m.start()], re.I) else ""
        return pct, f"{upto}{pct}% OFF"
    m = re.search(r"(?:flat\s*)?(?:rs\.?|₹|inr)\s*([0-9][0-9,]*)\s*"
                  r"(off|cashback|discount)", blob, re.I)
    if m:
        return 0, f"₹{int(m.group(1).replace(',', '')):,} {m.group(2).upper()}"
    m = re.search(r"\b(free shipping|buy one get one|bogo)\b", blob, re.I)
    if m:
        return 0, m.group(1).title()
    return 0, ""


def parse_cuelinks_offers(payload, stats=None):
    """Parse GET /offers payload -> candidates (defensive, many variants).

    Real Cuelinks offers chala varaku coupon/offer objects: title lo
    'Flat 40% OFF', campaign_name, tracking_url, end_date untayi kaani
    product price/image undavu. Andhuke:
    - field variants anni accept chestham (title/name, tracking_url/
      destination_url/url, discount_price/sale_price, campaign dict...),
    - price unna deal: genuine discount (MRP>price leda percent_off)
      unte matrame,
    - price leni offer: discount percent/text unte offer_only candidate
      (post lo 'offer chudandi', fake price ledhu),
    - discount ye leni offer drop.
    stats dict ichithe stage counts andulo fill avuthayi (secrets levu).
    """
    if stats is None:
        stats = {}
    for key in ("seen", "not_live", "no_url", "no_title", "no_discount",
                "not_shopping", "no_price_offer", "with_price", "kept"):
        stats.setdefault(key, 0)
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, dict):  # {"data": {"offers": [...]}} variant
        data = _first_present(data, ("offers", "items", "results", "data"))
    if not isinstance(data, list):
        keys = sorted(payload.keys()) if isinstance(payload, dict) else type(payload).__name__
        raise ValueError(
            f"Cuelinks offers response shape artham kaledu (keys: {keys}). "
            "API key scopes (read:offers) check cheyandi."
        )
    candidates = []
    for offer in data:
        if not isinstance(offer, dict):
            continue
        stats["seen"] += 1
        status = str(_first_present(
            offer, ("status", "offer_status", "state")) or "live").lower()
        if status not in ("live", "active", "approved", "published", ""):
            stats["not_live"] += 1
            continue
        tracking = str(_first_present(offer, (
            "tracking_url", "destination_url", "landing_url", "deal_url",
            "affiliate_url", "goto_url", "url", "link")) or "").strip()
        if not _is_http_url(tracking):
            stats["no_url"] += 1
            continue
        title = _first_present(offer, (
            "title", "name", "offer_title", "heading", "deal_title"))
        if not str(title or "").strip():
            stats["no_title"] += 1
            continue
        price = parse_money_value(_first_present(offer, (
            "discount_price", "sale_price", "offer_price", "current_price",
            "discounted_price", "selling_price", "price")))
        mrp = parse_money_value(_first_present(offer, (
            "original_price", "mrp", "list_price", "retail_price",
            "maximum_retail_price", "old_price")))
        if price is not None and price <= 0:
            price = None
        if mrp is not None and price is not None and mrp <= price:
            mrp = None
        percent_raw = parse_money_value(_first_present(offer, (
            "percent_off", "discount_percent", "discount_percentage",
            "off_percent", "percentage_off")))
        percent = int(percent_raw) if percent_raw and 0 < percent_raw <= 95 else 0
        description = str(_first_present(offer, (
            "description", "short_description", "offer_text",
            "discount_text", "terms")) or "")
        text_percent, discount_text = _parse_discount_text(
            _first_present(offer, ("discount_text", "offer_text", "coupon_text")),
            title, description)
        percent = percent or text_percent
        if percent and not discount_text:
            discount_text = f"{percent}% OFF"
        genuine = bool(discount_percent(price, mrp) or percent or discount_text)
        if not genuine:
            stats["no_discount"] += 1
            continue
        campaign = offer.get("campaign")
        merchant = str(_first_present(offer, (
            "campaign_name", "merchant", "store", "advertiser", "brand"))
            or (campaign.get("name") if isinstance(campaign, dict) else "")
            or "").strip()
        categories = offer.get("categories") or offer.get("category") or []
        category = ""
        if isinstance(categories, list) and categories:
            # Anni categories: blocklist category second unna kuda telustundi.
            names = [str(c.get("name") or "") if isinstance(c, dict)
                     else str(c) for c in categories]
            category = ", ".join(n for n in names if n.strip())
        elif isinstance(categories, dict):
            category = str(categories.get("name") or "")
        elif isinstance(categories, str):
            category = categories
        note = " ".join(description.split())[:300]
        coupon = str(_first_present(
            offer, ("coupon_code", "coupon", "promo_code")) or "").strip()
        if coupon and coupon.lower() not in note.lower():
            note = (note + f" Coupon code: {coupon}").strip()
        if merchant and merchant.lower() not in note.lower():
            note = f"{merchant} deal" + (f" — {note}" if note else "")
        in_stock = _stock_state(_first_present(
            offer, ("in_stock", "inStock", "available", "stock_status")))
        image = _first_present(offer, (
            "image_url", "image", "thumbnail", "imageUrl", "banner_url",
            "creative_url", "logo_url"))
        if not image and isinstance(campaign, dict):
            image = _first_present(campaign, ("image_url", "logo_url", "logo"))
        offer_only = price is None
        cand = _clean_candidate(
            title=title,
            price=price,
            mrp=mrp if price else None,
            url=_destination_url(tracking),
            image_url=image,
            note=note,
            source="cuelinks",
            merchant=merchant,
            expires_at=_first_present(offer, (
                "end_date", "valid_till", "valid_until", "expiry",
                "expires_at", "endDate", "expiration_date")),
            in_stock=in_stock,
            category=category,
            require_discount=True,
            percent_off=percent,
            discount_text=discount_text,
            offer_only=offer_only,
        )
        # Video kosam exact product page (image akkada nunchi matrame).
        cand["destination_url"] = _destination_url(tracking)
        if non_shopping_match(cand):
            # Software/hosting/subscription/VPN/course/finance: shopping
            # niche kaadhu, convert kuda cheyyamu (Picwish/DreamHost).
            stats["not_shopping"] += 1
            continue
        candidates.append(cand)
        stats["kept"] += 1
        stats["no_price_offer" if offer_only else "with_price"] += 1
    return candidates


def cuelinks_convert(config, url, opener=None):
    """POST /links/convert -> tracked link dict, or None if not affiliated.

    Only affiliated=true links earn commission, so anything else returns
    None and the deal is never queued.
    """
    body = {"url": url, "shorten": True, "subid": "jk-deals-telugu"}
    if str(config.cuelinks_channel_id).isdigit():
        body["channel_id"] = int(config.cuelinks_channel_id)
    payload = _http_post_json(
        f"{CUELINKS_BASE_URL}/links/convert",
        body,
        _cuelinks_headers(config), opener, "Cuelinks convert API",
    )
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        data = payload if isinstance(payload, dict) else {}
    if data.get("affiliated") is not True:
        return None
    link = str(data.get("short_url") or data.get("tracking_url") or "").strip()
    if not _is_http_url(link):
        return None
    campaign = data.get("campaign") or {}
    return {
        "url": link,
        "merchant": str(campaign.get("name") or "") if isinstance(campaign, dict) else "",
    }


def fetch_cuelinks_candidates(config, opener=None, now=None, max_convert=30):
    """Live Cuelinks offers -> affiliated tracked-link candidates.

    Searches all channel categories when CUELINKS_KEYWORDS is set, else one
    broad live-deals call. 0 candidates vasthe okka broad retry (offer_type/
    valid_on filters lekunda) — aa filters ye anni offers ni aapesthe
    telustundi. Every candidate's link is converted and only
    affiliated=true deals survive. Stage counts log avuthayi (no secrets).
    """
    if not config.cuelinks_configured:
        raise ValueError(
            "CUELINKS_API_KEY ledu. Cuelinks free publisher account create "
            "chesi, API key ni env/GitHub Secrets lo pettandi (chat lo pampoddu)."
        )
    now = now or datetime.now(IST)
    searches = config.cuelinks_keywords or [""]
    candidates, errors = [], []
    stats = {}

    def _search(keyword, broad=False):
        params = {"per_page": 100, "sort": "end_date", "order": "asc"}
        if not broad:
            params["offer_type"] = "deal"
            params["valid_on"] = now.date().isoformat()
        if str(config.cuelinks_channel_id).isdigit():
            params["channel_id"] = int(config.cuelinks_channel_id)
        if keyword:
            params["q"] = keyword
        url = f"{CUELINKS_BASE_URL}/offers?" + urllib.parse.urlencode(params)
        raw = _http_get_bytes(url, _cuelinks_headers(config), opener,
                              "Cuelinks offers API")
        return parse_cuelinks_offers(json.loads(raw.decode("utf-8")), stats)

    for keyword in searches:
        try:
            candidates.extend(_search(keyword))
        except json.JSONDecodeError:
            errors.append("Cuelinks offers API: invalid JSON response.")
        except ValueError as exc:
            errors.append(str(exc))
    if not candidates and not errors:
        log.warning(
            "Cuelinks: filtered search lo 0 candidates (seen=%d) — "
            "broad retry chestunnanu (offer_type/valid_on lekunda).",
            stats.get("seen", 0))
        try:
            candidates.extend(_search("", broad=True))
        except json.JSONDecodeError:
            errors.append("Cuelinks offers API: invalid JSON response.")
        except ValueError as exc:
            errors.append(str(exc))
    if errors and not candidates:
        raise ValueError(" ".join(errors))
    for error in errors:
        log.warning("%s", error)
    log.info(
        "Cuelinks offers stages: seen=%d not_live=%d no_url=%d "
        "no_title=%d no_discount=%d not_shopping=%d with_price=%d "
        "no_price_offer=%d kept=%d",
        stats.get("seen", 0), stats.get("not_live", 0),
        stats.get("no_url", 0), stats.get("no_title", 0),
        stats.get("no_discount", 0), stats.get("not_shopping", 0),
        stats.get("with_price", 0),
        stats.get("no_price_offer", 0), stats.get("kept", 0))

    # Rank, dedupe by destination URL, convert best first (capped).
    ranked, seen, duplicates = [], set(), 0
    for cand in rank_candidates(candidates):
        norm = normalize_url(cand["url"])
        if norm in seen:
            duplicates += 1
            continue
        seen.add(norm)
        ranked.append(cand)
    affiliated, not_affiliated, convert_errors, not_shopping = [], 0, 0, 0
    for cand in ranked[:max_convert]:
        try:
            converted = cuelinks_convert(config, cand["url"], opener=opener)
        except ValueError as exc:
            convert_errors += 1
            log.warning("Cuelinks convert avvaledu (%s): %s", cand["title"], exc)
            continue
        if converted is None:
            not_affiliated += 1
            log.info("Affiliated kadu, skip: %s", cand["title"])
            continue
        cand = dict(cand)
        cand["url"] = converted["url"]
        if converted["merchant"] and not cand.get("merchant"):
            cand["merchant"] = converted["merchant"]
        if non_shopping_match(cand):
            # Convert tarvatha merchant telisi non-shopping ayithe drop.
            not_shopping += 1
            log.info("Shopping kaadhu, skip: %s", cand["title"])
            continue
        affiliated.append(cand)
    log.info(
        "Cuelinks convert stages: ranked=%d duplicates=%d "
        "not_affiliated=%d convert_errors=%d not_shopping=%d affiliated=%d",
        len(ranked), duplicates, not_affiliated, convert_errors,
        not_shopping, len(affiliated))
    return affiliated


GROQ_SYSTEM_PROMPT = (
    "You write ONE trendy Telegram deal post in Telugu written with English "
    "(Roman) letters, for the channel JK Deals Telugu. Follow EXACTLY this "
    "format:\n"
    "🚨 LOOT DEAL ALERT 🚨\n\n"
    "🔥 <product title> 🔥\n"
    "✨ <one short benefit line in Telugu Roman>\n\n"
    "💸 MRP: ₹<mrp>\n"
    "✅ Ivvala Price: ₹<price> matrame! (<discount>% OFF)\n"
    "🛒 <merchant> lo available\n\n"
    "👉 BUY NOW: {BUY_LINK}\n\n"
    "⏰ Price/stock change avuthayi — buy chese mundu check cheyandi!\n"
    "👥 Friends ki share cheyandi, vallu kuda save chestharu!\n"
    "#JKDealsTelugu #LootDeal #ad\n"
    "STRICT RULES: Use ONLY the price, MRP, discount, title and merchant "
    "given in the input. NEVER invent or change any price, MRP, discount "
    "percent, stock claim or product feature. If MRP is not given, omit the "
    "MRP line and the OFF percent. Keep {BUY_LINK} exactly as written. "
    "Output only the post text, nothing else."
)


def _groq_output_ok(text, deal):
    """Check-before-post: Groq text must keep placeholder, #ad, real prices."""
    if not text or BUY_LINK_PLACEHOLDER not in text:
        return False
    if "#ad" not in text or "LOOT DEAL ALERT" not in text:
        return False
    if "stock takkuva" in text.lower() or "low stock" in text.lower():
        return False  # unverified stock claim -> reject, use template
    if not deal.get("price") or deal.get("stock_unknown"):
        return False  # offer/stock-unknown: Groq vaddu, template safe
    allowed = {int(deal["price"])}
    if deal.get("mrp"):
        allowed.add(int(deal["mrp"]))
    for amount in _CURRENCY_AMOUNT_RE.findall(text):
        if int(float(amount.replace(",", ""))) not in allowed:
            return False  # invented price -> reject, use template
    return True


def groq_format_deal(config, deal, opener=None):
    """Groq trendy message (HTML-escaped, link inserted) or None on failure."""
    if not config.groq_configured or not deal.get("price") or deal.get("stock_unknown"):
        return None
    pct = discount_percent(deal["price"], deal.get("mrp")) \
        or int(deal.get("percent_off") or 0)
    facts = {
        "title": deal["title"],
        "price_inr": int(deal["price"]),
        "mrp_inr": int(deal["mrp"]) if deal.get("mrp") else None,
        "discount_percent": pct or None,
        "merchant": deal.get("merchant") or "",
        "category": deal.get("category") or "",
        "note": _strip_conflicting_amounts(deal.get("note") or "", deal),
    }
    try:
        payload = _http_post_json(
            GROQ_CHAT_URL,
            {
                "model": config.groq_model,
                "temperature": 0.7,
                "max_tokens": 400,
                "messages": [
                    {"role": "system", "content": GROQ_SYSTEM_PROMPT},
                    {"role": "user", "content": json.dumps(facts, ensure_ascii=False)},
                ],
            },
            {"Authorization": f"Bearer {config.groq_api_key}"},
            opener, "Groq API",
        )
        text = payload["choices"][0]["message"]["content"].strip()
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        log.warning("Groq format avvaledu, template use chestunnanu: %s", exc)
        return None
    if not _groq_output_ok(text, deal):
        log.warning("Groq output check fail (price/placeholder), template use chestunnanu.")
        return None
    # Escape for Telegram HTML, then insert the real buy link.
    return html.escape(text).replace(
        html.escape(BUY_LINK_PLACEHOLDER), html.escape(deal["url"])
    )


def format_deal_message(config, deal, opener=None):
    """Groq message when available, else the built-in LOOT template."""
    groq_text = groq_format_deal(config, deal, opener=opener)
    if groq_text:
        disclosure = config.disclosure
        if disclosure:
            groq_text += f"\n\n<i>{html.escape(disclosure)}</i>"
        return groq_text
    template_deal = {k: v for k, v in deal.items() if k != "message_text"}
    return format_deal(template_deal, config.disclosure)


def prune_expired(state, now):
    """Remove queued deals whose offer expiry has passed. Returns removed."""
    removed = []
    kept = []
    for deal in state.get("queue", []):
        expiry = parse_expiry(deal.get("expires_at"))
        if expiry and expiry <= now:
            removed.append(deal)
        else:
            kept.append(deal)
    state["queue"] = kept
    return removed


# --------------------------------------------------------------------------
# Ad-video brief (JkEditalz Instagram/YouTube -> Telegram funnel)
# --------------------------------------------------------------------------
def next_queued_deal(state):
    queue = sorted(state.get("queue", []), key=lambda d: d.get("scheduled_for") or "")
    return queue[0] if queue else None


def generate_ad_brief(deal, channel_link=""):
    """Reusable advertisement-video script brief for one queued deal."""
    pct = discount_percent(deal.get("price"), deal.get("mrp")) \
        or int(deal.get("percent_off") or 0)
    if deal.get("price"):
        price_line = _money(deal["price"])
        if deal.get("mrp") and pct:
            price_line += f" (MRP {_money(deal['mrp'])}, {pct}% OFF)"
    else:
        price_line = (deal.get("discount_text")
                      or (f"{pct}% OFF" if pct else "offer")
                      ) + " (exact price link lo check cheyandi)"
    as_of = deal.get("fetched_at") or deal.get("created_at") or "ippudu"
    link = channel_link.strip() or "[Telegram channel link ikkada pettandi]"
    return "\n".join([
        "🎬 AD VIDEO BRIEF — Telegram deals funnel",
        f"Product: {deal['title']}",
        f"Price: {price_line}  (price check time: {as_of}; video pette mundu malli check cheyandi)",
        f"Buy link (Telegram post lo): {deal['url']}",
        "",
        "Script (15-30 seconds, Telugu):",
        f"0-3s HOOK: \"Guruvu garu, {deal['title']} intha takkuva price ki chusara?\"",
        "3-12s USE DEMO: Product em pani chestundo real ga chupinchandi "
        "(chethilo pattukuni use chesi chupinchandi, fake demo vaddu).",
        f"12-20s PRICE: \"Ippudu {price_line} matrame. Offer eppudaina marochu, "
        "konemundu price check cheyandi.\"",
        f"20-30s CTA: \"Full deal link mana Telegram channel lo undi. "
        f"Bio lo link undi, join ayyi roju best deals chudandi: {link}\"",
        "",
        "Caption/disclosure (pakka pettandi):",
        "#ad — Ee video lo product link affiliate link undochu. "
        "Meeru konnapudu naaku chinna commission ravochu, meeku extra cost undadu.",
        "Rules: Fake MRP/discount cheppakandi. Expire ayina offer video cheyyakandi. "
        "Price marithe video delete/update cheyandi.",
    ])


# --------------------------------------------------------------------------
# Telegram Bot API client (urllib; injectable opener for tests)
# --------------------------------------------------------------------------
class TelegramError(Exception):
    pass


class TelegramAPI:
    def __init__(self, token, opener=None, timeout=35):
        self._token = token
        self._opener = opener or urllib.request.urlopen
        self._timeout = timeout

    def call(self, method, params=None):
        url = f"https://api.telegram.org/bot{self._token}/{method}"
        data = json.dumps(params or {}).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}
        )
        try:
            with self._opener(req, timeout=self._timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # Never log the URL: it contains the token.
            detail = ""
            try:
                detail = json.loads(exc.read().decode("utf-8")).get("description", "")
            except Exception:
                pass
            raise TelegramError(f"Telegram {method} HTTP {exc.code}: {detail}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TelegramError(f"Telegram {method} network error: {type(exc).__name__}")
        except json.JSONDecodeError:
            raise TelegramError(f"Telegram {method}: invalid JSON response")
        if not payload.get("ok"):
            raise TelegramError(
                f"Telegram {method} failed: {payload.get('description', 'unknown error')}"
            )
        return payload.get("result")

    def send_message(self, chat_id, text, reply_markup=None):
        params = {
            "chat_id": chat_id,
            "text": text[:4096],
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        }
        if reply_markup:
            params["reply_markup"] = reply_markup
        return self.call("sendMessage", params)

    def send_photo(self, chat_id, photo_url, caption, reply_markup=None):
        params = {
            "chat_id": chat_id,
            "photo": photo_url,
            "caption": caption[:1024],
            "parse_mode": "HTML",
        }
        if reply_markup:
            params["reply_markup"] = reply_markup
        return self.call("sendPhoto", params)

    def approve_join_request(self, chat_id, user_id):
        return self.call(
            "approveChatJoinRequest", {"chat_id": chat_id, "user_id": user_id}
        )

    def get_updates(self, offset, timeout):
        return self.call(
            "getUpdates",
            {
                "offset": offset,
                "timeout": timeout,
                "allowed_updates": ["message", "chat_join_request"],
            },
        )


# --------------------------------------------------------------------------
# Posting
# --------------------------------------------------------------------------
def validate_postable_deal(deal):
    """Relaxed Telegram gate (26 Dec): priced or coupon/offer deals post.

    Still blocked: no title, non-https/affiliate link missing, proven
    out-of-stock, non-positive price, and a no-price deal with no
    discount/offer info at all (nothing to earn from / say).
    Stock unknown is allowed; format_deal labels check-price.
    Video/Reel gate in video/main.py stays exact-price only.
    """
    problems = []
    if not str(deal.get("title") or "").strip():
        problems.append("title ledhu")
    price = deal.get("price")
    if price is not None and (not isinstance(price, (int, float))
                              or isinstance(price, bool) or price <= 0):
        problems.append("price tappu")
    if price is None:
        problems.append("exact price ledu (specific product deal kaadhu)")
    if not allowed_merchant(deal):
        problems.append("allowed site kaadhu (Flipkart/Amazon/Meesho/Myntra/Ajio matrame)")
    if deal.get("destination_url") and destination_quality(deal) != "product":
        problems.append("specific product page kaadhu")
    if deal.get("in_stock") is False:
        problems.append("out of stock")
    if not str(deal.get("url") or "").startswith("https://"):
        problems.append("affiliate buy link ledhu")
    return problems


# Back-compat name for existing callers/tests.
validate_exact_deal = validate_postable_deal


def post_deal(api, config, deal):
    problems = validate_postable_deal(deal)
    if problems:
        raise ValueError("Telegram post aapesanu: " + "; ".join(problems))
    # Groq ayina template ayina validated full format matrame;
    # plain link / message_text raw post avvadhu.
    text = format_deal_message(config, deal)
    musts = [deal["title"], deal["url"], "#ad"]
    if deal.get("price"):
        musts.append(_money(deal["price"]))
    for must in musts:
        if html.escape(str(must)) not in text and str(must) not in text:
            text = format_deal({k: v for k, v in deal.items()
                                if k != "message_text"}, config.disclosure)
            break
    image_url = str(deal.get("image_url") or "")
    # Favicon/.ico/.svg "image" Telegram sendPhoto reject chestundi; alaanti
    # deal queue head lo nilichipoyi tarvatha deals anni block chestundi
    # (2027-01-02 deal #40 Pantaloons favicon.ico). Photo kaani image ayithe
    # direct ga text post; photo fail ayina kuda ade validated text tho
    # fallback — affiliate link + #ad rendu untayi, plain link kaadhu.
    photo_ok = image_url and not re.search(
        r"(favicon|\.ico|\.svg)(\?|$)", image_url, re.I)
    if photo_ok and len(text) <= 1024:
        try:
            api.send_photo(config.channel_id, image_url, text,
                           buy_keyboard(deal))
            return
        except TelegramError as exc:
            log.warning("sendPhoto fail (%s) — text fallback post chestunnanu",
                        exc)
    api.send_message(config.channel_id, text, buy_keyboard(deal))


SUPPORT_PROMO_INTERVAL_DAYS = 3
SUPPORT_PROMO_MIN_DEAL_POSTS = 3
SUPPORT_PROMO_TEXT = (
    "🙏 <b>Please support cheyyandi!</b>\n\n"
    "Meeku ee deals nachithe, <b>@JKDealsTelugu</b> follow chesi "
    "mee friends ki kuda share cheyyandi.\n"
    "Roju best deals kosam channel ni follow avvadam marchipokandi! ❤️"
)

def support_promo_due(state, now, deals_posted_this_run=0):
    """Occasional promo: max once/3 days, only amid real deal posting."""
    if deals_posted_this_run < 1:
        return False
    if len(state.get("posted_deals", [])) < SUPPORT_PROMO_MIN_DEAL_POSTS:
        return False
    last = state.get("last_support_promo_at")
    if not last:
        return True
    try:
        last_at = datetime.fromisoformat(last)
    except (TypeError, ValueError):
        return True
    return now - last_at >= timedelta(days=SUPPORT_PROMO_INTERVAL_DAYS)

def maybe_post_support_promo(api, config, store, now, deals_posted_this_run=0):
    if not support_promo_due(store.state, now, deals_posted_this_run):
        return False
    api.send_message(config.channel_id, SUPPORT_PROMO_TEXT)
    store.state["last_support_promo_at"] = now.isoformat()
    store.save()
    log.info("Support/follow promo post ayyindi (3-day cap).")
    return True


def record_dropped_deal(state, deal, reason, now):
    """Dropped deal silent ga povaddu: state lo reason tho record."""
    dropped = state.setdefault("dropped_deals", [])
    dropped.append({
        "id": deal.get("id"), "title": deal.get("title"),
        "url": deal.get("url"), "reason": reason,
        "dropped_at": now.isoformat(),
    })
    state["dropped_deals"] = dropped[-50:]
    log.error("Deal DROP ayyindi (%s): #%s %s",
              reason, deal.get("id"), deal.get("title"))


def _promote_reserve(store, candidates, tried, now):
    """Due deal drop ayithe earliest future queued deal ni ee slot ki
    promote cheyyi (reserve swap), lekapothe slot empty ga pothundi."""
    queue = sorted(store.state.get("queue", []),
                   key=lambda d: d.get("scheduled_for") or "9999")
    for nxt in queue:
        if nxt["id"] not in tried and nxt not in candidates:
            nxt["scheduled_for"] = now.isoformat()
            candidates.append(nxt)
            store.save()
            log.info("Reserve deal #%s ee slot ki promote ayyindi: %s",
                     nxt["id"], nxt.get("title"))
            return nxt
    log.error("Reserve deal ledu — ee slot lo post avvaledu, "
              "queue empty. Fetch stage counts chudandi.")
    return None


def post_due_deals(api, config, store, now=None):
    """Post all due deals. Returns list of posted deal ids.

    Due deal recheck fail ayithe ade slot ki next queued reserve deal
    promote avuthundi (slot waste avvadhu); drop ayina deal reason tho
    state.dropped_deals lo record avuthundi, silent ga podu.
    """
    now = now or datetime.now(IST)
    expired = prune_expired(store.state, now)
    if expired:
        for deal in expired:
            record_dropped_deal(store.state, deal, "expired", now)
        store.save()
    # Slot gaps compact + missed slot ki max 1 catch-up (immediate).
    if reschedule_queue(store.state, config.post_times, now):
        store.save()
    posted = []
    candidates = list(select_due(store.state, now))
    target = len(candidates)
    tried = set()
    while candidates and len(posted) < target:
        deal = candidates.pop(0)
        if deal["id"] in tried:
            continue
        tried.add(deal["id"])
        # Automated deal ayithe post mundu destination malli verify:
        # price/stock marithe post cheyyamu, next reserve deal ki vellali.
        if deal.get("destination_url"):
            status, enriched = deal_verify.verify_candidate(deal)
            if status == "out_of_stock":
                record_dropped_deal(store.state, deal,
                                    f"recheck:{status}", now)
                remove_deal(store.state, deal["id"]); store.save()
                _promote_reserve(store, candidates, tried, now)
                continue
            if status != "verified":
                # Price at search time stands (owner rule); recheck
                # offer/unverified (site bot-block) does not drop a
                # priced allowed specific-product deal.
                if not (deal.get("price") and allowed_merchant(deal)
                        and destination_quality(deal) == "product"):
                    record_dropped_deal(store.state, deal,
                                        f"recheck:{status}", now)
                    remove_deal(store.state, deal["id"]); store.save()
                    _promote_reserve(store, candidates, tried, now)
                    continue
                enriched = dict(deal)
            # Relaxed recheck may strip an unproven price -> offer post.
            for k in ("price", "mrp", "image_url", "in_stock",
                      "offer_only", "stock_unknown"):
                if k in enriched:
                    deal[k] = enriched[k]
            if deal.get("price") is None:
                deal["mrp"] = None
            elif deal.get("mrp") is not None and deal["mrp"] <= deal["price"]:
                deal["mrp"] = None
            deal.pop("message_text", None)
        # Plain allowed product link ayithe automation ye Cuelinks tho
        # affiliate link ga convert chestundi; convert avvakapothe post ledu.
        if deal.get("destination_url") and deal.get("url") == deal.get("destination_url"):
            try:
                converted = cuelinks_convert(config, deal["destination_url"]) if config.cuelinks_configured else None
            except ValueError:
                converted = None
            if not converted:
                record_dropped_deal(store.state, deal, "affiliate_convert_failed", now)
                remove_deal(store.state, deal["id"]); store.save()
                _promote_reserve(store, candidates, tried, now)
                continue
            deal["url"] = converted["url"]
            store.save()
        problems = validate_postable_deal(deal)
        if problems:
            record_dropped_deal(store.state, deal,
                                "not_postable:" + "; ".join(problems), now)
            remove_deal(store.state, deal["id"]); store.save()
            _promote_reserve(store, candidates, tried, now)
            continue
        try:
            post_deal(api, config, deal)
        except TelegramError as exc:
            # Keep it queued for the next run; stop so order is preserved.
            # Silent green vaddu: run_post_due ee error ni exit 1 ga
            # surface chestundi, workflow alert step red chestundi.
            log.error("Deal %s post avvaledu: %s", deal["id"], exc)
            store.state["last_post_error"] = {
                "deal_id": deal["id"], "error": str(exc),
                "at": now.isoformat(),
            }
            store.save()
            break
        remove_deal(store.state, deal["id"])
        store.state["posted_urls"].append(deal["url"])
        # Per-product Reel/Short kosam exact posted deal copy (video job
        # ide data vaduthundi, vere product data kalapadhu).
        record = dict(deal)
        record["telegram_posted_at"] = now.isoformat()
        store.state.setdefault("posted_deals", []).append(record)
        store.state["posted_deals"] = store.state["posted_deals"][-50:]
        posted.append(deal["id"])
        log.info("Deal %s post ayyindi: %s", deal["id"], deal["title"])
        store.save()
    try:
        maybe_post_support_promo(api, config, store, now, len(posted))
    except TelegramError as exc:
        log.warning("Support promo post avvaledu: %s", exc)
    return posted


# --------------------------------------------------------------------------
# Join requests (auto-approve)
# --------------------------------------------------------------------------
def _channel_matches(config_channel, chat):
    if not config_channel:
        return True
    if str(chat.get("id")) == str(config_channel):
        return True
    username = (chat.get("username") or "").lower()
    return bool(username) and config_channel.lstrip("@").lower() == username


def handle_join_request(api, config, update):
    """Approve a join request for our channel. Returns True if approved."""
    req = update.get("chat_join_request") or {}
    chat = req.get("chat") or {}
    user = req.get("from") or {}
    if not config.auto_approve:
        log.info("Auto-approve OFF; join request approve cheyyaledu.")
        return False
    if not _channel_matches(config.channel_id, chat):
        log.warning("Vere chat join request ignore chesanu (chat id %s).", chat.get("id"))
        return False
    # Welcome DM first: user_chat_id is usable while the request is pending.
    if config.welcome_text and req.get("user_chat_id"):
        try:
            api.send_message(req["user_chat_id"], html.escape(config.welcome_text))
        except TelegramError as exc:
            log.warning("Welcome message vellaledu: %s", exc)
    api.approve_join_request(chat["id"], user["id"])
    log.info("Join request approve ayyindi: user %s", user.get("id"))
    return True


# --------------------------------------------------------------------------
# Owner commands
# --------------------------------------------------------------------------
HELP_TEXT = (
    "🛍️ <b>Shopping Deals Bot</b>\n\n"
    "Owner commands:\n"
    "/add Title | price | MRP leda - | buy URL | image URL leda - | note\n"
    "/queue — queue lo unna deals\n"
    "/preview ID — deal ela kanipistundo chudandi\n"
    "/postnow ID — ippude post cheyandi\n"
    "/remove ID — queue nundi teeseyandi\n"
    "/pause — auto-posting aapandi\n"
    "/resume — auto-posting malli start cheyandi\n"
    "/status — bot status\n"
    "/fetch — affiliate sources nundi automatic ga deals search chesi queue cheyandi\n"
    "/adbrief [ID] — ad video script brief (ID ivvakapothe next deal)"
)
OWNER_COMMANDS = {"/add", "/queue", "/preview", "/postnow", "/remove",
                  "/pause", "/resume", "/status", "/fetch", "/adbrief"}


def is_owner(config, user_id):
    return bool(config.owner_id) and int(user_id or 0) == config.owner_id


def _deal_id_arg(text):
    parts = text.split()
    if len(parts) != 2:
        raise ValueError("Deal ID ivvandi, example: /preview 3")
    try:
        return int(parts[1])
    except ValueError:
        raise ValueError("Deal ID number ga undali.")


def handle_message(api, config, store, update, now=None, opener=None):
    """Handle one message update. Returns a short action string (for tests/logs)."""
    now = now or datetime.now(IST)
    msg = update.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    user_id = (msg.get("from") or {}).get("id")
    text = (msg.get("text") or "").strip()
    if not chat_id or not text.startswith("/"):
        return "ignored"
    command = text.split()[0].split("@")[0].lower()

    if command in ("/start", "/help"):
        api.send_message(chat_id, HELP_TEXT if is_owner(config, user_id)
                         else "🛍️ Shopping deals kosam mana channel join avandi!")
        return "help"

    if command not in OWNER_COMMANDS:
        return "ignored"
    if not is_owner(config, user_id):
        api.send_message(chat_id, "⛔ Ee command owner matrame use cheyyagalaru.")
        log.warning("Unauthorized command %s from user %s", command, user_id)
        return "unauthorized"

    try:
        if command == "/add":
            parsed, affiliate_warnings = prepare_affiliate_deal(
                parse_add_command(text),
                amazon_tag=config.amazon_associate_tag,
                flipkart_id=config.flipkart_affiliate_id,
                now=now,
            )
            deal = add_deal(store.state, parsed, config.post_times, now)
            store.save()
            when = datetime.fromisoformat(deal["scheduled_for"])
            api.send_message(
                chat_id,
                f"✅ Deal #{deal['id']} queue lo pettanu.\n"
                f"🕐 Post time: {when:%d %b %Y, %I:%M %p} IST\n"
                f"/preview {deal['id']} tho chudandi, /postnow {deal['id']} tho ippude post cheyandi."
                + "".join(f"\n⚠️ {html.escape(w)}" for w in affiliate_warnings),
            )
            return "added"
        if command == "/queue":
            queue = store.state["queue"]
            if not queue:
                api.send_message(chat_id, "Queue empty undi. /add tho deal pettandi.")
            else:
                lines = ["📋 <b>Queue</b>"]
                for d in queue:
                    when = datetime.fromisoformat(d["scheduled_for"])
                    lines.append(
                        f"#{d['id']} — {html.escape(d['title'])} — {_money(d['price'])}"
                        f" — {when:%d %b %I:%M %p} IST"
                    )
                api.send_message(chat_id, "\n".join(lines))
            return "queue"
        if command == "/preview":
            deal = find_deal(store.state, _deal_id_arg(text))
            if deal is None:
                api.send_message(chat_id, "Aa ID tho deal queue lo ledu.")
                return "not-found"
            text_out = format_deal(deal, config.disclosure)
            if deal.get("image_url"):
                api.send_photo(chat_id, deal["image_url"], text_out, buy_keyboard(deal))
            else:
                api.send_message(chat_id, text_out, buy_keyboard(deal))
            return "preview"
        if command == "/postnow":
            deal = find_deal(store.state, _deal_id_arg(text))
            if deal is None:
                api.send_message(chat_id, "Aa ID tho deal queue lo ledu.")
                return "not-found"
            post_deal(api, config, deal)
            remove_deal(store.state, deal["id"])
            store.state["posted_urls"].append(deal["url"])
            store.save()
            api.send_message(chat_id, f"✅ Deal #{deal['id']} channel lo post ayyindi.")
            return "posted"
        if command == "/remove":
            deal = remove_deal(store.state, _deal_id_arg(text))
            if deal is None:
                api.send_message(chat_id, "Aa ID tho deal queue lo ledu.")
                return "not-found"
            store.save()
            api.send_message(chat_id, f"🗑️ Deal #{deal['id']} queue nundi teesesanu.")
            return "removed"
        if command == "/pause":
            store.state["paused"] = True
            store.save()
            api.send_message(chat_id, "⏸️ Auto-posting pause chesanu. /resume tho malli start cheyandi.")
            return "paused"
        if command == "/resume":
            store.state["paused"] = False
            store.save()
            api.send_message(chat_id, "▶️ Auto-posting resume chesanu.")
            return "resumed"
        if command == "/status":
            times = ", ".join(f"{h:02d}:{m:02d}" for h, m in config.post_times)
            api.send_message(
                chat_id,
                f"📊 <b>Status</b>\n"
                f"Queue: {len(store.state['queue'])} deals\n"
                f"Post ayinavi: {len(store.state['posted_urls'])}\n"
                f"Auto-posting: {'PAUSED' if store.state['paused'] else 'ON'}\n"
                f"Auto-approve: {'ON' if config.auto_approve else 'OFF'}\n"
                f"Post times (IST): {times}\n"
                f"Auto-search: {'ON' if config.fetch_configured else 'OFF (credentials ledu)'}"
                f" (Cuelinks: {'ON' if config.cuelinks_configured else 'OFF'}, "
                f"Groq: {'ON' if config.groq_configured else 'template'})"
                + (" | Max price: no cap" if not config.max_price_inr
                   else f" | Max price: {_money(config.max_price_inr)}"),
            )
            return "status"
        if command == "/fetch":
            report = fetch_deals(config, store, opener=opener, now=now)
            api.send_message(chat_id, format_fetch_report(report))
            return "fetched"
        if command == "/adbrief":
            parts = text.split()
            if len(parts) == 2:
                deal = find_deal(store.state, _deal_id_arg(text))
            else:
                deal = next_queued_deal(store.state)
            if deal is None:
                api.send_message(chat_id, "Queue empty undi. Mundu /add leda /fetch tho deal pettandi.")
                return "not-found"
            api.send_message(
                chat_id,
                html.escape(generate_ad_brief(deal, config.telegram_channel_link)),
            )
            return "adbrief"
    except ValueError as exc:
        api.send_message(chat_id, f"⚠️ {html.escape(str(exc))}")
        return "error"
    except TelegramError as exc:
        log.error("Command %s fail ayyindi: %s", command, exc)
        api.send_message(chat_id, "⚠️ Telegram error vachindi. Channel admin permission check cheyandi.")
        return "error"
    return "ignored"


def handle_update(api, config, store, update, now=None):
    if "chat_join_request" in update:
        try:
            return "approved" if handle_join_request(api, config, update) else "skipped"
        except TelegramError as exc:
            log.error("Join request approve avvaledu: %s", exc)
            return "error"
    return handle_message(api, config, store, update, now=now)


# --------------------------------------------------------------------------
# Run modes
# --------------------------------------------------------------------------
def run_poll(api, config, store):
    """24/7 mode: commands + auto-approve + scheduled posting."""
    config.require("bot_token", "owner_id", "channel_id")
    log.info("Polling start ayyindi. Channel: %s", config.channel_id)
    offset = 0
    last_fetch = None
    while True:
        try:
            if config.fetch_configured and config.fetch_interval_hours > 0:
                now = datetime.now(IST)
                if last_fetch is None or (
                    now - last_fetch
                ).total_seconds() >= config.fetch_interval_hours * 3600:
                    last_fetch = now
                    try:
                        report = fetch_deals(config, store, now=now)
                        log.info(
                            "Auto-fetch: seen=%s queued=%s duplicates=%s filtered=%s",
                            report["seen"], report["queued"],
                            report["duplicates"], report["filtered"],
                        )
                    except ValueError as exc:
                        log.warning("Auto-fetch avvaledu: %s", exc)
            post_due_deals(api, config, store)
            updates = api.get_updates(offset, config.poll_timeout)
            for update in updates or []:
                offset = max(offset, int(update.get("update_id", 0)) + 1)
                handle_update(api, config, store, update)
        except TelegramError as exc:
            log.error("%s — 5 seconds lo retry chesthanu.", exc)
            time.sleep(5)
        except KeyboardInterrupt:
            log.info("Bot aapesanu.")
            return 0


def run_post_due(api, config, store):
    """One-shot mode for GitHub Actions / cron. No auto-approve here."""
    config.require("bot_token", "channel_id")
    store.state.pop("last_post_error", None)
    posted = post_due_deals(api, config, store)
    log.info("post-due complete: %s deal(s) post ayyayi.", len(posted))
    if store.state.get("last_post_error"):
        log.error("Telegram post fail ayyindi: %s",
                  store.state["last_post_error"])
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Telegram shopping-deals bot")
    sub = parser.add_subparsers(dest="mode")
    sub.add_parser("poll", help="24/7: commands + auto-approve + scheduled posts")
    sub.add_parser("post-due", help="One-shot: post due queued deals, then exit")
    add = sub.add_parser("add-deal", help="Add a deal to the queue file (no bot run)")
    add.add_argument("--title", required=True)
    add.add_argument("--price", required=True)
    add.add_argument("--mrp", default="-")
    add.add_argument("--url", required=True)
    add.add_argument("--image-url", default="-")
    add.add_argument("--note", default="")
    add.add_argument("--allow-plain", action="store_true",
                     help="Plain Amazon/Flipkart link (no affiliate tag) ayina queue cheyandi")
    sub.add_parser("check-config", help="Check env vars without printing secrets")
    purge = sub.add_parser(
        "purge-queue",
        help="Queue lo unna non-shopping deals (software/hosting/"
             "subscription...) teeseyandi")
    purge.add_argument("--dry-run", action="store_true",
                       help="Teeseyakunda yevi pothayo matrame chupinchandi")
    fetch = sub.add_parser(
        "fetch-deals",
        help="Search affiliate sources (Flipkart API / network feeds) and queue deals",
    )
    fetch.add_argument("--dry-run", action="store_true",
                       help="Print candidates only; queue/post cheyyadu")
    fetch.add_argument("--limit", type=int, default=None,
                       help="Max deals queue cheyyali (default FETCH_MAX_QUEUE)")
    cuelinks = sub.add_parser(
        "fetch-cuelinks",
        help="Cuelinks offers search chesi affiliated deals queue cheyandi",
    )
    cuelinks.add_argument("--dry-run", action="store_true",
                          help="Print candidates only; queue/post cheyyadu")
    cuelinks.add_argument("--limit", type=int, default=None,
                          help="Max deals queue cheyyali (default FETCH_MAX_QUEUE)")
    video = sub.add_parser(
        "video-deals",
        help="Prathi posted product ki separate Reel+Short (video module)")
    video.add_argument("--dry-run", action="store_true",
                       help="Videos matrame, IG/YT post cheyyadhu")
    video.add_argument("--limit", type=int, default=1)
    brief = sub.add_parser("ad-brief", help="Print ad-video script brief for a queued deal")
    brief.add_argument("--id", type=int, default=None,
                       help="Deal ID (ivvakapothe next queued deal)")
    args = parser.parse_args(argv)
    mode = args.mode or "poll"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        config = Config.from_env()
        store = StateStore(config.state_file)
        if mode == "check-config":
            config.require("bot_token", "owner_id", "channel_id")
            print("Config OK. Token set undi (print cheyyanu).")
            print(f"Channel: {config.channel_id}")
            print("Post times IST:", ", ".join(f"{h:02d}:{m:02d}" for h, m in config.post_times))
            print(f"Queue lo {len(store.state['queue'])} deal(s) unnayi.")
            print("Cuelinks API:", "set undi" if config.cuelinks_configured else "ledu")
            print("Groq AI formatter:", "set undi" if config.groq_configured else "ledu (template format)")
            print("Flipkart Affiliate API:", "set undi" if config.flipkart_configured else "ledu")
            print(f"Affiliate feed URLs: {len(config.deal_feed_urls)}")
            cap = "no cap" if not config.max_price_inr else _money(config.max_price_inr)
            print(f"Max price: {cap} | Keywords: {', '.join(config.flipkart_keywords)}")
            return 0
        if mode == "purge-queue":
            slots_before = {d.get("id"): d.get("scheduled_for")
                            for d in store.state["queue"]}
            removed = purge_queue(store.state, dry_run=args.dry_run,
                                  post_times=config.post_times,
                                  now=datetime.now(IST))
            for deal in removed:
                print(f"{'Teesesthanu' if args.dry_run else 'Teesesanu'}: "
                      f"#{deal.get('id', '?')} {deal.get('title', '')} "
                      f"({non_shopping_match(deal)})")
            rescheduled = any(
                slots_before.get(d.get("id")) != d.get("scheduled_for")
                for d in store.state["queue"])
            if (removed or rescheduled) and not args.dry_run:
                store.save()
            print(f"Purge complete: {len(removed)} non-shopping deal(s) "
                  f"{'dorikayi (dry-run)' if args.dry_run else 'teeseyabaddayi'}; "
                  f"queue lo {len(store.state['queue'])} unnayi.")
            return 0
        if mode == "fetch-cuelinks":
            report = fetch_cuelinks_deals(
                config, store, dry_run=args.dry_run, limit=args.limit)
            print(re.sub(r"</?[a-z]+>", "", format_fetch_report(report)))
            return 0
        if mode == "fetch-deals":
            report = fetch_deals(config, store, dry_run=args.dry_run, limit=args.limit)
            # Plain text for terminal: strip Telegram HTML tags.
            print(re.sub(r"</?[a-z]+>", "", format_fetch_report(report)))
            return 0
        if mode == "video-deals":
            from video.main import run as run_video
            return run_video(dry_run=args.dry_run, limit=args.limit,
                             state_file=str(config.state_file))
        if mode == "ad-brief":
            deal = (find_deal(store.state, args.id) if args.id is not None
                    else next_queued_deal(store.state))
            if deal is None:
                print("Error: Queue lo deal ledu. Mundu add-deal leda fetch-deals run cheyandi.",
                      file=sys.stderr)
                return 2
            print(generate_ad_brief(deal, config.telegram_channel_link))
            return 0
        if mode == "add-deal":
            deal = validate_deal(args.title, args.price, args.mrp, args.url, args.image_url)
            deal["note"] = args.note.strip()
            deal, affiliate_warnings = prepare_affiliate_deal(
                deal,
                amazon_tag=config.amazon_associate_tag,
                flipkart_id=config.flipkart_affiliate_id,
                allow_plain=args.allow_plain,
            )
            for warning in affiliate_warnings:
                print(f"Warning: {warning}")
            stored = add_deal(store.state, deal, config.post_times, datetime.now(IST))
            store.save()
            print(f"Deal #{stored['id']} queue lo pettanu. Post time: {stored['scheduled_for']}")
            return 0
        api = TelegramAPI(config.bot_token)
        if mode == "post-due":
            return run_post_due(api, config, store)
        return run_poll(api, config, store)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
