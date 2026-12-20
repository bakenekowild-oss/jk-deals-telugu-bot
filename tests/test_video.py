"""Per-product video tests: mock video/posters, no network/posting."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from video import main as vm
from video.make_video import caption, script_text, yt_title

DEAL = {"id": 7, "title": "Bluetooth Speaker 10W", "price": 320, "mrp": 999,
        "merchant": "Flipkart", "url": "https://clnk.in/abc",
        "image_url": "https://img.example.in/speaker.jpg",
        "destination_url": "https://www.flipkart.com/speaker/p/itm1"}

class VideoTests(unittest.TestCase):
    def test_script_exact_data_no_invented_claims(self):
        t = script_text(DEAL)
        for x in ("Bluetooth Speaker 10W", "Flipkart", "999", "320", "68 percent"):
            self.assertIn(x, t)
        for bad in ("daily use", "super useful", "stock takkuva", "best quality"):
            self.assertNotIn(bad, t.lower())
        cap = caption(DEAL)
        self.assertTrue(cap.startswith("#ad\n"))
        self.assertIn("https://clnk.in/abc", cap)
        self.assertIn("https://t.me/JKDealsTelugu", cap)
        self.assertIn("JK Deals Telugu", caption(DEAL))
        self.assertIn("320", yt_title(DEAL))

    def test_validate_rejects_placeholder_and_no_image(self):
        self.assertTrue(vm.validate_deal({**DEAL, "url": "https://example.com/x"}))
        self.assertTrue(vm.validate_deal({**DEAL, "image_url": "", "destination_url": ""}))
        self.assertTrue(vm.validate_deal({**DEAL, "id": "sample-1"}))
        self.assertEqual(vm.validate_deal(DEAL), [])

    def test_each_product_separate_and_partial_retry(self):
        state = {"posted_deals": [DEAL, {**DEAL, "id": 8, "title": "Hair Dryer",
                                         "price": 277, "mrp": 799}],
                 "video": {"used": [], "posted": {}, "daily": {"date": "", "count": 0}}}
        videos = []
        def fake_video(deal, out, workdir=None):
            videos.append(deal["title"]); return out
        ig, yt = [], []
        for deal in vm.eligible(state):
            r = vm.process_deal(deal, state, "/tmp/vstate.json",
                                video_fn=fake_video,
                                ig_fn=lambda v, c: ig.append(v) or "ig1",
                                yt_fn=lambda v, t, c: yt.append(v) or "yt1",
                                verify_fn=lambda d: [])
            self.assertEqual(r["status"], "posted")
        self.assertEqual(videos, ["Bluetooth Speaker 10W", "Hair Dryer"])
        self.assertEqual(len(ig), 2); self.assertEqual(len(yt), 2)
        self.assertEqual(vm.eligible(state), [])

if __name__ == "__main__":
    unittest.main()

from video.make_video import extract_image_urls, scene_images, collect_product_images
import tempfile, os
from PIL import Image

HTML = """
<html><head>
<meta property="og:image" content="https://cdn.shop.in/p/speaker-og.jpg">
<meta name="twitter:image" content="https://cdn.shop.in/p/speaker-og.jpg?w=800">
<script type="application/ld+json">{"@type":"Product","image":["https://cdn.shop.in/p/sp1.jpg","https://cdn.shop.in/p/sp2.jpg"]}</script>
</head><body>
<img src="https://cdn.shop.in/logo.png" width="800" height="200">
<img src="https://cdn.shop.in/p/sp3_50x50.jpg">
<img srcset="https://cdn.shop.in/p/sp3-400.jpg 400w, https://cdn.shop.in/p/sp3-1200.jpg 1200w" width="900">
<img data-src="https://cdn.shop.in/p/sp4.jpg" width="900" height="900">
<img src="https://cdn.shop.in/icon-cart.png">
<img src="https://cdn.shop.in/p/sp1.jpg?utm_source=x">
</body></html>"""

class GalleryTests(unittest.TestCase):
    def test_extract_priority_filter_dedupe(self):
        urls = extract_image_urls(HTML, "https://shop.in/item")
        self.assertEqual(urls[:2], ["https://cdn.shop.in/p/sp1.jpg",
                                    "https://cdn.shop.in/p/sp2.jpg"])
        self.assertIn("https://cdn.shop.in/p/speaker-og.jpg", urls)
        self.assertIn("https://cdn.shop.in/p/sp3-1200.jpg", urls)
        self.assertIn("https://cdn.shop.in/p/sp4.jpg", urls)
        joined = " ".join(urls)
        for bad in ("logo", "icon", "50x50", "sp3-400"):
            self.assertNotIn(bad, joined)
        self.assertEqual(len(urls), len(set(urls)))

    def test_scene_images_cycle(self):
        self.assertEqual(scene_images(["a", "b"], 5), ["a", "b", "a", "b", "a"])
        self.assertEqual(scene_images(["a","b","c","d","e"], 5),
                         ["a","b","c","d","e"])

    def test_collect_local_dedupe_hash_and_reject_none(self):
        with tempfile.TemporaryDirectory() as td:
            paths = []
            for i, c in enumerate([(200, 30, 30), (30, 200, 30)]):
                fp = os.path.join(td, f"p{i}.jpg")
                Image.new("RGB", (800, 800), c).save(fp, quality=95)
                paths.append(fp)
            deal = {**DEAL, "image_url": "", "destination_url": "",
                    "image_urls": [paths[0], paths[0], paths[1]]}
            got = collect_product_images(deal, os.path.join(td, "w"))
            self.assertEqual(got, paths)
            with self.assertRaises(ValueError):
                collect_product_images({**DEAL, "image_url": "",
                                        "destination_url": ""},
                                       os.path.join(td, "w2"))


import json as _json
from unittest import mock as _mock

def _page(availability="https://schema.org/InStock", price=320):
    ld = {"@context": "https://schema.org", "@type": "Product",
          "name": "Bluetooth Speaker 10W",
          "offers": {"@type": "Offer", "priceCurrency": "INR",
                     "price": price, "availability": availability}}
    return ('<html><head><script type="application/ld+json">'
            + _json.dumps(ld) + "</script></head><body>x</body></html>")

def _fresh_state():
    return {"posted_deals": [dict(DEAL)],
            "video": {"used": [], "posted": {},
                      "daily": {"date": "", "count": 0}}}

class YoutubeOnlyTests(unittest.TestCase):
    def test_parse_platform_default_and_both_and_bad(self):
        with _mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(vm.parse_platform(), ("youtube",))
            self.assertEqual(vm.parse_platform("both"),
                             ("instagram", "youtube"))
            self.assertEqual(vm.parse_platform("instagram"), ("instagram",))
            with self.assertRaises(ValueError):
                vm.parse_platform("telegram")
        with _mock.patch.dict(os.environ, {"PLATFORM": "instagram"}):
            self.assertEqual(vm.parse_platform(), ("instagram",))

    def test_real_posters_youtube_needs_no_ig_secrets(self):
        env = {"YT_CLIENT_ID": "x", "YT_CLIENT_SECRET": "y",
               "YT_REFRESH_TOKEN": "z"}  # IG secrets levu
        with _mock.patch.dict(os.environ, env, clear=True):
            ig_fn, yt_fn, missing = vm.real_posters("youtube")
            self.assertIsNone(ig_fn)
            self.assertIsNotNone(yt_fn)
            self.assertEqual(missing, [])
            # both ante IG secrets kuda kavali
            ig_fn, yt_fn, missing = vm.real_posters("both")
            self.assertIsNone(ig_fn); self.assertIsNone(yt_fn)
            self.assertEqual(missing, ["IG_USER_ID", "IG_ACCESS_TOKEN"])

    def test_youtube_only_posts_and_counts_done(self):
        state = _fresh_state()
        yt = []
        r = vm.process_deal(
            dict(DEAL), state, "/tmp/vstate-yt.json",
            video_fn=lambda d, out, workdir=None: out,
            ig_fn=None,  # Instagram select cheyyaledhu - call avvakudadhu
            yt_fn=lambda v, t, c: yt.append(v) or "yt-only-1",
            verify_fn=lambda d: [])
        self.assertEqual(r["status"], "posted")
        self.assertEqual(len(yt), 1)
        self.assertEqual(r["posted"], {"youtube": "yt-only-1"})
        self.assertEqual(state["video"]["used"], ["7"])
        self.assertEqual(state["video"]["daily"]["count"], 1)
        self.assertEqual(vm.eligible(state), [])

    def test_no_platform_selected_rejected(self):
        r = vm.process_deal(dict(DEAL), _fresh_state(), "/tmp/vstate-yt.json",
                            video_fn=lambda d, out, workdir=None: out,
                            ig_fn=None, yt_fn=None,
                            verify_fn=lambda d: [])
        self.assertEqual(r["status"], "rejected")

    def test_dry_run_skips_gate_and_posting(self):
        def boom(deal):
            raise AssertionError("dry-run lo gate run avvakudadhu")
        r = vm.process_deal(dict(DEAL), _fresh_state(), "/tmp/vstate-yt.json",
                            dry_run=True,
                            video_fn=lambda d, out, workdir=None: out,
                            verify_fn=boom)
        self.assertEqual(r["status"], "dry-run")

class StockGateTests(unittest.TestCase):
    def _process(self, verify_fn):
        state = _fresh_state()
        calls = []
        r = vm.process_deal(
            dict(DEAL), state, "/tmp/vstate-gate.json",
            video_fn=lambda d, out, workdir=None: calls.append("video") or out,
            ig_fn=None,
            yt_fn=lambda v, t, c: calls.append("yt") or "yt1",
            verify_fn=verify_fn)
        return r, state, calls

    def test_gate_pass_instock_same_price(self):
        self.assertEqual(
            vm.verify_fresh_stock(dict(DEAL),
                                  fetch_fn=lambda u, t: _page()), [])
        # 10% lopala price teda ok (320 -> 345)
        self.assertEqual(
            vm.verify_fresh_stock(dict(DEAL),
                                  fetch_fn=lambda u, t: _page(price="345.00")),
            [])
        r, state, calls = self._process(lambda d: [])
        self.assertEqual(r["status"], "posted")
        self.assertEqual(calls, ["video", "yt"])

    def test_gate_rejects_out_of_stock(self):
        problems = vm.verify_fresh_stock(
            dict(DEAL),
            fetch_fn=lambda u, t: _page("https://schema.org/OutOfStock"))
        self.assertTrue(any("out of stock" in p for p in problems))
        r, state, calls = self._process(lambda d: problems)
        self.assertEqual(r["status"], "rejected")
        self.assertEqual(calls, [])  # video/upload rendu avvaledu
        self.assertEqual(state["video"]["used"], [])

    def test_gate_rejects_price_mismatch(self):
        problems = vm.verify_fresh_stock(
            dict(DEAL), fetch_fn=lambda u, t: _page(price=499))
        self.assertTrue(any("price teda" in p for p in problems))
        r, _, calls = self._process(lambda d: problems)
        self.assertEqual(r["status"], "rejected")
        self.assertEqual(calls, [])

    def test_gate_rejects_unverifiable(self):
        # destination_url ledhu
        self.assertTrue(vm.verify_fresh_stock({**DEAL, "destination_url": ""}))
        # fetch fail
        def fail(url, timeout):
            raise OSError("network down")
        self.assertTrue(vm.verify_fresh_stock(dict(DEAL), fetch_fn=fail))
        # JSON-LD leni page (Amazon laantidi) - verify avvaledu, skip
        self.assertTrue(vm.verify_fresh_stock(
            dict(DEAL), fetch_fn=lambda u, t: "<html>no json-ld</html>"))
        # availability ledhu
        self.assertTrue(vm.verify_fresh_stock(
            dict(DEAL), fetch_fn=lambda u, t: _page(availability="")))
        r, _, calls = self._process(lambda d: ["verify avvaledu"])
        self.assertEqual(r["status"], "rejected")
        self.assertEqual(calls, [])
