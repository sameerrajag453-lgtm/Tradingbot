"""GateioAdapter adapter (CCXT id: see config.EXCHANGES['gateio'])."""
from .ccxt_adapter import CCXTAdapter


class GateioAdapter(CCXTAdapter):
    """Gate.io USDT perpetuals (contracts are quanto-sized; CCXT converts via contractSize)."""
