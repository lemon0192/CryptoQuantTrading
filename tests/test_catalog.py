from datetime import timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.adapters.exchanges.bybit import KlineBatch, RawPage
from cryptoquanttrading.domain.models import Candle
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


def test_list_raw_pages_returns_overlapping_provenance_and_ms_roundtrip(tmp_path) -> None:
    catalog = SQLiteCatalog(tmp_path)
    t0 = BASE
    t1 = BASE + TF.duration
    t2 = BASE + TF.duration * 2
    t3 = BASE + TF.duration * 3

    c0 = Candle(
        MARKET, TF, t0,
        Decimal("100"), Decimal("105"), Decimal("95"), Decimal("102"), Decimal("10"),
        available_at=t1 + timedelta(milliseconds=1),
    )
    c1 = Candle(
        MARKET, TF, t1,
        Decimal("102"), Decimal("107"), Decimal("101"), Decimal("104"), Decimal("12"),
        available_at=t2 + timedelta(milliseconds=999),
    )
    page0 = RawPage(t0, t1, t1 + timedelta(seconds=2), "https://example.invalid/0", {"page": 0})
    page1 = RawPage(t1, t2, t2 + timedelta(seconds=1), "https://example.invalid/1", {"page": 1})
    page_after = RawPage(t2, t3, t3 + timedelta(seconds=1), "https://example.invalid/2", {"page": 2})

    catalog.save_batch(MARKET, TF, KlineBatch((c0, c1), (page1, page0)))
    catalog.save_batch(MARKET, TF, KlineBatch((), (page_after,)))

    rows = catalog.list_raw_pages(MARKET, TF, t0, t2)
    assert len(rows) == 2
    assert rows[0]["start_ms"] < rows[1]["start_ms"]
    assert rows[0]["observed_ms"] <= rows[1]["observed_ms"]
    assert rows[0]["payload_sha256"] == rows[0]["id"]
    assert (tmp_path / str(rows[0]["relative_path"])).exists()

    loaded = catalog.get_candles(MARKET, TF, t0, t2)
    assert loaded[0].available_at == c0.available_at
    assert loaded[1].available_at == c1.available_at


def test_missing_snapshot_is_explicit(tmp_path):
    with pytest.raises(StorageError, match='not found'):
        SQLiteCatalog(tmp_path).get_snapshot('missing')
