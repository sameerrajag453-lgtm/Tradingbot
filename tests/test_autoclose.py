import threading
import time

from autoclose import AutoCloseService, validate_cfg
from database import Database
from exchanges.base import OrderUnknown
from order_executor import OrderRequest
from tests.test_core import PRICES, make

SYM = "BTC/USDT:USDT"


def svc(db, ex):
    return AutoCloseService(db, lambda m: ex)


def open_long(ex, cfg=None, amounts=None, usdt=100, **kw):
    return ex.execute(OrderRequest("OPEN_LONG", SYM, amounts=amounts or {"okx": usdt}, leverage=10, auto_close=cfg, **kw))


def due(db, sid):
    db.update_auto_close(sid, fire_at=time.time() - 1)


def setup(tmp_path):
    PRICES[SYM] = 50_000.0
    return make(tmp_path)


def test_duration_counts_from_fill_and_closes(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    t0 = time.time()
    r = open_long(ex, {"method": "duration", "seconds": 300})[0]
    assert r.ok and "armed" in r.message.lower()
    ac = db.auto_closes()[0]
    assert ac["status"] == "ARMED" and t0 + 300 <= ac["fire_at"] <= time.time() + 300
    due(db, ac["id"])
    svc(db, ex).tick(sync=True)
    ac = db.auto_closes()[0]
    assert ac["status"] == "DONE", ac
    assert pm.all_positions(force=True) == []
    t = db.trades()[0]
    assert t["status"] == "CLOSED" and t["close_reason"] == "SCHEDULED"


def test_fixed_time_close(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    r = open_long(ex, {"method": "fixed", "at": time.time() + 60})[0]
    assert r.ok
    ac = db.auto_closes()[0]
    assert abs(ac["fire_at"] - (time.time() + 60)) < 5
    due(db, ac["id"])
    svc(db, ex).tick(sync=True)
    assert db.auto_closes()[0]["status"] == "DONE" and pm.all_positions(force=True) == []


def test_invalid_schedule_rejected(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    assert open_long(ex, {"method": "duration", "seconds": 1})[0].status == "REJECTED_PRE_TRADE"
    assert open_long(ex, {"method": "fixed", "at": time.time() - 5})[0].status == "REJECTED_PRE_TRADE"
    assert validate_cfg({"method": "x"}) and validate_cfg(None) is None


def test_manual_close_cancels_schedule(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    open_long(ex, {"method": "duration", "seconds": 300})
    assert ex.close_position("okx", SYM, "long").ok
    assert db.auto_closes()[0]["status"] == "CANCELED"
    assert db.trades()[0]["close_reason"] == "MANUAL"
    svc(db, ex).tick(sync=True)  # nothing left to execute
    assert [o for o in db.recent_orders() if o["action"] == "CLOSE_LONG"].__len__() == 1


def test_sl_and_tp_cancel_schedule(tmp_path):
    for name, new_px, want in (("sl", 48_900.0, "SL"), ("tp", 52_000.0, "TP")):
        s, db, mgr, risk, ex, pm = setup(tmp_path / name)
        open_long(ex, {"method": "duration", "seconds": 300}, stop_loss=49_000, take_profit=51_500)
        PRICES[SYM] = new_px
        pm.all_positions(force=True)  # paper engine triggers the stop/target
        db.update_trade(db.trades()[0]["id"], opened_at=time.time() - 30)
        mgr._cache.clear()
        svc(db, ex).reconcile()
        t = db.trades()[0]
        assert t["status"] == "CLOSED" and t["close_reason"] == want, t
        assert db.auto_closes()[0]["status"] == "CANCELED"


def test_duplicate_schedule_prevented_and_independent_positions(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    open_long(ex, {"method": "duration", "seconds": 300})
    r = open_long(ex, {"method": "duration", "seconds": 900}, usdt=60)[0]
    assert "NOT created" in r.message
    assert len([a for a in db.auto_closes() if a["status"] == "ARMED"]) == 1
    open_long(ex, {"method": "duration", "seconds": 300}, amounts={"bybit": 50, "gateio": 50})
    acs = [a for a in db.auto_closes() if a["status"] == "ARMED"]
    assert len(acs) == 3 and len({a["exchange"] for a in acs}) == 3
    due(db, [a for a in acs if a["exchange"] == "bybit"][0]["id"])
    svc(db, ex).tick(sync=True)
    assert {p["exchange"] for p in pm.all_positions(force=True)} == {"okx", "gateio"}


def test_restart_recovery(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    open_long(ex, {"method": "duration", "seconds": 300})
    due(db, db.auto_closes()[0]["id"])
    db2 = Database(s.db_path)  # a "new process" reading the same persistent file
    svc(db2, ex).tick(sync=True)
    assert db2.auto_closes()[0]["status"] == "DONE" and pm.all_positions(force=True) == []


def test_concurrent_executors_close_only_once(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    open_long(ex, {"method": "duration", "seconds": 300})
    due(db, db.auto_closes()[0]["id"])
    ts = [threading.Thread(target=lambda: svc(db, ex).tick(sync=True)) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    closes = [o for o in db.recent_orders() if o["action"] == "CLOSE_LONG" and o["status"] == "VERIFIED_FILLED"]
    assert len(closes) == 1 and db.auto_closes()[0]["status"] == "DONE"


def test_unknown_result_is_not_resubmitted_and_reconciles(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    open_long(ex, {"method": "duration", "seconds": 300})
    ad = mgr.adapters["okx"]
    real = ad.create_order

    def boom(*a, **k):
        raise OrderUnknown("timeout")
    ad.create_order = boom
    due(db, db.auto_closes()[0]["id"])
    sv = svc(db, ex)
    sv.tick(sync=True)
    assert db.auto_closes()[0]["status"] == "UNVERIFIED"
    n = len([o for o in db.recent_orders() if o["action"] == "CLOSE_LONG"])
    sv.tick(sync=True)
    sv.tick(sync=True)
    assert len([o for o in db.recent_orders() if o["action"] == "CLOSE_LONG"]) == n  # never blindly resubmitted
    ad.create_order = real
    real(SYM, "sell", 0.02, "market", None, True)  # the "lost" order actually executed on the exchange
    mgr._cache.clear()
    sv.reconcile()
    assert db.auto_closes()[0]["status"] == "DONE" and db.trades()[0]["status"] == "CLOSED"


def test_limit_entry_arms_after_fill_and_fixed_expiry(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    r = open_long(ex, {"method": "duration", "seconds": 300}, usdt=10, order_type="limit", price=49_000.0)[0]
    assert r.status == "VERIFIED_OPEN"
    assert db.auto_closes()[0]["status"] == "WAITING_FILL" and db.trades()[0]["status"] == "PENDING_FILL"
    PRICES[SYM] = 48_800.0
    pm.all_positions(force=True)  # order fills
    mgr._cache.clear()
    sv = svc(db, ex)
    sv.reconcile()
    ac = db.auto_closes()[0]
    assert db.trades()[0]["status"] == "OPEN" and ac["status"] == "ARMED" and ac["fire_at"] > time.time() + 290
    # fixed time passes before an entry fills -> entry cancelled, schedule expires
    s, db, mgr, risk, ex, pm = setup(tmp_path / "b")
    open_long(ex, {"method": "fixed", "at": time.time() + 60}, usdt=10, order_type="limit", price=40_000.0)
    db.update_auto_close(db.auto_closes()[0]["id"], fire_at=time.time() - 1)
    mgr._cache.clear()
    svc(db, ex).reconcile()
    assert db.auto_closes()[0]["status"] == "EXPIRED" and pm.open_orders(force=True) == []


def test_partial_close_then_schedule_closes_remaining_only(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    open_long(ex, {"method": "duration", "seconds": 300})
    mgr.adapters["okx"].create_order(SYM, "sell", 0.005, "market", None, True)
    due(db, db.auto_closes()[0]["id"])
    svc(db, ex).tick(sync=True)
    close = [o for o in db.recent_orders() if o["action"] == "CLOSE_LONG"][0]
    assert abs(close["amount"] - 0.015) < 1e-9 and pm.all_positions(force=True) == []


def test_closed_elsewhere_never_opens_opposite_position(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    open_long(ex, {"method": "duration", "seconds": 300})
    mgr.adapters["okx"].create_order(SYM, "sell", 0.02, "market", None, True)  # closed on the exchange side
    due(db, db.auto_closes()[0]["id"])
    svc(db, ex).tick(sync=True)
    assert db.auto_closes()[0]["status"] == "DONE_NO_POSITION"
    assert pm.all_positions(force=True) == []  # no short was opened
    assert [o for o in db.recent_orders() if o["action"] == "CLOSE_LONG"] == []


def test_trade_history_pnl_and_fees(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    open_long(ex)
    PRICES[SYM] = 51_000.0
    ex.close_position("okx", SYM, "long")
    t = db.trades()[0]
    assert t["status"] == "CLOSED" and abs(t["realized_pnl"] - 20.0) < 1e-6 and t["fees"] > 0 and t["exit_price"] == 51_000.0


def test_new_risk_limits(tmp_path):
    s, db, mgr, risk, ex, pm = setup(tmp_path)
    db.kv_set("limit_max_position_notional", "500")
    assert "Position size" in open_long(ex, usdt=100)[0].message  # 100 x 10 = 1000 > 500
    db.kv_set("limit_max_position_notional", "10000")
    db.kv_set("limit_per_trade_risk_pct", "0.5")  # 0.5% of 10,000 = 50 < 100 margin at risk
    assert "per-trade" in open_long(ex, usdt=100)[0].message
    db.kv_set("limit_per_trade_risk_pct", "2")
    db.kv_set("limit_max_open_positions", "1")
    assert open_long(ex, usdt=10)[0].ok
    assert "Max open positions" in open_long(ex, usdt=10, amounts={"bybit": 10})[0].message
    db.kv_set("limit_max_open_positions", "10")
    db.kv_set("peak_equity_paper", "1000000")  # equity is far below the recorded peak
    assert "drawdown" in open_long(ex, usdt=10, amounts={"gateio": 10})[0].message.lower()
