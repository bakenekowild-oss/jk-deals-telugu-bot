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
