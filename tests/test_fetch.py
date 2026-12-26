"""Fetch/affiliate/ad-brief tests: mocked HTTP, no network, no real secrets."""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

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
    """Maps URL substring -> body; records requests (headers included)."""

    def __init__(self, routes):
        self.routes = routes
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        for needle, body in self.routes.items():
            if needle in req.full_url:
                return FakeResponse(body)
        raise AssertionError(f"Unexpected URL in test: {req.full_url}")


def make_config(**over):
    cfg = bot.Config(
        bot_token="test-token-not-real",
        owner_id=111,
        channel_id="-1001234567890",
        post_times=TIMES,
        disclosure="Affiliate note.",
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


FLIPKART_PAYLOAD = {
    "products": [
        {"productBaseInfoV1": {
            "title": "Mini USB Fan",
            "productUrl": "https://www.flipkart.com/mini-fan/p/itm1",
            "imageUrls": {"200x200": "https://img.example.com/fan200.jpg",
                          "400x400": "https://img.example.com/fan400.jpg"},
            "maximumRetailPrice": {"amount": 999, "currency": "INR"},
            "flipkartSellingPrice": {"amount": 399, "currency": "INR"},
            "flipkartSpecialPrice": {"amount": 299, "currency": "INR"},
            "discountPercentage": 70,
            "inStock": True,
        }},
        {"productBaseInfoV1": {
            "title": "Expensive Gadget",
            "productUrl": "https://www.flipkart.com/exp/p/itm2",
            "maximumRetailPrice": {"amount": 1999},
            "flipkartSpecialPrice": {"amount": 899},
            "inStock": True,
        }},
        {"productBaseInfoV1": {
            "title": "Out Of Stock Holder",
            "productUrl": "https://www.flipkart.com/holder/p/itm3",
            "maximumRetailPrice": {"amount": 499},
            "flipkartSpecialPrice": {"amount": 199},
            "inStock": False,
        }},
    ]
}


class FlipkartTests(unittest.TestCase):
    def setUp(self):
        self._orig_verify = bot.deal_verify.verify_candidate
        bot.deal_verify.verify_candidate = lambda deal: ("out_of_stock", deal) if deal.get("in_stock") is False or not deal.get("image_url") else (
            "verified", dict(deal, price_verified_exact=True,
                             verified_price=deal.get("price")))
        self.addCleanup(setattr, bot.deal_verify, "verify_candidate",
                        self._orig_verify)
    def test_parse_appends_affid_and_picks_special_price(self):
        cands = bot.parse_flipkart_products(FLIPKART_PAYLOAD, "myfkid")
        fan = cands[0]
        self.assertEqual(fan["price"], 299.0)
        self.assertEqual(fan["mrp"], 999.0)
        self.assertIn("affid=myfkid", fan["url"])
        self.assertEqual(fan["image_url"], "https://img.example.com/fan400.jpg")
        self.assertTrue(fan["in_stock"])
        self.assertFalse(cands[2]["in_stock"])

    def test_parse_never_overwrites_existing_affid(self):
        payload = {"products": [{"productBaseInfoV1": {
            "title": "Fan", "productUrl": "https://www.flipkart.com/f/p/1?affid=otherperson",
            "flipkartSpecialPrice": {"amount": 299}, "inStock": True,
        }}]}
        cands = bot.parse_flipkart_products(payload, "myfkid")
        self.assertIn("affid=otherperson", cands[0]["url"])
        self.assertNotIn("myfkid", cands[0]["url"])

    def test_unexpected_shape_raises_clear_error(self):
        with self.assertRaises(ValueError) as ctx:
            bot.parse_flipkart_products({"error": "nope"}, "myfkid")
        self.assertIn("shape", str(ctx.exception))

    def test_missing_credentials_clear_error_no_token_leak(self):
        with self.assertRaises(ValueError) as ctx:
            bot.fetch_flipkart_candidates(make_config())
        self.assertIn("FLIPKART_AFFILIATE_ID", str(ctx.exception))

    def test_fetch_filters_price_and_stock_and_queues(self):
        cfg = make_config(
            flipkart_affiliate_id="myfkid",
            flipkart_affiliate_token="fk-token-not-real",
            flipkart_keywords=["usb fan"],
        )
        opener = FakeOpener({"affiliate-api.flipkart.net": json.dumps(FLIPKART_PAYLOAD)})
        store = make_store()
        report = bot.fetch_deals(cfg, store, opener=opener, now=NOW)
        self.assertEqual(report["seen"], 3)
        self.assertEqual(report["queued"], 1)          # only the ₹299 fan
        self.assertEqual(report["filtered"], 2)        # ₹899 + out of stock
        queued = store.state["queue"][0]
        self.assertEqual(queued["title"], "Mini USB Fan")
        self.assertIn("affid=myfkid", queued["url"])
        self.assertEqual(queued["scheduled_for"], "2026-12-19T09:00:00+05:30")
        # Auth headers sent, token not in URL
        req = opener.requests[0]
        self.assertEqual(req.get_header("Fk-affiliate-token"), "fk-token-not-real")
        self.assertNotIn("fk-token-not-real", req.full_url)


JSON_FEED = json.dumps({"deals": [
    {"title": "Kitchen Organizer", "price": "₹349", "mrp": 699,
     "url": "https://earnkaro.example.com/deal/1", "image": "https://img.example.com/o.jpg",
     "merchant": "Amazon", "expiry": "2026-12-25T23:59:00+05:30"},
    {"name": "Expired Cable", "sale_price": 149, "old_price": 299,
     "link": "https://earnkaro.example.com/deal/2", "store": "Flipkart",
     "valid_until": "2026-12-18T23:59:00+05:30"},
    {"title": "Plain Amazon Link Deal", "price": 249, "mrp": 499,
     "url": "https://www.amazon.in/dp/B000TEST", "merchant": "Amazon"},
]})

RSS_FEED = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>Deals</title>
<item><title>Mobile Holder</title><link>https://cuelinks.example.com/holder</link>
<price>199</price><mrp>399</mrp><merchant>Amazon</merchant>
<image>https://img.example.com/holder.jpg</image></item>
<item><title>Storage Box</title><link>https://cuelinks.example.com/box</link>
<sale_price>449</sale_price><old_price>899</old_price></item>
</channel></rss>"""


class FeedTests(unittest.TestCase):
    def test_json_feed_parse_and_expiry_and_affiliate_block(self):
        cfg = make_config(deal_feed_urls=["https://feeds.example.com/deals.json"])
        opener = FakeOpener({"feeds.example.com": JSON_FEED})
        store = make_store()
        report = bot.fetch_deals(cfg, store, opener=opener, now=NOW)
        self.assertEqual(report["seen"], 3)
        self.assertEqual(report["expired"], 1)
        # Plain Amazon link with no Associate tag configured: blocked, earns nothing
        self.assertEqual(report["affiliate_blocked"], 1)
        self.assertEqual(report["queued"], 1)
        self.assertEqual(store.state["queue"][0]["title"], "Kitchen Organizer")

    def test_json_feed_plain_amazon_gets_owner_tag_when_configured(self):
        cfg = make_config(
            deal_feed_urls=["https://feeds.example.com/deals.json"],
            amazon_associate_tag="mytag-21",
        )
        opener = FakeOpener({"feeds.example.com": JSON_FEED})
        store = make_store()
        report = bot.fetch_deals(cfg, store, opener=opener, now=NOW)
        self.assertEqual(report["affiliate_blocked"], 0)
        self.assertEqual(report["queued"], 2)
        urls = [d["url"] for d in store.state["queue"]]
        self.assertTrue(any("tag=mytag-21" in u for u in urls))

    def test_rss_feed_parse(self):
        cands = bot.parse_feed_payload(RSS_FEED.encode(), source="feed1")
        self.assertEqual(len(cands), 2)
        self.assertEqual(cands[0]["title"], "Mobile Holder")
        self.assertEqual(cands[0]["price"], 199.0)
        self.assertEqual(cands[1]["mrp"], 899.0)

    def test_feed_auth_header_sent_not_in_url(self):
        cfg = make_config(
            deal_feed_urls=["https://feeds.example.com/deals.json"],
            deal_feed_auth_header="Authorization: Bearer feed-secret-not-real",
        )
        opener = FakeOpener({"feeds.example.com": JSON_FEED})
        bot.fetch_feed_candidates(cfg, opener=opener)
        req = opener.requests[0]
        self.assertEqual(req.get_header("Authorization"), "Bearer feed-secret-not-real")
        self.assertNotIn("feed-secret-not-real", req.full_url)

    def test_no_source_configured_clear_error(self):
        with self.assertRaises(ValueError) as ctx:
            bot.fetch_deals(make_config(), make_store(), now=NOW)
        self.assertIn("magic", str(ctx.exception))


class ProcessCandidatesTests(unittest.TestCase):
    def setUp(self):
        self._orig_verify = bot.deal_verify.verify_candidate
        bot.deal_verify.verify_candidate = lambda deal: ("out_of_stock", deal) if deal.get("in_stock") is False or not deal.get("image_url") else (
            "verified", dict(deal, price_verified_exact=True,
                             verified_price=deal.get("price")))
        self.addCleanup(setattr, bot.deal_verify, "verify_candidate",
                        self._orig_verify)
    def _cand(self, title, price, mrp, url):
        return bot._clean_candidate(title, price, mrp, url, source="feed1",
                                    image_url="https://img.example.com/x.jpg")

    def test_rank_dedupe_limit(self):
        state = bot.empty_state()
        state["posted_urls"].append("https://example.com/old")
        cands = [
            self._cand("Low Discount", 400, 500, "https://example.com/a"),
            self._cand("High Discount", 200, 800, "https://example.com/b"),
            self._cand("High Discount Copy", 200, 800, "https://example.com/b"),
            self._cand("Already Posted", 100, 900, "https://example.com/old"),
            self._cand("Over Price", 600, 1200, "https://example.com/c"),
        ]
        report = bot.process_candidates(state, cands, TIMES, NOW, limit=1)
        self.assertEqual(report["seen"], 5)
        self.assertEqual(report["duplicates"], 2)
        self.assertEqual(report["queued"], 1)
        self.assertEqual(state["queue"][0]["title"], "High Discount")

    def test_dry_run_does_not_mutate_state(self):
        state = bot.empty_state()
        cands = [self._cand("Fan", 299, 599, "https://example.com/fan")]
        report = bot.process_candidates(state, cands, TIMES, NOW, dry_run=True)
        self.assertEqual(report["queued"], 0)
        self.assertEqual(len(report["selected"]), 1)
        self.assertEqual(state["queue"], [])

    def test_prune_expired_queued_deal_not_posted(self):
        store = make_store()
        deal = bot.validate_deal("Old Deal", 199, 399, "https://example.com/old-deal")
        deal["expires_at"] = (NOW - timedelta(hours=1)).isoformat()
        bot.add_deal(store.state, deal, TIMES, NOW - timedelta(days=1))

        class FakeAPI:
            def __init__(self):
                self.messages = []

            def send_message(self, chat_id, text, reply_markup=None):
                self.messages.append(text)

            def send_photo(self, chat_id, photo, caption, reply_markup=None):
                self.messages.append(caption)

        api = FakeAPI()
        posted = bot.post_due_deals(api, make_config(), store,
                                    now=NOW + timedelta(hours=2))
        self.assertEqual(posted, [])
        self.assertEqual(store.state["queue"], [])
        self.assertEqual(api.messages, [])


class AffiliateGuardTests(unittest.TestCase):
    def _deal(self, url):
        return bot.validate_deal("Gadget", 299, 599, url)

    def test_plain_amazon_refused_without_tag(self):
        with self.assertRaises(ValueError) as ctx:
            bot.prepare_affiliate_deal(self._deal("https://www.amazon.in/dp/B000TEST"))
        self.assertIn("commission radu", str(ctx.exception))

    def test_plain_amazon_gets_owner_tag_and_price_as_of(self):
        deal, warnings = bot.prepare_affiliate_deal(
            self._deal("https://www.amazon.in/dp/B000TEST"),
            amazon_tag="mytag-21", now=NOW,
        )
        self.assertIn("tag=mytag-21", deal["url"])
        self.assertEqual(deal["price_as_of"], NOW.isoformat())
        self.assertEqual(warnings, [])
        text = bot.format_deal(deal, disclosure="")
        self.assertIn("Price check time", text)

    def test_foreign_amazon_tag_never_overwritten(self):
        url = "https://www.amazon.in/dp/B000TEST?tag=someoneelse-21"
        with self.assertRaises(ValueError):
            bot.prepare_affiliate_deal(self._deal(url), amazon_tag="mytag-21", now=NOW)
        deal, warnings = bot.prepare_affiliate_deal(
            self._deal(url), amazon_tag="mytag-21", now=NOW, allow_plain=True
        )
        self.assertIn("tag=someoneelse-21", deal["url"])
        self.assertNotIn("mytag-21", deal["url"])
        self.assertTrue(warnings)

    def test_plain_flipkart_refused_and_affid_appended(self):
        with self.assertRaises(ValueError):
            bot.prepare_affiliate_deal(
                self._deal("https://www.flipkart.com/fan/p/itm1"))
        deal, _ = bot.prepare_affiliate_deal(
            self._deal("https://www.flipkart.com/fan/p/itm1"),
            flipkart_id="myfkid",
        )
        self.assertIn("affid=myfkid", deal["url"])

    def test_foreign_flipkart_affid_refused(self):
        with self.assertRaises(ValueError):
            bot.prepare_affiliate_deal(
                self._deal("https://www.flipkart.com/fan/p/itm1?affid=other"),
                flipkart_id="myfkid",
            )

    def test_plain_override_and_network_link_pass(self):
        deal, warnings = bot.prepare_affiliate_deal(
            self._deal("https://www.amazon.in/dp/B000TEST"),
            now=NOW, allow_plain=True,
        )
        self.assertNotIn("tag=", deal["url"])
        self.assertTrue(warnings)
        network, warnings = bot.prepare_affiliate_deal(
            self._deal("https://earnkaro.example.com/profit-link"))
        self.assertEqual(warnings, [])

    def test_add_command_plain_ok_suffix(self):
        deal = bot.parse_add_command(
            "/add Fan | 299 | 599 | https://www.amazon.in/dp/B000TEST | - | note | PLAIN-OK"
        )
        self.assertTrue(deal["allow_plain"])
        self.assertEqual(deal["note"], "note")

    def test_owner_add_plain_amazon_rejected_in_chat(self):
        class FakeAPI:
            def __init__(self):
                self.messages = []

            def send_message(self, chat_id, text, reply_markup=None):
                self.messages.append(text)

        api, store = FakeAPI(), make_store()
        update = {"message": {"chat": {"id": 999}, "from": {"id": 111},
                              "text": "/add Fan | 299 | 599 | https://www.amazon.in/dp/B000TEST"}}
        result = bot.handle_message(api, make_config(), store, update, now=NOW)
        self.assertEqual(result, "error")
        self.assertEqual(store.state["queue"], [])
        self.assertIn("commission radu", api.messages[0])


class AdBriefTests(unittest.TestCase):
    def test_brief_has_hook_price_cta_disclosure(self):
        deal = bot.validate_deal("Mini USB Fan", 299, 599, "https://example.com/fan")
        deal["fetched_at"] = NOW.isoformat()
        brief = bot.generate_ad_brief(deal, "https://t.me/examplechannel")
        self.assertIn("HOOK", brief)
        self.assertIn("₹299", brief)
        self.assertIn("https://t.me/examplechannel", brief)
        self.assertIn("#ad", brief)
        self.assertIn("affiliate", brief)

    def test_ad_brief_cli_next_deal(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state.json"
            state = bot.empty_state()
            deal = bot.validate_deal("Mini USB Fan", 299, 599, "https://example.com/fan")
            bot.add_deal(state, deal, TIMES, NOW)
            state_path.write_text(json.dumps(state), encoding="utf-8")
            env = {"STATE_FILE": str(state_path),
                   "TELEGRAM_CHANNEL_LINK": "https://t.me/examplechannel"}
            out = io.StringIO()
            with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(out):
                code = bot.main(["ad-brief"])
            self.assertEqual(code, 0)
            self.assertIn("Mini USB Fan", out.getvalue())

    def test_fetch_deals_cli_dry_run_missing_source(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            env = {"STATE_FILE": str(Path(tmp) / "state.json")}
            with mock.patch.dict(os.environ, env, clear=True):
                code = bot.main(["fetch-deals", "--dry-run"])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()


class AllPriceBestDealsTests(unittest.TestCase):
    def test_washing_machine_over_499_queues_and_ranks_by_value(self):
        state = bot.empty_state()
        cands = [
            {"title": "Small Gadget", "price": 299, "mrp": 499,
             "url": "https://www.flipkart.com/small/p/itm1?affid=x",
             "image_url": "https://img.example/small.jpg", "in_stock": True,
             "merchant": "Flipkart", "category": "gadgets"},
            {"title": "LG Washing Machine", "price": 24999, "mrp": 44999,
             "url": "https://www.flipkart.com/wm/p/itm2?affid=x",
             "image_url": "https://img.example/wm.jpg", "in_stock": True,
             "merchant": "Flipkart", "category": "appliances",
             "rating": 4.6, "review_count": 12000},
        ]
        report = bot.process_candidates(state, cands, TIMES, NOW, limit=2)
        self.assertEqual(report["over_price"], 0)
        self.assertEqual(report["queued"], 2)
        titles = [d["title"] for d in report["selected"]]
        self.assertIn("LG Washing Machine", titles)

    def test_default_config_has_no_price_cap(self):
        cfg = bot.Config.from_env({})
        self.assertEqual(cfg.max_price_inr, 0)
