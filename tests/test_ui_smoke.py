"""Runs every dashboard page against a fake `streamlit` so import/NameError/key errors are caught without a browser.
This does NOT check how the pages look."""
import contextlib
import os
import runpy
import sys
import types

from exchange_manager import ExchangeManager
from tests.test_core import PRICES, make

SYM = "BTC/USDT:USDT"


class SS(dict):
    __getattr__ = dict.get

    def __setattr__(self, k, v):
        self[k] = v


class Fake:
    def __init__(self, ss=None):
        self.session_state = ss if ss is not None else SS()
        self.secrets = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    sidebar = property(lambda self: self)
    cache_resource = staticmethod(lambda f=None, **k: (f if f else (lambda g: g)))
    fragment = staticmethod(lambda f=None, **k: (f if f else (lambda g: g)))

    def _key(self, key, default):
        return self.session_state.get(key, default) if key else default

    def radio(self, label, options, index=0, key=None, **k):
        options = list(options)
        return self._key(key, options[index])

    def segmented_control(self, label, options, default=None, key=None, **k):
        return self._key(key, default)

    def selectbox(self, label, options, index=0, key=None, **k):
        options = list(options)
        return self._key(key, options[index] if options else None)

    def multiselect(self, label, options, default=None, key=None, **k):
        return self._key(key, default or [])

    def number_input(self, label, min_value=None, max_value=None, value=None, **k):
        return value if value is not None else (min_value or 0)

    def slider(self, label, min_value=0, max_value=100, value=0, **k):
        return value

    def text_input(self, label, value="", **k):
        return value

    def date_input(self, label, value=None, **k):
        return value

    def checkbox(self, label, value=False, **k):
        return value

    def toggle(self, label, value=False, **k):
        return value

    def pills(self, label, options, selection_mode="single", default=None, key=None, **k):
        return self._key(key, default or [])

    def empty(self):
        return self

    def button(self, *a, **k):
        return False

    def columns(self, spec, **k):
        return [Fake(self.session_state) for _ in range(spec if isinstance(spec, int) else len(spec))]

    def tabs(self, labels):
        return [Fake(self.session_state) for _ in labels]

    def container(self, **k):
        return self

    def expander(self, *a, **k):
        return self

    def popover(self, *a, **k):
        return self

    def spinner(self, *a, **k):
        return self

    def stop(self):
        raise SystemExit

    def rerun(self):
        raise SystemExit


class FakeMD:
    def price(self, ex, sym):
        return PRICES[SYM]

    def prices(self, ex, syms):
        return {s: PRICES[SYM] for s in syms}

    def ohlcv(self, *a, **k):
        return [], None

    def orderbook(self, *a, **k):
        return None

    def ticker(self, ex, sym):
        return {"last": PRICES[SYM], "pct": 1.84}


def _stub_plotly():
    try:
        import plotly.graph_objects  # noqa: F401
        return
    except ImportError:
        pass

    class Any:
        def __init__(self, *a, **k):
            pass

        def __getattr__(self, n):
            return lambda *a, **k: None

    go = types.ModuleType("plotly.graph_objects")
    for n in ("Figure", "Scatter", "Bar", "Candlestick"):
        setattr(go, n, Any)
    pl = types.ModuleType("plotly")
    pl.graph_objects = go
    sys.modules["plotly"], sys.modules["plotly.graph_objects"] = pl, go


@contextlib.contextmanager
def fake_streamlit(ss=None):
    _stub_plotly()
    fk = Fake(ss)
    mod = types.ModuleType("streamlit")
    mod.__dict__.update({n: getattr(fk, n) for n in dir(Fake) if not n.startswith("__")})
    mod.__getattr__ = lambda name: getattr(fk, name)
    mod.session_state, mod.sidebar = fk.session_state, fk
    old = {k: sys.modules.get(k) for k in ("streamlit", "ui.pages", "ui.dashboard", "ui.nav", "ui")}
    for k in ("ui.pages", "ui.dashboard", "ui.nav", "ui"):
        sys.modules.pop(k, None)
    sys.modules["streamlit"] = mod
    try:
        yield fk
    finally:
        for k, v in old.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def build_ctx(tmp_path):
    PRICES[SYM] = 50_000.0
    s, db, mgr, risk, ex, pm = make(tmp_path)
    from order_executor import OrderRequest
    from telegram_notifier import TelegramNotifier
    import time
    ex.execute(OrderRequest("OPEN_LONG", SYM, amounts={"okx": 100, "bybit": 50}, leverage=10, stop_loss=49_000, take_profit=52_000,
                            auto_close={"method": "duration", "seconds": 600}))
    ex.execute(OrderRequest("OPEN_SHORT", SYM, amounts={"gateio": 20}, leverage=5, order_type="limit", price=60_000.0))
    ex.close_position("bybit", SYM, "long")
    db.add_equity("paper", 90_000.0)
    db.add_equity("paper", 90_050.0)
    rt = types.SimpleNamespace(manager=lambda m: mgr, executor=lambda m: ex, notifier=TelegramNotifier(db))
    from zoneinfo import ZoneInfo
    ctx = types.SimpleNamespace(db=db, rt=rt, sched=types.SimpleNamespace(alive=True), md=FakeMD(), settings=s, mode="paper",
                                tzname="Asia/Karachi", TZ=ZoneInfo("Asia/Karachi"), notifier=rt.notifier, mgr=mgr, app_password="x")
    return ctx


def test_every_page_renders(tmp_path):
    ctx = build_ctx(tmp_path)
    with fake_streamlit():
        from ui import pages
        from ui.dashboard import dashboard
        for fn in (dashboard, pages.overview, lambda c: pages.trade_page(c, "paper"), lambda c: pages.trade_page(c, "live"), pages.exchanges_page,
                   pages.positions_page, pages.orders_page, pages.history_page, pages.risk_page, pages.settings_page):
            fn(ctx)
        ctx.mode = "testnet"
        pages.trade_page(ctx, "live")  # locked-state / testnet path (no keys -> adapters not ready, must not crash)


def test_app_script_runs_for_each_page(tmp_path):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.environ["DB_PATH"] = str(tmp_path / "ui.db")
    os.environ["EXTERNAL_WORKER"] = "1"
    try:
        for page in ("Dashboard", "Overview", "Live Trading", "Paper Trading", "Exchanges", "Positions", "Orders", "Trade History", "Risk Management", "Settings"):
            ss = SS(page=page)
            with fake_streamlit(ss):
                for k in ("app",):
                    sys.modules.pop(k, None)
                runpy.run_path(os.path.join(root, "app.py"))
    finally:
        os.environ.pop("DB_PATH", None)
        os.environ.pop("EXTERNAL_WORKER", None)
