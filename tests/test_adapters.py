import pytest

from config import EXCHANGES
from exchanges import ADAPTERS

ccxt = pytest.importorskip("ccxt")


@pytest.mark.parametrize("ex", list(EXCHANGES))
def test_adapter_builds_and_ccxt_class_exists(ex):
    assert hasattr(ccxt, EXCHANGES[ex]["ccxt_id"])
    ad = ADAPTERS[ex](ex)
    assert ad.exchange_id == ex
    ok, msg = ad.test_connection()
    assert ok is False and "credentials" in msg.lower()  # never "connected" without keys


@pytest.mark.parametrize("ex", [e for e, m in EXCHANGES.items() if not m["sandbox"]])
def test_testnet_refused_when_unsupported(ex):
    from exchanges.base import AdapterError

    with pytest.raises(AdapterError):
        ADAPTERS[ex](ex, testnet=True)
