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
        {  # no price, percent undi -> offer-only candidate (fake price ledhu)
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
                                  "10% Off Sitewide", "Sold Out Headphones"])
        self.assertIsNone(cands[2]["price"])
        self.assertTrue(cands[2]["offer_only"])
        speaker = cands[0]
        self.assertEqual(speaker["price"], 320.0)
        self.assertEqual(speaker["mrp"], 999.0)
        self.assertEqual(speaker["category"], "Music")
        self.assertEqual(speaker["url"], "https://www.flipkart.com/speaker/p/itm1")
        self.assertTrue(speaker["require_discount"])
        self.assertFalse(cands[3]["in_stock"])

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
        # Speaker + offer-only rendu same converted link -> 2 duplicates
        self.assertEqual(report["duplicates"], 2)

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


COUPON_PAYLOAD = {
    "data": [
        {  # realistic Cuelinks coupon: no price/image at all
            "id": 11, "name": "Flat 40% OFF on Fashion", "status": "active",
            "description": "Min order Rs.999", "campaign": {"name": "Myntra"},
            "category": "Fashion", "coupon_code": "STYLE40",
            "destination_url": "https://www.myntra.com/fashion",
            "valid_till": "2026-12-31",
        },
        {  # variant fields, priced, percent only (no MRP)
            "id": 12, "offer_title": "Wireless Earbuds", "status": "live",
            "store": "Flipkart", "categories": ["Music"],
            "landing_url": "https://www.flipkart.com/earbuds/p/itm12",
            "sale_price": "₹899", "discount_percentage": 55,
            "thumbnail": "https://img.example/earbuds.jpg",
            "expiry": "2026-12-31",
        },
        {  # Rs-off text, no price
            "id": 13, "title": "Kitchen Sale", "status": "live",
            "merchant": "Amazon", "url": "https://www.amazon.in/kitchen",
            "discount_text": "Flat Rs.200 OFF above Rs.999",
            "end_date": "2026-12-31",
        },
        {  # no discount info at all -> dropped, counted
            "id": 14, "title": "New Collection", "status": "live",
            "campaign_name": "Ajio", "tracking_url": "https://www.ajio.com/",
            "end_date": "2026-12-31",
        },
        {  # expired status -> dropped, counted
            "id": 15, "title": "50% OFF Old", "status": "expired",
            "campaign_name": "Ajio", "tracking_url": "https://www.ajio.com/x",
            "end_date": "2026-12-31",
        },
    ],
    "meta": {"total": 5},
}


