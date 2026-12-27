"""V10: bare-$ JS must not read as USD; dropped due deal records reason
and promotes the reserve deal into the same slot."""
import os
import sys
from datetime import datetime
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import bot
import deal_verify


def test_bare_dollar_js_is_not_usd():
    html = "<script>$(function(){ $('.x').show(); });</script>" \
           "<p>₹24,490 INR</p><button>Add to Cart</button>"
    page = deal_verify.parse_destination(html)
    assert page["currency"] == "INR"
    assert page["in_stock"] is True


def test_real_usd_amount_still_blocked():
    html = "<p>Price $79.00</p>"
    assert deal_verify.parse_destination(html)["currency"] == "USD"


def _deal(i, when, title):
    return {"id": i, "title": title, "price": None, "mrp": None,
            "url": f"https://clnk.in/T{i}", "image_url": "",
            "destination_url": f"https://example.in/p{i}",
            "offer_only": True, "discount_text": "50% OFF",
            "percent_off": 50, "merchant": "Test", "note": "",
            "scheduled_for": when, "expires_at": "2026-12-31T00:00:00+05:30"}


def test_dropped_due_deal_promotes_reserve_and_records_reason(monkeypatch):
    now = datetime(2026, 12, 27, 6, 28, tzinfo=bot.IST)
    state = {"paused": False, "posted_urls": [], "posted_deals": [],
             "queue": [_deal(25, "2026-12-27T06:00:00+05:30", "Havells fridge"),
                       _deal(26, "2026-12-27T09:00:00+05:30", "Reserve deal")]}
    store = SimpleNamespace(state=state, save=lambda: None)
    config = SimpleNamespace(
        post_times=bot.parse_post_times("00:00,03:00,06:00,09:00,12:00"))

    def fake_verify(deal):
        if deal["id"] == 25:
            return "unverified", deal
        return "offer", dict(deal, offer_only=True, stock_unknown=True)

    monkeypatch.setattr(bot.deal_verify, "verify_candidate", fake_verify)
    monkeypatch.setattr(bot, "validate_postable_deal", lambda d: [])
    sent = []
    monkeypatch.setattr(bot, "post_deal",
                        lambda api, cfg, deal: sent.append(deal["id"]))
    monkeypatch.setattr(bot, "maybe_post_support_promo",
                        lambda *a, **k: None)

    posted = bot.post_due_deals(object(), config, store, now=now)
    assert posted == [26] and sent == [26]
    assert state["queue"] == []
    assert state["dropped_deals"][0]["id"] == 25
    assert state["dropped_deals"][0]["reason"] == "recheck:unverified"


def test_destination_quality():
    q = bot.destination_quality
    assert q({"destination_url": "https://www.uniqlo.com/in/en/"}) == "homepage"
    assert q({"destination_url": "https://www.nykaa.com/brands/plum/c/2131"}) == "generic"
    assert q({"destination_url": "https://havells.com/home-appliances/hc4055-curler.html"}) == "product"
