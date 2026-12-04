"""CoinexAdapter adapter (CCXT id: see config.EXCHANGES['coinex'])."""
from .ccxt_adapter import CCXTAdapter


class CoinexAdapter(CCXTAdapter):
    """CoinEx perpetual futures. No testnet in CCXT."""
