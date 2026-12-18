"""Cuelinks + Groq tests: mocked HTTP, no network, no real keys."""
import json
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bot
from bot import IST

NOW = datetime(2026, 12, 19, 8, 0, tzinfo=IST)
TIMES = bot.parse_post_times("09:00,12:00,15:00,18:00,21:00")


class FakeResponse:
    def __init__(self, body):
        self._body = body if isinstance(body, bytes) else body.encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    """Routes by URL substring; records requests. Value may be callable."""

    def __init__(self, routes):
        self.routes = routes
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        for needle, body in self.routes.items():
            if needle in req.full_url:
                if callable(body):
                    body = body(req)
                return FakeResponse(body)
        raise AssertionError(f"Unexpected URL in test: {req.full_url}")


def make_config(**over):
    cfg = bot.Config(
        bot_token="test-token",
        owner_id=111,
        channel_id="-1001234567890",
        post_times=TIMES,
        disclosure="Affiliate note.",
        cuelinks_api_key="test-cuelinks-key",
        groq_api_key="test-groq-key",
    )
    for key, value in over.items():
        setattr(cfg, key, value)
    return cfg


def make_store():
    store = bot.StateStore.__new__(bot.StateStore)
    store.path = Path("/tmp/unused-state.json")
    store.state = bot.empty_state()
    store.save = lambda: None
    return store


OFFERS_PAYLOAD = {
    "data": [
        {
            "id": 1, "title": "Bluetooth Speaker 10W", "status": "live",
            "description": "Portable speaker", "campaign_name": "Flipkart",
            "categories": [{"id": 5, "name": "Music"}],
            "tracking_url": "https://clnk.in/?cid=1&url=https%3A%2F%2Fwww.flipkart.com%2Fspeaker%2Fp%2Fitm1",
            "end_date": "2026-12-31",
            "original_price": 999.0, "discount_price": 320.0, "percent_off": 68.0,
        },
        {
            "id": 2, "title": "Screwdriver Tool Kit", "status": "live",
            "description": "32-in-1 kit", "campaign_name": "Amazon",
            "categories": [{"id": 7, "name": "Tools"}],
            "tracking_url": "https://clnk.in/?cid=1&url=https%3A%2F%2Fwww.amazon.in%2Fdp%2FTOOL1",
            "end_date": "2026-12-31",
            "original_price": 599.0, "discount_price": 249.0, "percent_off": 58.0,
        },
        {  # no price -> dropped, never guess a price
            "id": 3, "title": "10% Off Sitewide", "status": "live",
            "campaign_name": "Myntra", "categories": [{"id": 9, "name": "Fashion"}],
            "tracking_url": "https://clnk.in/?cid=1&url=https%3A%2F%2Fwww.myntra.com%2F",
            "end_date": "2026-12-31",
            "original_price": None, "discount_price": None, "percent_off": 10.0,
        },
        {  # no genuine discount -> dropped
            "id": 4, "title": "Plain Mug", "status": "live",
            "campaign_name": "Flipkart", "categories": [{"id": 3, "name": "Home"}],
            "tracking_url": "https://clnk.in/?cid=1&url=https%3A%2F%2Fwww.flipkart.com%2Fmug%2Fp%2Fitm4",
            "end_date": "2026-12-31",
            "original_price": 199.0, "discount_price": 199.0, "percent_off": 0.0,
        },
        {  # out of stock -> candidate flagged, filtered later
            "id": 5, "title": "Sold Out Headphones", "status": "live",
            "campaign_name": "Flipkart", "categories": [{"id": 5, "name": "Music"}],
            "tracking_url": "https://clnk.in/?cid=1&url=https%3A%2F%2Fwww.flipkart.com%2Fhp%2Fp%2Fitm5",
            "end_date": "2026-12-31", "stock_status": "out_of_stock",
            "original_price": 1499.0, "discount_price": 499.0, "percent_off": 67.0,
        },
    ],
    "meta": {"page": 1, "per_page": 100, "total": 5},
}


