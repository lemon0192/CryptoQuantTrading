import pytest

from cryptoquanttrading.errors import DataIntegrityError, StorageError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from phase12_helpers import BASE, MARKET, TF, batch, candle


def test_save_load_idempotent(tmp_path):
    store = SQLiteCatalog(tmp_path)
    assert store.save_batch(MARKET, TF, batch(candle(0), candle(1))) == 2
    assert store.save_batch(MARKET, TF, batch(candle(0), candle(1))) == 0
    assert store.count(MARKET, TF, BASE, BASE + TF.duration * 2) == 2
    assert store.get_candles(MARKET, TF, BASE, BASE + TF.duration * 2) == (
        candle(0), candle(1)
    )
    raw_files = list((tmp_path / 'raw' / 'bybit').glob('*.json'))
    assert len(raw_files) == 1
    assert 'request_url' in raw_files[0].read_text(encoding='utf-8')


def test_conflicting_duplicate_is_rejected_and_transaction_rolled_back(tmp_path):
    store = SQLiteCatalog(tmp_path)
    store.save_batch(MARKET, TF, batch(candle(0)))
    with pytest.raises(DataIntegrityError, match='conflicting'):
        store.save_batch(MARKET, TF, batch(candle(1), candle(0, price='99')))
    assert store.count(MARKET, TF, BASE, BASE + TF.duration * 3) == 1


def test_reopen_persists(tmp_path):
    SQLiteCatalog(tmp_path).save_batch(MARKET, TF, batch(candle(0)))
    assert SQLiteCatalog(tmp_path).count(MARKET, TF, BASE, BASE + TF.duration) == 1


def test_reject_market_mismatch(tmp_path):
    from cryptoquanttrading.domain.models import Exchange, Market, MarketKind
    market = Market(Exchange.BYBIT, MarketKind.SPOT, 'ETHUSDT')
    with pytest.raises(DataIntegrityError):
        SQLiteCatalog(tmp_path).save_batch(market, TF, batch(candle(0)))


def test_missing_snapshot_is_explicit(tmp_path):
    with pytest.raises(StorageError, match='not found'):
        SQLiteCatalog(tmp_path).get_snapshot('missing')
