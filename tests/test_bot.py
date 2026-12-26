"""Unit tests: python3 -m unittest discover -s tests -v  (no network, no token)."""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bot
from bot import IST

NOW = datetime(2026, 12, 19, 8, 0, tzinfo=IST)  # 08:00 IST
TIMES = bot.parse_post_times("09:00,12:00,15:00,18:00,21:00")


class FakeAPI:
    """Records calls instead of touching Telegram."""

    def __init__(self):
        self.messages = []   # (chat_id, text, markup)
        self.photos = []     # (chat_id, photo, caption, markup)
        self.approvals = []  # (chat_id, user_id)

    def send_message(self, chat_id, text, reply_markup=None):
        self.messages.append((chat_id, text, reply_markup))
        return {"message_id": len(self.messages)}

    def send_photo(self, chat_id, photo_url, caption, reply_markup=None):
        self.photos.append((chat_id, photo_url, caption, reply_markup))
        return {"message_id": len(self.photos)}

    def approve_join_request(self, chat_id, user_id):
        self.approvals.append((chat_id, user_id))
        return True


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


def make_store(tmp_state=None):
    store = bot.StateStore.__new__(bot.StateStore)
    store.path = Path("/tmp/unused-state.json")
    store.state = tmp_state or bot.empty_state()
    store.save = lambda: None
    return store


def sample_deal(url="https://example.com/fan"):
    deal = bot.validate_deal("Mini USB Fan", 299, 599, url)
    deal["note"] = "Hostel ki useful"
    return deal


class FormattingTests(unittest.TestCase):
    def test_format_with_real_discount(self):
        text = bot.format_deal(sample_deal(), disclosure="Affiliate note.")
        self.assertIn("Mini USB Fan", text)
        self.assertIn("₹299", text)
        self.assertIn("₹599", text)
        self.assertIn("50% OFF", text)
        self.assertIn("Affiliate note.", text)

    def test_format_without_mrp_shows_no_discount(self):
        deal = bot.validate_deal("Cable", 149, "-", "https://example.com/cable")
        text = bot.format_deal(deal, disclosure="")
        self.assertIn("₹149", text)
        self.assertNotIn("OFF", text)

    def test_title_is_html_escaped(self):
        deal = bot.validate_deal("<b>Fake</b> & Co", 99, "-", "https://example.com/x")
        text = bot.format_deal(deal, disclosure="")
        self.assertIn("&lt;b&gt;Fake&lt;/b&gt; &amp; Co", text)

    def test_buy_button(self):
        kb = bot.buy_keyboard(sample_deal())
        button = kb["inline_keyboard"][0][0]
        self.assertEqual(button["url"], "https://example.com/fan")


class ValidationTests(unittest.TestCase):
    def test_mrp_below_price_rejected(self):
        with self.assertRaises(ValueError):
            bot.validate_deal("X", 500, 300, "https://example.com/x")

    def test_mrp_equal_price_means_no_discount(self):
        deal = bot.validate_deal("X", 300, 300, "https://example.com/x")
        self.assertIsNone(deal["mrp"])

    def test_bad_price_and_url_rejected(self):
        with self.assertRaises(ValueError):
            bot.validate_deal("X", 0, "-", "https://example.com/x")
        with self.assertRaises(ValueError):
            bot.validate_deal("X", "abc", "-", "https://example.com/x")
        with self.assertRaises(ValueError):
            bot.validate_deal("X", 99, "-", "notaurl")
        with self.assertRaises(ValueError):
            bot.validate_deal("", 99, "-", "https://example.com/x")

    def test_parse_add_command(self):
        deal = bot.parse_add_command(
            "/add Mini Fan | 299 | 599 | https://example.com/fan | - | Hostel ki useful"
        )
        self.assertEqual(deal["title"], "Mini Fan")
        self.assertEqual(deal["price"], 299.0)
        self.assertEqual(deal["note"], "Hostel ki useful")
        with self.assertRaises(ValueError):
            bot.parse_add_command("/add only title")


