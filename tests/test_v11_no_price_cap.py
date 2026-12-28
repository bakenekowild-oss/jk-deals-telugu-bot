"""V11: price cap must never starve the queue again.

28 Dec 2026 scheduled runs #95-#103: seen 29, over_price 7 every run,
queued 0, posted 0 -- even though the v10 workflow sets MAX_PRICE_INR=0.
So a cap value is still reaching the code from somewhere live. Owner rule
(26 Dec): best deals at any price, no cap. The code now ignores any cap.
"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import bot


def _cand(price):
    return {
        "title": "Washing Machine 7kg Front Load",
        "price": price, "mrp": price * 2,
        "url": "https://clnk.in/TEST1",
        "destination_url": "https://example.in/washing-machine-7kg.html",
        "image_url": "https://example.in/img.jpg",
        "in_stock": True, "percent_off": 50,
        "discount_text": "50% OFF", "merchant": "Test",
        "category": "home", "expires_at": None,
    }


def test_deal_above_old_499_cap_queues_even_if_env_cap_set():
    now = datetime(2026, 12, 28, 14, 0, tzinfo=bot.IST)
    state = {"paused": False, "posted_urls": [], "posted_deals": [],
             "queue": [], "next_id": 100}
    report = bot.process_candidates(
        state, [_cand(24990)], bot.parse_post_times("00:00,03:00,06:00"),
        now, max_price_inr=499)  # stale live cap must be ignored
    assert report["over_price"] == 0
    assert report["queued"] == 1