def convert_body(req):
    sent = json.loads(req.data.decode())
    assert sent["shorten"] is True
    if "amazon" in sent["url"]:
        return json.dumps({"data": {
            "affiliated": False, "short_url": None,
            "tracking_url": sent["url"], "campaign": None,
        }})
    return json.dumps({"data": {
        "affiliated": True, "short_url": "https://clnk.in/abc123",
        "tracking_url": "https://clnk.in/?cid=1&url=x",
        "campaign": {"id": 4821, "name": "Flipkart"},
    }})


GROQ_OK = json.dumps({"choices": [{"message": {"content": (
    "🚨 LOOT DEAL ALERT 🚨\n\n🔥 Bluetooth Speaker 10W 🔥\n"
    "✨ Room motham sound tho nindipothundi!\n\n💸 MRP: ₹999\n"
    "✅ Ivvala Price: ₹320 matrame! (68% OFF)\n🛒 Flipkart lo available\n\n"
    "👉 BUY NOW: {BUY_LINK}\n\n⏰ Price/stock change avuthayi — buy chese mundu check cheyandi!\n"
    "👥 Friends ki share cheyandi, vallu kuda save chestharu!\n"
    "#JKDealsTelugu #LootDeal #ad"
)}}]})

GROQ_INVENTED_PRICE = json.dumps({"choices": [{"message": {"content": (
    "🚨 LOOT DEAL ALERT 🚨\n🔥 Speaker 🔥\n✅ Ivvala Price: ₹199 matrame!\n"
    "👉 BUY NOW: {BUY_LINK}\n#JKDealsTelugu #LootDeal #ad"
)}}]})


class CuelinksParseTests(unittest.TestCase):
    def test_parse_offers_filters(self):
        cands = bot.parse_cuelinks_offers(OFFERS_PAYLOAD)
        titles = [c["title"] for c in cands]
        self.assertEqual(titles, ["Bluetooth Speaker 10W", "Screwdriver Tool Kit",
                                  "Sold Out Headphones"])
        speaker = cands[0]
        self.assertEqual(speaker["price"], 320.0)
        self.assertEqual(speaker["mrp"], 999.0)
        self.assertEqual(speaker["category"], "Music")
        self.assertEqual(speaker["url"], "https://www.flipkart.com/speaker/p/itm1")
        self.assertTrue(speaker["require_discount"])
        self.assertFalse(cands[2]["in_stock"])

    def test_parse_bad_shape(self):
        with self.assertRaises(ValueError):
            bot.parse_cuelinks_offers({"nope": []})


class CuelinksFetchTests(unittest.TestCase):
    def test_only_affiliated_queued(self):
        opener = FakeOpener({
            "/offers": json.dumps(OFFERS_PAYLOAD),
            "/links/convert": convert_body,
            "api.groq.com": GROQ_OK,
        })
        store = make_store()
        report = bot.fetch_cuelinks_deals(
            make_config(), store, opener=opener, now=NOW)
        # Speaker affiliated -> queued. Tool kit affiliated=false -> dropped.
        # Headphones out of stock -> filtered before queue.
        self.assertEqual(report["queued"], 1)
        deal = store.state["queue"][0]
        self.assertEqual(deal["title"], "Bluetooth Speaker 10W")
        self.assertEqual(deal["url"], "https://clnk.in/abc123")
        self.assertIn("LOOT DEAL ALERT", deal["message_text"])
        self.assertIn("https://clnk.in/abc123", deal["message_text"])
        self.assertIn("#ad", deal["message_text"])
        # Auth header sent, key never in URL
        offers_req = opener.requests[0]
        self.assertEqual(offers_req.headers.get("Authorization"),
                         "Token test-cuelinks-key")
        self.assertNotIn("test-cuelinks-key", offers_req.full_url)

    def test_dedupe_against_posted(self):
        opener = FakeOpener({
            "/offers": json.dumps(OFFERS_PAYLOAD),
            "/links/convert": convert_body,
        })
        store = make_store()
        store.state["posted_urls"] = ["https://clnk.in/abc123"]
        report = bot.fetch_cuelinks_deals(
            make_config(groq_api_key=""), store, opener=opener, now=NOW)
        self.assertEqual(report["queued"], 0)
        self.assertEqual(report["duplicates"], 1)

    def test_dry_run_queues_nothing(self):
        opener = FakeOpener({
            "/offers": json.dumps(OFFERS_PAYLOAD),
            "/links/convert": convert_body,
        })
        store = make_store()
        report = bot.fetch_cuelinks_deals(
            make_config(groq_api_key=""), store, opener=opener,
            now=NOW, dry_run=True)
        self.assertEqual(report["queued"], 0)
        self.assertEqual(len(report["selected"]), 1)
        self.assertEqual(store.state["queue"], [])

    def test_missing_key_clear_error(self):
        with self.assertRaises(ValueError) as ctx:
            bot.fetch_cuelinks_deals(
                make_config(cuelinks_api_key=""), make_store(), now=NOW)
        self.assertIn("CUELINKS_API_KEY", str(ctx.exception))


