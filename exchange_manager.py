"""Owns one adapter per exchange, honest connection status, safe reconnects and cached snapshots."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from config import EXCHANGES, Settings, credentials, has_credentials
from database import Database
from exchanges import ADAPTERS, PaperAdapter
from exchanges.base import AdapterError

MODES = ("paper", "testnet", "live")


class ExchangeManager:
    def __init__(self, settings: Settings, db: Database, mode: str = "paper", price_fn=None, funding_fn=None):
        assert mode in MODES
        self.settings, self.db, self.mode = settings, db, mode
        self._price_fn, self._funding_fn = price_fn, funding_fn
        self.adapters: dict = {}
        self.status: dict = {}
        self._cache: dict = {}
        self._lock = threading.Lock()
        if mode == "paper" and price_fn is None:
            from market_data import PublicMarketData

            md = PublicMarketData()
            self._price_fn, self._funding_fn = md.price, md.funding

    # ---- connection ----
    def _set(self, ex, state, msg=""):
        prev = self.status.get(ex, {})
        ok = state in ("PAPER", "TESTNET_CONNECTED", "LIVE_CONNECTED")
        self.status[ex] = {"state": state, "message": msg, "checked": time.time(), "last_ok": time.time() if ok else prev.get("last_ok")}

    def connect(self, ex: str):
        meta = EXCHANGES[ex]
        try:
            if self.mode == "paper":
                self.adapters[ex] = PaperAdapter(ex, self.db, self._price_fn, self._funding_fn, symbols=[],
                                                 start_balance=self.settings.paper_start_balance,
                                                 fee_rate=self.settings.paper_fee_rate)
                self._set(ex, "PAPER", "Simulated account, real public prices")
                return
            testnet = self.mode == "testnet"
            if not has_credentials(ex, testnet):
                self._set(ex, "NOT_CONFIGURED", "API credentials missing (see README)")
                return
            ad = ADAPTERS[ex](ex, testnet=testnet, **credentials(ex, testnet))
            ok, msg = ad.test_connection()
            self.adapters[ex] = ad
            if ok:  # LIVE CONNECTED only after a real authenticated call succeeded
                self._set(ex, "TESTNET_CONNECTED" if testnet else "LIVE_CONNECTED", msg)
            else:
                self._set(ex, "ERROR", msg)
        except ModuleNotFoundError as e:
            self._set(ex, "ERROR", f"Missing dependency: {e}")
        except AdapterError as e:
            self._set(ex, "ERROR", str(e))
        except Exception as e:
            self._set(ex, "ERROR", f"{type(e).__name__}: {e}")

    def connect_all(self):
        with ThreadPoolExecutor(max_workers=len(EXCHANGES)) as pool:
            list(pool.map(self.connect, EXCHANGES))

    def reconnect(self, ex: str):
        self._cache.clear()
        self.adapters.pop(ex, None)
        self.connect(ex)

    def is_ready(self, ex: str) -> bool:
        return self.status.get(ex, {}).get("state") in ("PAPER", "TESTNET_CONNECTED", "LIVE_CONNECTED")

    def get_ready_adapter(self, ex: str):
        if not self.is_ready(ex):
            raise AdapterError(f"{EXCHANGES[ex]['name']} is not connected ({self.status.get(ex, {}).get('state', 'UNKNOWN')})")
        return self.adapters[ex]

    # ---- snapshots (cached to respect rate limits) ----
    def snapshot(self, force: bool = False, ttl: float = 5.0) -> dict:
        with self._lock:
            hit = self._cache.get("snap")
            if hit and not force and time.time() - hit[0] < ttl:
                return hit[1]

        def one(ex):
            if not self.is_ready(ex):
                return ex, {"balance": None, "positions": [], "orders": [], "orders_error": None, "error": self.status.get(ex, {}).get("message")}
            try:
                ad = self.adapters[ex]
                bal, pos = ad.fetch_balance(), ad.fetch_positions()
                try:
                    ords, oerr = ad.fetch_open_orders(), None
                except Exception as e:  # pending-order listing failing must not mark the exchange as down
                    ords, oerr = [], str(e)
                if self.status.get(ex):
                    self.status[ex]["last_ok"] = time.time()
                return ex, {"balance": bal, "positions": pos, "orders": ords, "orders_error": oerr, "error": None}
            except Exception as e:
                self._set(ex, "ERROR", f"Disconnected/failed: {e}")  # visible, and Reconnect button recovers it
                return ex, {"balance": None, "positions": [], "orders": [], "orders_error": None, "error": str(e)}

        with ThreadPoolExecutor(max_workers=len(EXCHANGES)) as pool:
            snap = dict(pool.map(one, EXCHANGES))
        with self._lock:
            self._cache["snap"] = (time.time(), snap)
        return snap
