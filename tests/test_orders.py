import json
import time

from order_executor import OrderRequest
from scheduler import Scheduler
from tests.test_core import PRICES, make


def _open_long(ex, usdt=100, lev=10, **kw):
    return ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": usdt}, leverage=lev, **kw))[0]


def test_limit_close_rests_then_fills(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    assert _open_long(ex).ok
    r = ex.close_position("okx", "BTC/USDT:USDT", "long", "limit", 51_000.0)
    assert r.status == "VERIFIED_OPEN" and len(pm.all_positions(force=True)) == 1
    orders = pm.open_orders(force=True)
    assert len(orders) == 1 and orders[0]["reduce_only"] and orders[0]["price"] == 51_000.0
    PRICES["BTC/USDT:USDT"] = 51_200.0
    assert pm.all_positions(force=True) == []  # limit close filled once price crossed


def test_limit_close_marketable_fills_now(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    _open_long(ex)
    r = ex.close_position("okx", "BTC/USDT:USDT", "long", "limit", 49_000.0)  # sell limit below market = fills now
    assert r.ok and r.status == "VERIFIED_FILLED" and pm.all_positions(force=True) == []


def test_limit_close_needs_price(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    _open_long(ex)
    assert ex.close_position("okx", "BTC/USDT:USDT", "long", "limit", None).status == "REJECTED_PRE_TRADE"


def test_cancel_pending_order_verified(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    r = _open_long(ex, usdt=10, lev=2, order_type="limit", price=45_000.0)
    assert r.status == "VERIFIED_OPEN"
    c = ex.cancel_order("okx", "BTC/USDT:USDT", r.order_id)
    assert c.status == "VERIFIED_CANCELED" and c.ok
    assert pm.open_orders(force=True) == []
    PRICES["BTC/USDT:USDT"] = 44_000.0
    assert pm.all_positions(force=True) == []  # cancelled order must never fill


def test_cancel_filled_order_reports_already_filled(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    r = _open_long(ex, usdt=10, lev=2, order_type="limit", price=49_000.0)
    PRICES["BTC/USDT:USDT"] = 48_000.0
    pm.all_positions(force=True)  # fills it
    c = ex.cancel_order("okx", "BTC/USDT:USDT", r.order_id)
    assert c.status == "ALREADY_FILLED" and not c.ok


def _run_job(db, ex, payload, delay=0.8):
    fire = time.time() + delay
    sid = db.add_schedule("paper", fire, json.dumps(payload), "t")
    Scheduler(db, lambda m: ex)._tick()
    end = time.time() + 8
    while time.time() < end:
        row = db.query("SELECT * FROM scheduled_orders WHERE id=?", (sid,))[0]
        if row["status"] not in ("PENDING", "RUNNING"):
            return row, fire
        time.sleep(0.1)
    return row, fire


def test_scheduled_market_close(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    _open_long(ex)
    row, fire = _run_job(db, ex, {"kind": "close", "exchange": "okx", "symbol": "BTC/USDT:USDT", "side": "long", "order_type": "market"})
    assert row["status"] == "DONE", row
    assert json.loads(row["result"])[0]["submitted_at"] >= fire - 0.01
    assert pm.all_positions(force=True) == []


def test_scheduled_cancel(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    r = _open_long(ex, usdt=10, lev=2, order_type="limit", price=45_000.0)
    row, _ = _run_job(db, ex, {"kind": "cancel", "exchange": "okx", "symbol": "BTC/USDT:USDT", "order_id": r.order_id})
    assert row["status"] == "DONE" and pm.open_orders(force=True) == []