class QueueTests(unittest.TestCase):
    def setUp(self):
        self._orig_verify = bot.deal_verify.verify_candidate
        bot.deal_verify.verify_candidate = lambda deal: ("out_of_stock", deal) if deal.get("in_stock") is False else (
            "verified", dict(deal, price_verified_exact=True,
                             verified_price=deal.get("price")))
        self.addCleanup(setattr, bot.deal_verify, "verify_candidate",
                        self._orig_verify)
    def test_duplicate_url_guard_queue_and_posted(self):
        state = bot.empty_state()
        bot.add_deal(state, sample_deal(), TIMES, NOW)
        with self.assertRaises(ValueError):
            bot.add_deal(state, sample_deal("https://EXAMPLE.com/fan/"), TIMES, NOW)
        state["posted_urls"].append("https://example.com/old")
        with self.assertRaises(ValueError):
            bot.add_deal(state, sample_deal("https://example.com/old"), TIMES, NOW)

    def test_scheduling_assigns_next_free_slots(self):
        state = bot.empty_state()
        first = bot.add_deal(state, sample_deal("https://example.com/a"), TIMES, NOW)
        second = bot.add_deal(state, sample_deal("https://example.com/b"), TIMES, NOW)
        self.assertEqual(first["scheduled_for"], "2026-12-19T09:00:00+05:30")
        self.assertEqual(second["scheduled_for"], "2026-12-19T12:00:00+05:30")

    def test_scheduling_rolls_to_next_day(self):
        late = datetime(2026, 12, 19, 21, 30, tzinfo=IST)
        state = bot.empty_state()
        deal = bot.add_deal(state, sample_deal(), TIMES, late)
        self.assertEqual(deal["scheduled_for"], "2026-12-20T09:00:00+05:30")

    def test_select_due_and_pause(self):
        state = bot.empty_state()
        bot.add_deal(state, sample_deal(), TIMES, NOW)
        before = datetime(2026, 12, 19, 8, 59, tzinfo=IST)
        after = datetime(2026, 12, 19, 9, 1, tzinfo=IST)
        self.assertEqual(bot.select_due(state, before), [])
        self.assertEqual(len(bot.select_due(state, after)), 1)
        state["paused"] = True
        self.assertEqual(bot.select_due(state, after), [])

    def test_post_due_moves_deal_to_posted(self):
        api, cfg, store = FakeAPI(), make_config(), make_store()
        bot.add_deal(store.state, sample_deal(), TIMES, NOW)
        posted = bot.post_due_deals(
            api, cfg, store, now=datetime(2026, 12, 19, 9, 5, tzinfo=IST)
        )
        self.assertEqual(posted, [1])
        self.assertEqual(store.state["queue"], [])
        self.assertEqual(store.state["posted_urls"], ["https://example.com/fan"])
        self.assertEqual(api.messages[0][0], "-1001234567890")

    def _queued(self, state, deal_id, title, slot, **extra):
        deal = {"id": deal_id, "title": title, "price": 299.0, "mrp": 599.0,
                "url": f"https://example.com/{deal_id}",
                "scheduled_for": slot}
        deal.update(extra)
        state["queue"].append(deal)
        return deal

    def test_purge_reschedules_compactly_no_gaps(self):
        # 2026-12-19 bug: purge 09/12 occupants teesesthe first deal
        # 15:00 lone undipoyindi. Ippudu earliest slots ki compact.
        state = bot.empty_state()
        self._queued(state, 1, "Picwish Subscription",
                     "2026-12-19T09:00:00+05:30", merchant="Picwish")
        self._queued(state, 2, "DreamHost Hosting",
                     "2026-12-19T12:00:00+05:30", merchant="DreamHost")
        self._queued(state, 3, "Bluetooth Speaker",
                     "2026-12-19T15:00:00+05:30")
        self._queued(state, 4, "Hair Dryer",
                     "2026-12-19T18:00:00+05:30")
        removed = bot.purge_queue(state, post_times=TIMES, now=NOW)
        self.assertEqual([d["id"] for d in removed], [1, 2])
        self.assertEqual(
            [d["scheduled_for"] for d in state["queue"]],
            ["2026-12-19T09:00:00+05:30", "2026-12-19T12:00:00+05:30"])

    def test_catch_up_missed_slot_posts_one_immediately(self):
        # 10:54 manual run: 09:00 slot miss ayyindi, first deal 15:00.
        # Catch-up ga okkati immediate post, migilinavi future slots.
        api, cfg, store = FakeAPI(), make_config(), make_store()
        self._queued(store.state, 1, "Speaker", "2026-12-19T15:00:00+05:30")
        self._queued(store.state, 2, "Dryer", "2026-12-19T18:00:00+05:30")
        self._queued(store.state, 3, "Shoes", "2026-12-19T21:00:00+05:30")
        now = datetime(2026, 12, 19, 10, 54, tzinfo=IST)
        posted = bot.post_due_deals(api, cfg, store, now=now)
        self.assertEqual(posted, [1])
        self.assertEqual(
            [d["scheduled_for"] for d in store.state["queue"]],
            ["2026-12-19T12:00:00+05:30", "2026-12-19T15:00:00+05:30"])

    def test_no_catch_up_when_slot_already_posted(self):
        # 09:00 post ayipoyindi; 10:54 run 12:00 deal ni early post
        # cheyyakudadhu.
        api, cfg, store = FakeAPI(), make_config(), make_store()
        store.state["posted_deals"] = [{
            "id": 0, "title": "Old",
            "telegram_posted_at": "2026-12-19T09:01:00+05:30"}]
        self._queued(store.state, 1, "Speaker", "2026-12-19T12:00:00+05:30")
        now = datetime(2026, 12, 19, 10, 54, tzinfo=IST)
        self.assertEqual(bot.post_due_deals(api, cfg, store, now=now), [])
        self.assertEqual(store.state["queue"][0]["scheduled_for"],
                         "2026-12-19T12:00:00+05:30")

    def test_multiple_due_only_one_catch_up_no_burst(self):
        api, cfg, store = FakeAPI(), make_config(), make_store()
        self._queued(store.state, 1, "A", "2026-12-19T09:00:00+05:30")
        self._queued(store.state, 2, "B", "2026-12-19T12:00:00+05:30")
        self._queued(store.state, 3, "C", "2026-12-19T15:00:00+05:30")
        now = datetime(2026, 12, 19, 13, 30, tzinfo=IST)
        self.assertEqual(bot.post_due_deals(api, cfg, store, now=now), [1])
        self.assertEqual(
            [d["scheduled_for"] for d in store.state["queue"]],
            ["2026-12-19T15:00:00+05:30", "2026-12-19T18:00:00+05:30"])

    def test_fetch_queue_cap_total_not_per_run(self):
        # Queue lo already 4 unte cap 5 ki okkate add avvali; queue 13
        # varaku bloat avvakudadhu. Malli fetch chesthe 0 add.
        state = bot.empty_state()
        for i in range(1, 5):
            self._queued(state, i, f"Queued {i}",
                         f"2026-12-19T{6 + 3 * i:02d}:00:00+05:30")
        state["next_id"] = 5
        cands = [{
            "title": f"Speaker {i}", "price": 320, "mrp": 999,
            "url": f"https://clnk.in/s{i}", "merchant": "Flipkart",
            "category": "Music", "source": "cuelinks",
            "require_discount": True, "percent_off": 68,
        } for i in range(5)]
        report = bot.process_candidates(state, cands, TIMES, NOW, limit=5)
        self.assertEqual(report["queued"], 1)
        self.assertEqual(len(state["queue"]), 5)
        self.assertEqual(report["queue_before"], 4)
        self.assertEqual(report["queue_cap"], 5)
        again = bot.process_candidates(state, cands, TIMES, NOW, limit=5)
        self.assertEqual(again["queued"], 0)
        self.assertEqual(len(state["queue"]), 5)


