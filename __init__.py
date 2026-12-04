"""Exchange adapter registry: exactly 9 exchanges, no others."""
from .bingx import BingxAdapter
from .binance import BinanceAdapter
from .bitget import BitgetAdapter
from .bybit import BybitAdapter
from .coinex import CoinexAdapter
from .gateio import GateioAdapter
from .kucoin import KucoinAdapter
from .mexc import MexcAdapter
from .okx import OkxAdapter
from .paper import PaperAdapter

ADAPTERS = {
    "gateio": GateioAdapter, "mexc": MexcAdapter, "binance": BinanceAdapter, "okx": OkxAdapter,
    "bybit": BybitAdapter, "bitget": BitgetAdapter, "bingx": BingxAdapter,
    "kucoin": KucoinAdapter, "coinex": CoinexAdapter,
}

__all__ = ["ADAPTERS", "PaperAdapter"]
