"""Generic CCXT-backed adapter for USDT-margined perpetual swaps. Per-exchange subclasses tweak params."""
from __future__ import annotations

import logging
import time

from config import EXCHANGES

from .base import AdapterError, BaseAdapter, OrderRejected, OrderUnknown

log = logging.getLogger(__name__)
_IGNORABLE = ("no need", "not modified", "unchanged", "same", "already", "not change")


def _pos_key(p: dict) -> str:
    return f"{p['symbol']}|{p['side']}"


class CCXTAdapter(BaseAdapter):
    positions_params: dict = {}

    def __init__(self, exchange_id: str, api_key=None, secret=None, passphrase=None, testnet=False):
        import ccxt  # imported lazily so the paper engine/tests work without it

        self._ccxt = ccxt
        meta = EXCHANGES[exchange_id]
        self.exchange_id = exchange_id
        self.testnet = testnet
        cfg = {"enableRateLimit": True, "timeout": 15000, "options": {"defaultType": "swap"}}
        if api_key and secret:
            cfg["apiKey"], cfg["secret"] = api_key, secret
        if passphrase:
            cfg["password"] = passphrase
        self.client = getattr(ccxt, meta["ccxt_id"])(cfg)
        if testnet:
            if not meta["sandbox"]:
                raise AdapterError(f"{meta['name']} has no testnet/demo mode in CCXT")
            try:
                self.client.set_sandbox_mode(True)
            except Exception as e:  # never silently fall through to production
                raise AdapterError(f"Could not enable testnet: {e}") from e
        self._loaded = False

    # ---------- plumbing ----------
    def _read(self, fn, *a, **k):
        """Read-only calls: retry with backoff on rate limits / network problems. Never used for orders."""
        c = self._ccxt
        last = None
        for attempt in range(4):
            try:
                return fn(*a, **k)
            except c.AuthenticationError as e:
                raise AdapterError(f"Authentication failed: {e}") from e
            except c.NetworkError as e:  # includes RateLimitExceeded, timeouts, DDoSProtection
                last = e
                time.sleep(min(8, 1.5 * 2 ** attempt))
            except c.ExchangeError as e:
                raise AdapterError(str(e)) from e
        raise AdapterError(f"Exchange unreachable/rate-limited after retries: {last}")

    def _ensure_markets(self):
        if not self._loaded:
            self._read(self.client.load_markets)
            self._loaded = True

    def reconnect(self):
        self._loaded = False
        self._ensure_markets()

    def order_params(self, leverage, margin_mode, reduce_only) -> dict:
        p = {}
        if reduce_only:
            p["reduceOnly"] = True
        return p

    # ---------- BaseAdapter ----------
    def test_connection(self):
        if not self.client.apiKey:
            return False, "No API credentials configured"
        try:
            self._ensure_markets()
            self._read(self.client.fetch_balance)  # authenticated call: proves the key works
            return True, "Authenticated balance fetch OK"
        except AdapterError as e:
            return False, str(e)

    def list_symbols(self):
        self._ensure_markets()
        return sorted(s for s, m in self.client.markets.items()
                      if m.get("swap") and m.get("linear") and m.get("quote") == "USDT" and m.get("active") is not False)

    def fetch_balance(self):
        b = self._read(self.client.fetch_balance)
        u = b.get("USDT") or {}
        total, free = float(u.get("total") or 0), float(u.get("free") or 0)
        return {"total": total, "free": free, "used": float(u.get("used") or max(total - free, 0))}

    def fetch_ticker(self, symbol):
        self._ensure_markets()
        t = self._read(self.client.fetch_ticker, symbol)
        last = t.get("last") or t.get("close")
        if not last:
            raise AdapterError(f"No price for {symbol}")
        mark = t.get("markPrice") or (t.get("info") or {}).get("markPrice") or last
        return {"last": float(last), "mark": float(mark)}

    def fetch_positions(self):
        self._ensure_markets()
        raw = self._read(self.client.fetch_positions, None, dict(self.positions_params))
        out = []
        for p in raw:
            c = float(p.get("contracts") or 0)
            if c == 0 or p.get("side") not in ("long", "short"):
                continue
            cs = float(p.get("contractSize") or 1)
            out.append({
                "exchange": self.exchange_id, "symbol": p["symbol"], "side": p["side"], "contracts": c,
                "size_base": c * cs, "entry": p.get("entryPrice"), "mark": p.get("markPrice"),
                "leverage": p.get("leverage"), "upnl": float(p.get("unrealizedPnl") or 0),
                "rpnl": p.get("realizedPnl") if p.get("realizedPnl") is not None else (p.get("info") or {}).get("realisedPnl"),
                "liq": p.get("liquidationPrice"), "margin_mode": p.get("marginMode"),
            })
        return out

    def fetch_funding_rate(self, symbol):
        f = self._read(self.client.fetch_funding_rate, symbol)
        return {"rate": f.get("fundingRate"), "next": f.get("nextFundingTimestamp") or f.get("fundingTimestamp")}

    def compute_amount(self, symbol, usdt_margin, leverage, price):
        self._ensure_markets()
        m = self.client.market(symbol)
        cs = float(m.get("contractSize") or 1)
        raw = usdt_margin * leverage / (price * cs)
        amount = float(self.client.amount_to_precision(symbol, raw))
        mn = ((m.get("limits") or {}).get("amount") or {}).get("min")
        if mn and amount < mn:
            raise AdapterError(f"Amount {amount} below exchange minimum {mn} for {symbol}; increase USDT or leverage")
        if amount <= 0:
            raise AdapterError("Computed order amount is zero")
        return amount

    def set_leverage_margin(self, symbol, leverage, margin_mode):
        self._ensure_markets()
        for label, fn in (("margin mode", lambda: self.client.set_margin_mode(margin_mode, symbol, {"leverage": leverage})),
                          ("leverage", lambda: self.client.set_leverage(leverage, symbol, {"marginMode": margin_mode}))):
            try:
                fn()
            except (self._ccxt.NotSupported,):
                continue
            except self._ccxt.BaseError as e:
                if any(s in str(e).lower() for s in _IGNORABLE):
                    continue
                raise AdapterError(f"Could not set {label}: {e}") from e

    def create_order(self, symbol, side, amount, order_type="market", price=None, reduce_only=False,
                     client_id=None, leverage=1, margin_mode="isolated"):
        self._ensure_markets()
        params = self.order_params(leverage, margin_mode, reduce_only)
        if client_id:
            params["clientOrderId"] = client_id
        c = self._ccxt
        try:  # NO automatic retry: a retry could double-open a position
            return self.client.create_order(symbol, order_type, side, amount, price if order_type == "limit" else None, params)
        except (c.InvalidOrder, c.InsufficientFunds, c.BadRequest, c.PermissionDenied, c.AuthenticationError,
                c.BadSymbol, c.NotSupported, c.ArgumentsRequired) as e:
            raise OrderRejected(str(e)) from e
        except c.NetworkError as e:
            raise OrderUnknown(f"Network error while submitting: {e}") from e
        except c.ExchangeError as e:
            raise OrderRejected(str(e)) from e

    def create_trigger_order(self, symbol, side, amount, trigger_price, kind, leverage=1, margin_mode="isolated"):
        params = self.order_params(leverage, margin_mode, True)
        params["stopLossPrice" if kind == "sl" else "takeProfitPrice"] = trigger_price
        try:
            return self.client.create_order(symbol, "market", side, amount, None, params)
        except self._ccxt.BaseError as e:
            raise OrderRejected(str(e)) from e

    def fetch_order_verified(self, order_id, symbol, client_id=None):
        """Ask the exchange itself. Returns CCXT order dict or None if it cannot be found."""
        c = self._ccxt
        if order_id:
            try:
                return self._read(self.client.fetch_order, order_id, symbol)
            except (AdapterError, c.BaseError):
                pass
        for fetcher in (self.client.fetch_open_orders, self.client.fetch_closed_orders):
            try:
                for o in self._read(fetcher, symbol, None, 50):
                    if (order_id and o.get("id") == order_id) or (client_id and o.get("clientOrderId") == client_id):
                        return o
            except (AdapterError, c.BaseError):
                continue
        return None
