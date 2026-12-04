"""BingxAdapter adapter (CCXT id: see config.EXCHANGES['bingx'])."""
from .ccxt_adapter import CCXTAdapter


class BingxAdapter(CCXTAdapter):
    """BingX perpetual swaps. Testnet = BingX VST demo."""
