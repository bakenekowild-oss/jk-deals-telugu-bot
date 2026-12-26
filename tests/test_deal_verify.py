import unittest
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deal_verify import parse_destination, walk_pool  # noqa: E402

PRODUCT = """<html><head>
<script type="application/ld+json">
{"@type":"Product","name":"Earphones","image":"https://img.example/x.jpg",
 "offers":{"@type":"Offer","price":"299","priceCurrency":"INR",
 "availability":"https://schema.org/InStock"}}
</script></head><body>Add to cart</body></html>"""

SOLD_OUT = PRODUCT.replace("InStock", "OutOfStock")
COUPON_LANDING = "<html><body>Flat 40% OFF storewide!</body></html>"


class FakeResponse:
    def __init__(self, html):
        self._html = html.encode()

    def read(self, _n=-1):
        return self._html

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, pages):
        self.pages = pages

    def open(self, request, timeout=20):
        return FakeResponse(self.pages[request.full_url])


def test_product_page_exact_price_image_stock():
    page = parse_destination(PRODUCT)
    assert page["price"] == 299
    assert page["image_url"] == "https://img.example/x.jpg"
    assert page["in_stock"] is True


def test_sold_out_is_false_not_unknown():
    assert parse_destination(SOLD_OUT)["in_stock"] is False


def test_coupon_landing_unknown_not_out_of_stock():
    page = parse_destination(COUPON_LANDING)
    assert page["price"] is None
    assert page["in_stock"] is None


def test_walk_pool_skips_unverified_and_fills_quota():
    pages = {"https://a.example/": COUPON_LANDING,
             "https://b.example/": SOLD_OUT,
             "https://c.example/": PRODUCT}
    candidates = [{"destination_url": u, "price": None, "offer_only": True}
                  for u in pages]
    verified, counts = walk_pool(candidates, quota=1,
                                 opener=FakeOpener(pages))
    assert len(verified) == 1
    assert verified[0]["price"] == 299
    assert verified[0]["offer_only"] is False
    assert counts == {"seen": 3, "verified": 1, "offer": 0,
                      "out_of_stock": 1, "unverified": 1}


class ProcessCandidatesVerifyTests(unittest.TestCase):
    def _cand(self, **kw):
        base = {"title": "Bluetooth Speaker", "price": None, "mrp": None,
                "url": "https://clnk.in/x", "destination_url": "https://shop.example/p/1",
                "image_url": "", "merchant": "Shop", "category": "Music",
                "source": "cuelinks", "require_discount": True,
                "percent_off": 50, "discount_text": "50% OFF",
                "offer_only": True, "in_stock": None}
        base.update(kw)
        return base

    def test_unknown_stock_verified_on_destination_queues(self):
        import bot
        from datetime import datetime
        from zoneinfo import ZoneInfo
        now = datetime(2026, 12, 25, 12, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        def fake_verify(cand):
            return "verified", dict(cand, price=299.0, mrp=999.0,
                                    image_url="https://img.example/s.jpg",
                                    in_stock=True, offer_only=False)
        state = bot.empty_state()
        report = bot.process_candidates(
            state, [self._cand()], bot.parse_post_times("09:00,12:00,15:00"),
            now, verify_fn=fake_verify)
        self.assertEqual(report["queued"], 1)
        self.assertEqual(report["verified"], 1)
        self.assertEqual(report["out_of_stock"], 0)
        self.assertEqual(state["queue"][0]["price"], 299.0)
        self.assertTrue(state["queue"][0]["in_stock"])

    def test_unknown_stock_unverified_never_queues_not_out_of_stock(self):
        import bot
        from datetime import datetime
        from zoneinfo import ZoneInfo
        now = datetime(2026, 12, 25, 12, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        state = bot.empty_state()
        report = bot.process_candidates(
            state, [self._cand()], bot.parse_post_times("09:00,12:00,15:00"),
            now, verify_fn=lambda c: ("unverified", c))
        self.assertEqual(report["queued"], 0)
        self.assertEqual(report["unverified"], 1)
        self.assertEqual(report["out_of_stock"], 0)

    def test_stock_state_tristate(self):
        import bot
        self.assertIs(bot._stock_state(True), True)
        self.assertIs(bot._stock_state(False), False)
        self.assertIsNone(bot._stock_state(None))
        self.assertIsNone(bot._stock_state("unknown"))

def test_usd_collection_rejected():
    html='<meta property="og:type" content="product.group"><meta property="og:image" content="x.jpg"><script type="application/ld+json">{"@type":"ItemList","itemListElement":[{"@type":"Product","image":"x.jpg","offers":{"price":"79","priceCurrency":"USD","availability":"https://schema.org/InStock"}}]}</script>'
    page=parse_destination(html)
    assert page["currency"]=="USD" and page["is_collection"]
