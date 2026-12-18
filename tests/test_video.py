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
        self.assertIn("#ad", caption(DEAL))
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
                                yt_fn=lambda v, t, c: yt.append(v) or "yt1")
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
