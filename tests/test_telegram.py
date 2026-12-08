from order_executor import ExecResult, OrderExecutor, OrderRequest
from telegram_notifier import TelegramNotifier
from tests.test_core import PRICES, make


def wired(tmp_path):
    s, db, mgr, risk, ex, pm = make(tmp_path)
    sent = []
    n = TelegramNotifier(db, sender=sent.append, blocking=True)
    return db, OrderExecutor(mgr, risk, db, s, notifier=n), pm, sent, n


def test_alert_on_paper_open_and_close(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    db, ex, pm, sent, n = wired(tmp_path)
    ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 100}, leverage=10))
    assert len(sent) == 1 and "OPEN LONG - PAPER" in sent[0] and "BTC/USDT:USDT" in sent[0] and "Leverage: 10x" in sent[0]
    pm.close_all(ex)
    assert len(sent) == 2 and "CLOSE LONG" in sent[1]


def test_no_alert_for_rejected_or_duplicate(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    db, ex, pm, sent, n = wired(tmp_path)
    ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 5000}, leverage=2))  # over max size
    assert sent == []
    req = OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 10}, leverage=2)
    ex.execute(req)
    ex.execute(req)  # duplicate
    assert len(sent) == 1


def test_toggle_off_and_live_problem_warning(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    db, ex, pm, sent, n = wired(tmp_path)
    db.kv_set("tg_paper", "0")
    ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 10}, leverage=2))
    assert sent == []
    n.notify_result("live", ExecResult("bybit", "OPEN_LONG", "UNVERIFIED", "not found on exchange"), "BTC/USDT:USDT", 3)
    assert len(sent) == 1 and "ORDER PROBLEM" in sent[0] and "LIVE" in sent[0]


def test_disabled_without_config(tmp_path, monkeypatch):
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(k, raising=False)
    assert TelegramNotifier(None).enabled is False
    ok, msg = TelegramNotifier(None).send("x")
    assert ok is False and "not configured" in msg


def test_token_is_cleaned(monkeypatch):
    import os
    os.environ["TELEGRAM_BOT_TOKEN"] = '  "bot123456:ABCdef" '
    os.environ["TELEGRAM_CHAT_ID"] = " 987 "
    try:
        n = TelegramNotifier(None)
        assert n.token == "123456:ABCdef" and n.chat_id == "987"
    finally:
        os.environ.pop("TELEGRAM_BOT_TOKEN"); os.environ.pop("TELEGRAM_CHAT_ID")


def test_bot_id_as_chat_id_is_caught():
    import os
    os.environ["TELEGRAM_BOT_TOKEN"] = "7234567890:AAHfake"
    os.environ["TELEGRAM_CHAT_ID"] = "7234567890"
    try:
        ok, msg = TelegramNotifier(None).send("x", blocking=True)
        assert ok is False and "BOT's own number" in msg
    finally:
        os.environ.pop("TELEGRAM_BOT_TOKEN"); os.environ.pop("TELEGRAM_CHAT_ID")