class AuthorizationTests(unittest.TestCase):
    def _update(self, user_id, text):
        return {"message": {"chat": {"id": 999}, "from": {"id": user_id}, "text": text}}

    def test_owner_can_add_stranger_cannot(self):
        api, cfg, store = FakeAPI(), make_config(), make_store()
        add_text = "/add Fan | 299 | 599 | https://example.com/fan | - | note"
        result = bot.handle_message(api, cfg, store, self._update(222, add_text), now=NOW)
        self.assertEqual(result, "unauthorized")
        self.assertEqual(store.state["queue"], [])
        result = bot.handle_message(api, cfg, store, self._update(111, add_text), now=NOW)
        self.assertEqual(result, "added")
        self.assertEqual(len(store.state["queue"]), 1)

    def test_pause_resume_remove(self):
        api, cfg, store = FakeAPI(), make_config(), make_store()
        bot.add_deal(store.state, sample_deal(), TIMES, NOW)
        self.assertEqual(
            bot.handle_message(api, cfg, store, self._update(111, "/pause"), now=NOW),
            "paused",
        )
        self.assertTrue(store.state["paused"])
        self.assertEqual(
            bot.handle_message(api, cfg, store, self._update(111, "/remove 1"), now=NOW),
            "removed",
        )
        self.assertEqual(store.state["queue"], [])


class JoinRequestTests(unittest.TestCase):
    def _update(self, chat_id=-1001234567890, username=None):
        return {
            "chat_join_request": {
                "chat": {"id": chat_id, "username": username},
                "from": {"id": 555},
                "user_chat_id": 777,
            }
        }

    def test_approves_our_channel(self):
        api = FakeAPI()
        approved = bot.handle_join_request(api, make_config(), self._update())
        self.assertTrue(approved)
        self.assertEqual(api.approvals, [(-1001234567890, 555)])

    def test_ignores_other_chat(self):
        api = FakeAPI()
        approved = bot.handle_join_request(api, make_config(), self._update(chat_id=-999))
        self.assertFalse(approved)
        self.assertEqual(api.approvals, [])

    def test_auto_approve_off(self):
        api = FakeAPI()
        approved = bot.handle_join_request(
            api, make_config(auto_approve=False), self._update()
        )
        self.assertFalse(approved)
        self.assertEqual(api.approvals, [])

    def test_welcome_sent_before_approve(self):
        api = FakeAPI()
        cfg = make_config(welcome_text="Welcome!")
        self.assertTrue(bot.handle_join_request(api, cfg, self._update()))
        self.assertEqual(api.messages[0][0], 777)
        self.assertEqual(len(api.approvals), 1)


class ConfigTests(unittest.TestCase):
    def test_post_times_parsing(self):
        self.assertEqual(
            bot.parse_post_times("21:00,09:00"), [(9, 0), (21, 0)]
        )
        with self.assertRaises(ValueError):
            bot.parse_post_times("25:00")

    def test_env_config_no_secrets_needed(self):
        cfg = bot.Config.from_env({"POST_TIMES_IST": "10:00,20:00"})
        self.assertEqual(cfg.post_times, [(10, 0), (20, 0)])
        self.assertEqual(cfg.bot_token, "")


if __name__ == "__main__":
    unittest.main()
