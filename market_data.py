"""Public market data (no API keys needed). Used by paper mode for prices and for funding-rate display."""
from __future__ import annotations

import threading
import time

from config import EXCHANGES

_FALLBACK_CHAIN = ["okx", "bybit", "gateio", "bitget", "kucoin", "binance"]  # some hosts geo-block specific exchanges


class PublicMarketData:
    def __init__(self, cache_s: float = 3.0):
        self._clients: dict = {}
        self._cache: dict = {}
        self._lock = threading.Lock()
        self.cache_s = cache_s

    def _client(self, ex_id):
        import ccxt

        with self._lock:
            if ex_id not in self._clients:
                cls = getattr(ccxt, EXCHANGES[ex_id]["ccxt_id"])
                self._clients[ex_id] = cls({"enableRateLimit": True, "timeout": 5000, "options": {"defaultType": "swap"}})
            return self._clients[ex_id]

    def price(self, exchange_id: str, symbol: str) -> float:
        key = ("p", exchange_id, symbol)
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < self.cache_s:
            return hit[1]
        errs = []
        for ex in [exchange_id] + [e for e in _FALLBACK_CHAIN if e != exchange_id]:
            try:
                t = self._client(ex).fetch_ticker(symbol)
                px = float(t.get("last") or t["close"])
                self._cache[key] = (time.time(), px)
                return px
            except Exception as e:  # try next source
                errs.append(f"{ex}: {e}")
        raise RuntimeError("No public price source reachable: " + " | ".join(errs[:3]))

    def funding(self, exchange_id: str, symbol: str) -> dict:
        f = self._client(exchange_id).fetch_funding_rate(symbol)
        return {"rate": f.get("fundingRate"), "next": f.get("nextFundingTimestamp") or f.get("fundingTimestamp")}

    def prices(self, exchange_id: str, symbols: list[str]) -> dict[str, float]:
        """Latest prices for several symbols (one request when the exchange supports it)."""
        out: dict[str, float] = {}
        for ex in [exchange_id] + [e for e in _FALLBACK_CHAIN if e != exchange_id]:
            try:
                for s, t in self._client(ex).fetch_tickers(symbols).items():
                    px = t.get("last") or t.get("close")
                    if px:
                        out[s] = float(px)
                if all(s in out for s in symbols):
                    return out
            except Exception:
                pass
        for s in symbols:
            if s not in out:
                try:
                    out[s] = self.price(exchange_id, s)
                except Exception:
                    pass
        return out

    def ohlcv(self, exchange_id: str, symbol: str, timeframe: str = "15m", limit: int = 80):
        key = ("o", exchange_id, symbol, timeframe)
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < 4:
            return hit[1]
        for ex in [exchange_id] + [e for e in _FALLBACK_CHAIN if e != exchange_id]:
            try:
                rows = self._client(ex).fetch_ohlcv(symbol, timeframe, limit=limit)
                if rows:
                    self._cache[key] = (time.time(), (rows, ex))
                    return rows, ex
            except Exception:
                continue
        return [], None

    def orderbook(self, exchange_id: str, symbol: str, depth: int = 6):
        for ex in [exchange_id] + [e for e in _FALLBACK_CHAIN if e != exchange_id]:
            try:
                ob = self._client(ex).fetch_order_book(symbol, depth)
                return {"asks": ob["asks"][:depth], "bids": ob["bids"][:depth], "source": ex}
            except Exception:
                continue
        return None

    def ticker(self, exchange_id: str, symbol: str):
        key = ("t", exchange_id, symbol)
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < self.cache_s:
            return hit[1]
        for ex in [exchange_id] + [e for e in _FALLBACK_CHAIN if e != exchange_id]:
            try:
                t = self._client(ex).fetch_ticker(symbol)
                out = {"last": float(t.get("last") or t["close"]), "pct": t.get("percentage")}
                self._cache[key] = (time.time(), out)
                return out
            except Exception:
                continue
        return None