class CuelinksCouponTests(unittest.TestCase):
    def test_coupon_variants_and_stats(self):
        stats = {}
        cands = bot.parse_cuelinks_offers(COUPON_PAYLOAD, stats)
        self.assertEqual([c["title"] for c in cands],
                         ["Flat 40% OFF on Fashion", "Wireless Earbuds",
                          "Kitchen Sale"])
        self.assertEqual(stats["seen"], 5)
        self.assertEqual(stats["not_live"], 1)
        self.assertEqual(stats["no_discount"], 1)
        self.assertEqual(stats["no_price_offer"], 2)
        self.assertEqual(stats["with_price"], 1)
        coupon = cands[0]
        self.assertIsNone(coupon["price"])
        self.assertTrue(coupon["offer_only"])
        self.assertEqual(coupon["percent_off"], 40)
        self.assertEqual(coupon["discount_text"], "40% OFF")
        self.assertEqual(coupon["merchant"], "Myntra")
        self.assertIn("STYLE40", coupon["note"])
        earbuds = cands[1]
        self.assertEqual(earbuds["price"], 899.0)
        self.assertEqual(earbuds["percent_off"], 55)
        self.assertEqual(cands[2]["discount_text"], "₹200 OFF")

    def test_offer_only_queued_without_fake_price(self):
        opener = FakeOpener({
            "/offers": json.dumps(COUPON_PAYLOAD),
            "/links/convert": lambda req: json.dumps({"data": {
                "affiliated": True,
                "short_url": "https://clnk.in/" + str(
                    abs(hash(json.loads(req.data.decode())["url"])) % 99999),
                "campaign": {"name": "Myntra"}}}),
        })
        store = make_store()
        with self.assertLogs(bot.log, level="INFO") as logs:
            report = bot.fetch_cuelinks_deals(
                make_config(groq_api_key=""), store, opener=opener, now=NOW)
        # Earbuds 899: 499 lopu priced ledu kabatti 999 fallback.
        # Coupon offers fill remaining slots.
        self.assertEqual(report["queued"], 3)
        self.assertEqual(report["fallback_over_price"], 1)
        self.assertEqual(report["offer_only"], 2)
        titles = [d["title"] for d in store.state["queue"]]
        self.assertEqual(titles[0], "Wireless Earbuds")  # priced first
        coupon = [d for d in store.state["queue"]
                  if d["title"].startswith("Flat")][0]
        self.assertIsNone(coupon["price"])
        self.assertIn("40% OFF", coupon["message_text"])
        self.assertIn("offer chudandi", coupon["message_text"].lower())
        self.assertNotIn("Ivvala Price", coupon["message_text"])
        joined = "\n".join(logs.output)
        self.assertIn("Cuelinks offers stages: seen=5", joined)
        self.assertIn("no_price_offer=2", joined)
        self.assertIn("Deal filter stages:", joined)
        self.assertNotIn("test-cuelinks-key", joined)

    def test_no_fallback_when_under_499_exists(self):
        payload = {"data": [
            {"title": "Cheap Fan", "status": "live",
             "campaign_name": "Flipkart",
             "tracking_url": "https://www.flipkart.com/fan/p/1",
             "original_price": 599, "discount_price": 299,
             "end_date": "2026-12-31"},
            {"title": "Pricey Speaker", "status": "live",
             "campaign_name": "Flipkart",
             "tracking_url": "https://www.flipkart.com/sp/p/2",
             "original_price": 1999, "discount_price": 899,
             "end_date": "2026-12-31"},
        ]}
        opener = FakeOpener({
            "/offers": json.dumps(payload),
            "/links/convert": lambda req: json.dumps({"data": {
                "affiliated": True,
                "short_url": "https://clnk.in/" + (
                    "fan" if "fan" in json.loads(req.data.decode())["url"]
                    else "spk"),
                "campaign": {"name": "Flipkart"}}}),
        })
        store = make_store()
        report = bot.fetch_cuelinks_deals(
            make_config(groq_api_key=""), store, opener=opener, now=NOW)
        self.assertEqual(report["queued"], 1)
        self.assertEqual(report["fallback_over_price"], 0)
        self.assertEqual(report["over_price"], 1)
        self.assertEqual(store.state["queue"][0]["title"], "Cheap Fan")

    def test_broad_retry_when_filtered_search_empty(self):
        calls = []

        def offers(req):
            calls.append(req.full_url)
            if "offer_type=deal" in req.full_url:
                return json.dumps({"data": []})
            return json.dumps(COUPON_PAYLOAD)

        opener = FakeOpener({
            "/offers": offers,
            "/links/convert": lambda req: json.dumps({"data": {
                "affiliated": True, "short_url": "https://clnk.in/x1",
                "campaign": {"name": "Myntra"}}}),
        })
        cands = bot.fetch_cuelinks_candidates(
            make_config(), opener=opener, now=NOW)
        self.assertEqual(len(calls), 2)
        self.assertTrue(cands)

    def test_discount_text_parse(self):
        self.assertEqual(bot._parse_discount_text("Up to 70% off*"),
                         (70, "Up to 70% OFF"))
        self.assertEqual(bot._parse_discount_text("Flat ₹150 cashback"),
                         (0, "₹150 CASHBACK"))
        self.assertEqual(bot._parse_discount_text("New arrivals"), (0, ""))


NON_SHOPPING_PAYLOAD = {
    "data": [
        {  # real bad queue example 2026-12-19: subscription service
            "id": 21, "title": "Picwish Premium Subscription 50% OFF",
            "status": "live", "campaign_name": "Picwish",
            "categories": [{"name": "Software"}],
            "tracking_url": "https://www.picwish.com/pricing",
            "percent_off": 50, "end_date": "2026-12-31",
        },
        {  # real bad queue example 2026-12-19: hosting
            "id": 22, "title": "DreamHost Web Hosting 70% OFF",
            "status": "live", "campaign_name": "DreamHost",
            "categories": [{"name": "Shopping"}, {"name": "Hosting"}],
            "tracking_url": "https://www.dreamhost.com/hosting",
            "percent_off": 70, "end_date": "2026-12-31",
        },
        {
            "id": 23, "title": "Acoustic Guitar 40% OFF", "status": "live",
            "campaign_name": "Flipkart",
            "categories": [{"name": "Music"}, {"name": "Instruments"}],
            "tracking_url": "https://www.flipkart.com/guitar/p/itm23",
            "original_price": 4999, "discount_price": 2999,
            "end_date": "2026-12-31",
        },
        {
            "id": 24, "title": "Flat 30% OFF on Fashion", "status": "live",
            "campaign_name": "Myntra", "category": "Fashion",
            "tracking_url": "https://www.myntra.com/fashion",
            "percent_off": 30, "end_date": "2026-12-31",
        },
    ],
}


