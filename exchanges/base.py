"""Common adapter interface. Every exchange (and the paper engine) implements this."""
from __future__ import annotations

from abc import ABC, abstractmethod


class AdapterError(Exception):
    pass


class OrderRejected(AdapterError):
    """The exchange definitively refused the order (nothing was placed)."""


class OrderUnknown(AdapterError):
    """Network/timeout while submitting: the order MAY exist. Must be verified on the exchange."""


class BaseAdapter(ABC):
    exchange_id: str = ""
    is_paper: bool = False
    testnet: bool = False

    @abstractmethod
    def test_connection(self) -> tuple[bool, str]: ...
    @abstractmethod
    def list_symbols(self) -> list[str]: ...
    @abstractmethod
    def fetch_balance(self) -> dict: ...          # {"total","free","used"} in USDT
    @abstractmethod
    def fetch_ticker(self, symbol: str) -> dict: ...  # {"last", "mark"}
    @abstractmethod
    def fetch_positions(self) -> list[dict]: ...
    @abstractmethod
    def fetch_funding_rate(self, symbol: str) -> dict: ...
    @abstractmethod
    def compute_amount(self, symbol: str, usdt_margin: float, leverage: float, price: float) -> float: ...
    @abstractmethod
    def set_leverage_margin(self, symbol: str, leverage: int, margin_mode: str): ...
    @abstractmethod
    def create_order(self, symbol, side, amount, order_type="market", price=None, reduce_only=False,
                     client_id=None, leverage=1, margin_mode="isolated") -> dict: ...
    @abstractmethod
    def create_trigger_order(self, symbol, side, amount, trigger_price, kind, leverage=1, margin_mode="isolated") -> dict: ...
    @abstractmethod
    def fetch_order_verified(self, order_id, symbol, client_id=None) -> dict | None: ...