class GroqFormatTests(unittest.TestCase):
    DEAL = {"title": "Bluetooth Speaker 10W", "price": 320.0, "mrp": 999.0,
            "url": "https://clnk.in/abc123", "merchant": "Flipkart",
            "category": "Music", "note": ""}

    def test_groq_message_used(self):
        opener = FakeOpener({"api.groq.com": GROQ_OK})
        text = bot.format_deal_message(make_config(), dict(self.DEAL), opener=opener)
        self.assertIn("₹320", text)
        self.assertIn("https://clnk.in/abc123", text)
        self.assertNotIn("{BUY_LINK}", text)
        req = opener.requests[0]
        self.assertEqual(req.headers.get("Authorization"), "Bearer test-groq-key")
        sent = json.loads(req.data.decode())
        self.assertEqual(sent["model"], "openai/gpt-oss-120b")
        self.assertIn("NEVER invent", sent["messages"][0]["content"])

    def test_groq_invented_price_falls_back(self):
        opener = FakeOpener({"api.groq.com": GROQ_INVENTED_PRICE})
        text = bot.format_deal_message(make_config(), dict(self.DEAL), opener=opener)
        self.assertIn("₹320", text)          # template price, not invented ₹199
        self.assertNotIn("₹199", text)
        self.assertIn("LOOT DEAL ALERT", text)

    def test_no_groq_key_template(self):
        text = bot.format_deal_message(
            make_config(groq_api_key=""), dict(self.DEAL))
        self.assertIn("LOOT DEAL ALERT", text)
        self.assertIn("BUY NOW", text)
        self.assertIn("#JKDealsTelugu #LootDeal #ad", text)

    def test_groq_http_error_falls_back(self):
        def boom(req):
            raise AssertionError("should not be called as body")
        opener = FakeOpener({"api.groq.com": json.dumps({"error": "nope"})})
        text = bot.format_deal_message(make_config(), dict(self.DEAL), opener=opener)
        self.assertIn("₹320", text)


if __name__ == "__main__":
    unittest.main()


class Cuelinks403Tests(unittest.TestCase):
    def test_403_error_body_and_scope_hint_no_key(self):
        import io, urllib.error
        body = b'{"error": "This API key lacks the \'read:offers\' scope"}'
        exc = urllib.error.HTTPError("https://x", 403, "Forbidden", {},
                                     io.BytesIO(body))
        msg = str(bot._http_error("Cuelinks offers API", exc))
        self.assertIn("read:offers", msg)
        self.assertIn("403", msg)
        self.assertNotIn("test-cuelinks-key", msg)

    def test_key_clean_and_headers(self):
        self.assertEqual(bot._clean_api_key(' "Token abc123" '), "abc123")
        h = bot._cuelinks_headers(make_config())
        self.assertTrue(h["Authorization"].startswith("Token "))
        self.assertIn("Mozilla", h["User-Agent"])

    def test_channel_id_in_offers_and_convert(self):
        opener = FakeOpener({"/offers": json.dumps(OFFERS_PAYLOAD),
                             "/links/convert": convert_body})
        cfg = make_config(cuelinks_channel_id="343465")
        bot.fetch_cuelinks_candidates(cfg, opener=opener, now=NOW)
        offers_req = [r for r in opener.requests if "/offers" in r.full_url][0]
        self.assertIn("channel_id=343465", offers_req.full_url)
        conv = [r for r in opener.requests if "/links/convert" in r.full_url][0]
        self.assertEqual(json.loads(conv.data.decode())["channel_id"], 343465)