class ShoppingRelevanceTests(unittest.TestCase):
    def test_parse_blocks_picwish_and_dreamhost(self):
        stats = {}
        cands = bot.parse_cuelinks_offers(NON_SHOPPING_PAYLOAD, stats)
        self.assertEqual([c["title"] for c in cands],
                         ["Acoustic Guitar 40% OFF",
                          "Flat 30% OFF on Fashion"])
        self.assertEqual(stats["not_shopping"], 2)
        self.assertEqual(stats["kept"], 2)
        self.assertEqual(cands[0]["category"], "Music, Instruments")

    def test_blocklist_keywords_and_categories(self):
        for deal in (
            {"title": "NordVPN 60% OFF", "merchant": "NordVPN"},
            {"title": "Python Course 80% OFF", "category": "Education"},
            {"title": "Personal Loan Offer", "merchant": "Bank"},
            {"title": "Credit Card Cashback", "category": "Finance"},
            {"title": "Health Insurance Plan", "merchant": "Insurer"},
            {"title": "Mobile Recharge Offer", "category": "Recharge"},
            {"title": "Domain Registration Sale", "merchant": "Registrar"},
            {"title": "Antivirus Software Deal", "category": "Software"},
        ):
            self.assertTrue(bot.non_shopping_match(deal), deal)
            self.assertFalse(bot.is_shopping_relevant(deal), deal)
        # Word-boundary matching: shopping words block avvavu.
        self.assertTrue(bot.is_shopping_relevant(
            {"title": "Wireless Headphones", "merchant": "Flipkart",
             "category": "Music"}))
        self.assertTrue(bot.is_shopping_relevant(
            {"title": "Kitchen Tool Kit", "merchant": "Amazon",
             "category": "Home"}))

    def test_process_candidates_not_shopping_stage(self):
        state = bot.empty_state()
        cands = [
            {"title": "Picwish Subscription", "price": 299, "mrp": 999,
             "url": "https://clnk.in/picwish", "merchant": "Picwish",
             "category": "Software", "source": "cuelinks",
             "require_discount": True, "percent_off": 70},
            {"title": "Bluetooth Speaker", "price": 320, "mrp": 999,
             "url": "https://clnk.in/speaker", "merchant": "Flipkart",
             "category": "Music", "source": "cuelinks",
             "require_discount": True, "percent_off": 68},
        ]
        with self.assertLogs(bot.log, level="INFO") as logs:
            report = bot.process_candidates(state, cands, TIMES, NOW)
        self.assertEqual(report["not_shopping"], 1)
        self.assertEqual(report["queued"], 1)
        self.assertEqual(state["queue"][0]["title"], "Bluetooth Speaker")
        self.assertIn("not_shopping=1", "\n".join(logs.output))
        self.assertIn("not-shopping 1", bot.format_fetch_report(
            {**report, "sources": [], "selected": []}))

    def test_ranking_prefers_shopping(self):
        unknown = {"title": "Mystery Offer", "price": 199, "mrp": 999,
                   "merchant": "UnknownStore", "category": "",
                   "percent_off": 80}
        shopping = {"title": "Wireless Earbuds", "price": 299, "mrp": 999,
                    "merchant": "Flipkart", "category": "Music",
                    "percent_off": 70}
        ranked = bot.rank_candidates([unknown, shopping])
        self.assertEqual(ranked[0]["title"], "Wireless Earbuds")
        self.assertGreater(bot.shopping_score(shopping),
                           bot.shopping_score(unknown))

    def test_purge_queue_removes_only_blocklist(self):
        state = bot.empty_state()
        state["queue"] = [
            {"id": 1, "title": "Picwish Premium Subscription",
             "merchant": "Picwish", "category": "Software",
             "url": "https://clnk.in/a"},
            {"id": 2, "title": "DreamHost Hosting Plan",
             "merchant": "DreamHost", "category": "Hosting",
             "url": "https://clnk.in/b"},
            {"id": 3, "title": "Bluetooth Speaker",
             "merchant": "Flipkart", "category": "Music",
             "url": "https://clnk.in/c"},
            {"id": 4, "title": "Mystery Offer", "merchant": "UnknownStore",
             "category": "", "url": "https://clnk.in/d"},
        ]
        dry = bot.purge_queue(state, dry_run=True)
        self.assertEqual([d["id"] for d in dry], [1, 2])
        self.assertEqual(len(state["queue"]), 4)  # dry-run: no mutation
        removed = bot.purge_queue(state)
        self.assertEqual([d["id"] for d in removed], [1, 2])
        self.assertEqual([d["id"] for d in state["queue"]], [3, 4])

    def test_purge_queue_cli(self):
        import io, os, tempfile
        from contextlib import redirect_stdout
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            state = bot.empty_state()
            state["queue"] = [
                {"id": 1, "title": "DreamHost Web Hosting",
                 "merchant": "DreamHost", "url": "https://clnk.in/b"},
                {"id": 2, "title": "Screwdriver Tool Kit",
                 "merchant": "Amazon", "category": "Tools",
                 "url": "https://clnk.in/c"},
            ]
            path.write_text(json.dumps(state), encoding="utf-8")
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"STATE_FILE": str(path)}), \
                    redirect_stdout(out):
                self.assertEqual(bot.main(["purge-queue"]), 0)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([d["id"] for d in saved["queue"]], [2])
            self.assertIn("1 non-shopping", out.getvalue())
