import os, sys, unittest
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import bot
from deal_verify import verify_candidate

NOW = datetime(2026, 12, 26, 20, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
COUPON = "<html><body>Flat 40% OFF storewide!</body></html>"
USD = ('<script type="application/ld+json">{"@type":"Product","image":"x.jpg",'
       '"offers":{"price":"79","priceCurrency":"USD",'
       '"availability":"https://schema.org/InStock"}}</script>')
COLLECTION_INR = ('<meta property="og:type" content="product.group">'
                  '<meta property="og:image" content="https://img.example/c.jpg">'
                  '<script type="application/ld+json">{"@type":"ItemList",'
                  '"itemListElement":[{"@type":"Product","image":"x.jpg",'
                  '"offers":{"price":"499","priceCurrency":"INR",'
                  '"availability":"https://schema.org/InStock"}}]}</script>')
INR_UNKNOWN_STOCK = ('<script type="application/ld+json">{"@type":"Product",'
                     '"image":"https://img.example/p.jpg","offers":'
                     '{"price":"899","priceCurrency":"INR"}}</script>')

class Resp:
    def __init__(self, html): self._h = html.encode()
    def read(self, _n=-1): return self._h
    def __enter__(self): return self
    def __exit__(self, *a): return False

class Opener:
    def __init__(self, html=None, fail=False): self.html, self.fail = html, fail
    def open(self, request, timeout=20):
        if self.fail: raise OSError("blocked")
        return Resp(self.html)

def cand(**kw):
    base = {"title": "Store Offer", "price": None, "mrp": None,
            "url": "https://clnk.in/abc", "destination_url": "https://shop.example/offer",
            "image_url": "", "merchant": "Shop", "category": "Fashion",
            "source": "cuelinks", "require_discount": True, "percent_off": 40,
            "discount_text": "40% OFF", "offer_only": True, "in_stock": None,
            "note": "Only Rs. 2799 today. Best offer!"}
    base.update(kw); return base

class VerifyRelaxedTests(unittest.TestCase):
    def test_coupon_offer_posts_without_price(self):
        status, deal = verify_candidate(cand(), opener=Opener(COUPON))
        self.assertEqual(status, "offer")
        self.assertIsNone(deal["price"]); self.assertTrue(deal["offer_only"])
        self.assertTrue(deal["stock_unknown"])

    def test_usd_never_posts(self):
        status, _ = verify_candidate(cand(price=79), opener=Opener(USD))
        self.assertEqual(status, "unverified")

    def test_collection_price_stripped_offer_allowed(self):
        status, deal = verify_candidate(cand(price=499), opener=Opener(COLLECTION_INR))
        self.assertEqual(status, "offer"); self.assertIsNone(deal["price"])

    def test_inr_price_stock_unknown_kept_labelled(self):
        status, deal = verify_candidate(cand(), opener=Opener(INR_UNKNOWN_STOCK))
        self.assertEqual(status, "offer")
        self.assertEqual(deal["price"], 899); self.assertTrue(deal["stock_unknown"])
        self.assertFalse(deal["offer_only"])

    def test_unreadable_offer_strips_unproven_price(self):
        status, deal = verify_candidate(cand(price=1234), opener=Opener(fail=True))
        self.assertEqual(status, "offer"); self.assertIsNone(deal["price"])

    def test_unreadable_no_offer_info_unverified(self):
        status, _ = verify_candidate(
            cand(price=1234, percent_off=0, discount_text=""), opener=Opener(fail=True))
        self.assertEqual(status, "unverified")

class QueueAndPostTests(unittest.TestCase):
    def test_offer_queues_after_priced_and_formats_honestly(self):
        priced = cand(title="Priced Deal", price=299.0, mrp=999.0, offer_only=False,
                      in_stock=True, image_url="https://img.example/p.jpg",
                      url="https://clnk.in/priced", note="")
        state = bot.empty_state()
        report = bot.process_candidates(
            state, [cand(), priced], bot.parse_post_times("09:00,12:00,21:00"), NOW,
            verify_fn=lambda c: ("offer", dict(c, price=None, offer_only=True,
                                               in_stock=None, stock_unknown=True)))
        self.assertEqual(report["queued"], 2); self.assertEqual(report["relaxed"], 1)
        self.assertEqual(state["queue"][0]["title"], "Priced Deal")
        offer = state["queue"][1]
        self.assertIsNone(offer["price"]); self.assertTrue(offer["stock_unknown"])
        text = bot.format_deal(offer)
        self.assertIn("#ad", text); self.assertIn("check cheyandi", text)
        self.assertIn("40% OFF", text); self.assertNotIn("2799", text)
        self.assertNotIn("₹", text)

    def test_postable_gate(self):
        self.assertEqual(bot.validate_postable_deal(cand()), [])
        self.assertTrue(bot.validate_postable_deal(cand(in_stock=False)))
        self.assertTrue(bot.validate_postable_deal(
            cand(percent_off=0, discount_text="")))
        self.assertTrue(bot.validate_postable_deal(cand(url="http://clnk.in/x")))

    def test_post_deal_offer_sends(self):
        sent = []
        class Api:
            def send_message(self, chat, text, kb=None): sent.append(text)
            def send_photo(self, chat, img, text, kb=None): sent.append(text)
        class Cfg: channel_id = "@JKDealsTelugu"; disclosure = ""; groq_configured = False
        bot.post_deal(Api(), Cfg(), cand(stock_unknown=True))
        self.assertEqual(len(sent), 1); self.assertIn("#ad", sent[0])

    def test_priced_stock_unknown_label_and_no_groq(self):
        deal = cand(price=899.0, offer_only=False, stock_unknown=True, note="")
        self.assertIn("check cheyandi", bot.format_deal(deal))
        self.assertFalse(bot._groq_output_ok(
            "LOOT DEAL ALERT ₹899 #ad {BUY_LINK}", deal))

if __name__ == "__main__":
    unittest.main()
