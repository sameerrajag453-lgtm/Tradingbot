import pytest

from config import EXCHANGES, Settings
from database import Database
from exchange_manager import ExchangeManager
from order_executor import OrderExecutor, OrderRequest
from position_manager import PositionManager
from risk_manager import RiskError, RiskManager

PRICES = {"BTC/USDT:USDT": 50_000.0}


def price_fn(ex, sym):
    return PRICES[sym]


def make(tmp_path, **kw):
    s = Settings(db_path=str(tmp_path / "t.db"), max_order_usdt=100, max_daily_loss_usdt=50, **kw)
    db = Database(s.db_path)
    mgr = ExchangeManager(s, db, "paper", price_fn=price_fn, funding_fn=lambda e, s_: {"rate": 0.0001, "next": None})
    mgr.connect_all()
    risk = RiskManager(s, db, "paper")
    return s, db, mgr, risk, OrderExecutor(mgr, risk, db, s), PositionManager(mgr)


def test_exactly_nine_exchanges():
    assert len(EXCHANGES) == 9
    assert set(EXCHANGES) == {"gateio", "mexc", "binance", "okx", "bybit", "bitget", "bingx", "kucoin", "coinex"}


def test_paper_open_close_roundtrip(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    r = ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 100, "bybit": 50}, leverage=10))
    assert all(x.ok for x in r), [x.message for x in r]
    pos = pm.all_positions(force=True)
    assert {p["exchange"] for p in pos} == {"okx", "bybit"}
    okx = next(p for p in pos if p["exchange"] == "okx")
    assert okx["side"] == "long" and abs(okx["size_base"] - 0.02) < 1e-9
    PRICES["BTC/USDT:USDT"] = 51_000.0
    assert next(p for p in pm.all_positions(force=True) if p["exchange"] == "okx")["upnl"] == pytest.approx(20.0)
    c = ex.execute(OrderRequest("CLOSE_LONG", "BTC/USDT:USDT", exchanges=["okx"]))
    assert c[0].ok and pm.all_positions(force=True, exchanges=["okx"]) == []
    assert db.realized_today("paper") == pytest.approx(20.0)


def test_close_all(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    ex.execute(OrderRequest("OPEN_SHORT", "BTC/USDT:USDT", amounts={"gateio": 20, "kucoin": 20}, leverage=5))
    res = pm.close_all(ex)
    assert len(res) == 2 and all(r.ok for r in res)
    assert pm.all_positions(force=True) == []


def test_duplicate_blocked(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    req = OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 10}, leverage=2)
    assert ex.execute(req)[0].ok
    assert ex.execute(req)[0].status == "DUPLICATE"


def test_risk_limits(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    assert ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 101}, leverage=2))[0].status == "REJECTED_PRE_TRADE"
    assert ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 10}, leverage=999))[0].status == "REJECTED_PRE_TRADE"
    r = ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 10}, leverage=2, stop_loss=60_000))
    assert r[0].status == "REJECTED_PRE_TRADE"  # SL above entry for a long


def test_kill_switch_blocks_open_but_not_close(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    assert ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 10}, leverage=2))[0].ok
    risk.set_kill_switch(True)
    assert ex.execute(OrderRequest("OPEN_SHORT", "BTC/USDT:USDT", amounts={"bybit": 10}, leverage=2))[0].status == "REJECTED_PRE_TRADE"
    assert ex.execute(OrderRequest("CLOSE_LONG", "BTC/USDT:USDT", exchanges=["okx"]))[0].ok
    assert RiskManager(s, db, "paper").kill_switch_active()  # persisted


def test_daily_loss_limit(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 100}, leverage=20))
    PRICES["BTC/USDT:USDT"] = 47_000.0  # big loss
    ex.execute(OrderRequest("CLOSE_LONG", "BTC/USDT:USDT", exchanges=["okx"]))
    assert db.realized_today("paper") < -50
    r = ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"bybit": 10}, leverage=2))
    assert "daily loss" in r[0].message.lower()


def test_stop_loss_triggers_in_paper(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    r = ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 100}, leverage=10, stop_loss=49_000, take_profit=55_000))
    assert r[0].ok and "SL confirmed" in r[0].message
    PRICES["BTC/USDT:USDT"] = 48_900.0
    assert pm.all_positions(force=True) == []


def test_limit_order_rests_then_fills(tmp_path):
    PRICES["BTC/USDT:USDT"] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    r = ex.execute(OrderRequest("OPEN_LONG", "BTC/USDT:USDT", amounts={"okx": 10}, leverage=2, order_type="limit", price=49_000))
    assert r[0].status == "VERIFIED_OPEN"
    PRICES["BTC/USDT:USDT"] = 48_900.0
    assert len(pm.all_positions(force=True)) == 1


def test_unconfigured_live_is_not_connected(tmp_path, monkeypatch):
    for k in list(__import__("os").environ):
        if k.endswith("_API_KEY") or k.endswith("_API_SECRET"):
            monkeypatch.delenv(k)
    s = Settings(db_path=str(tmp_path / "t.db"))
    mgr = ExchangeManager(s, Database(s.db_path), "live")
    mgr.connect_all()
    assert all(v["state"] == "NOT_CONFIGURED" for v in mgr.status.values())


def test_validate_open_rejects_insufficient_balance(tmp_path):
    s, db, mgr, risk, ex, pm = make(tmp_path)
    with pytest.raises(RiskError):
        risk.validate_open(usdt=50, leverage=2, free_balance=10, unrealized=0, order_type="market", price=None,
                           ref_price=100, side="buy")
