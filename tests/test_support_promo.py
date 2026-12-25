import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bot

NOW = datetime(2026, 12, 26, 9, 0, tzinfo=bot.IST)

def state(last=None, deals=3):
    return {"posted_deals": [{}] * deals, "last_support_promo_at": last}

def test_due_only_amid_deal_posts():
    assert bot.support_promo_due(state(), NOW, 1)
    assert not bot.support_promo_due(state(), NOW, 0)
    assert not bot.support_promo_due(state(deals=2), NOW, 1)

def test_three_day_cap():
    recent = (NOW - timedelta(days=2, hours=23)).isoformat()
    old = (NOW - timedelta(days=3)).isoformat()
    assert not bot.support_promo_due(state(recent), NOW, 1)
    assert bot.support_promo_due(state(old), NOW, 1)

def test_post_updates_state_once():
    sent = []
    api = SimpleNamespace(send_message=lambda chat, text: sent.append((chat, text)))
    store = SimpleNamespace(state=state(), save=lambda: None)
    config = SimpleNamespace(channel_id="@JKDealsTelugu")
    assert bot.maybe_post_support_promo(api, config, store, NOW, 1)
    assert not bot.maybe_post_support_promo(api, config, store, NOW, 1)
    assert len(sent) == 1 and "@JKDealsTelugu" in sent[0][1]
