import json
import time
from dataclasses import asdict

from order_executor import OrderRequest
from risk_manager import RiskManager
from scheduler import Scheduler
from tests.test_core import PRICES, make


def test_fire_at_is_respected(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    t = time.time() + 1.5
    r = ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 10}, leverage=2), fire_at=t)
    assert r[0].ok and t - 0.01 <= r[0].submitted_at < t + 1.0


def _wait(db, sid, secs=8):
    end = time.time() + secs
    while time.time() < end:
        row = db.query("SELECT * FROM scheduled_orders WHERE id=?", (sid,))[0]
        if row["status"] not in ("PENDING", "RUNNING"):
            return row
        time.sleep(0.1)
    return row


def test_scheduler_executes_at_time(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    req = OrderRequest("OPEN_SHORT", "BTC/USDT:USDT", amounts={"bybit": 20}, leverage=3)
    fire = time.time() + 1.0
    sid = db.add_schedule("paper", fire, json.dumps(asdict(req)), "test")
    Scheduler(db, lambda m: ex)._tick()
    row = _wait(db, sid)
    assert row["status"] == "DONE", row
    res = json.loads(row["result"])[0]
    assert fire - 0.01 <= res["submitted_at"] < fire + 1.0
    assert len(pm.all_positions(force=True)) == 1


def test_missed_job_is_not_executed(tmp_path):
    s, db, mgr, risk, ex, pm = make(tmp_path)
    req = OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 10}, leverage=2)
    sid = db.add_schedule("paper", time.time() - 100, json.dumps(asdict(req)), "late")
    Scheduler(db, lambda m: ex)._tick()
    assert db.query("SELECT status FROM scheduled_orders WHERE id=?", (sid,))[0]["status"] == "MISSED"
    assert pm.all_positions(force=True) == []


def test_cancel_and_single_claim(tmp_path):
    s, db, mgr, risk, ex, pm = make(tmp_path)
    a = db.add_schedule("paper", time.time() + 60, "{}", "x")
    assert db.cancel_schedule(a) and not db.cancel_schedule(a)
    b = db.add_schedule("paper", time.time() + 60, "{}", "y")
    assert db.claim_schedule(b) and not db.claim_schedule(b)


def test_ui_limits_override_env(tmp_path):
    s, db, mgr, risk, ex, pm = make(tmp_path)
    db.kv_set("limit_max_order_usdt", "5")
    assert RiskManager(s, db, "paper").lim("max_order_usdt") == 5.0
    r = ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 10}, leverage=2))
    assert r[0].status == "REJECTED_PRE_TRADE"
