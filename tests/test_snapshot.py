"""Requires actual PyArrow and DuckDB; tests run on standard installed environments."""

import os

import pytest

from cryptoquanttrading.errors import DataIntegrityError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot, query_snapshot
from phase12_helpers import BASE, MARKET, TF, batch, candle

if os.environ.get('CQT_REQUIRE_STORAGE_DEPS') == '1':
    import pyarrow  # noqa: F401
    import duckdb  # noqa: F401
else:
    pytest.importorskip('pyarrow')
    pytest.importorskip('duckdb')


def test_snapshot_roundtrip_idempotence_and_duckdb(tmp_path):
    store = SQLiteCatalog(tmp_path)
    store.save_batch(MARKET, TF, batch(candle(0), candle(1)))
    end = BASE + TF.duration * 2
    first, quality = create_snapshot(store, MARKET, TF, BASE, end)
    assert quality.complete
    second, _ = create_snapshot(store, MARKET, TF, BASE, end)
    assert first['id'] == second['id']
    assert len(store.list_snapshots()) == 1
    query = query_snapshot(store, first['id'], limit=1)
    assert query['rows'][0]['open'] == '100.00'
    assert query['rows'][0]['volume'] == '3.000000001'
    assert query['snapshot']['row_count'] == 2
    assert (tmp_path / first['relative_path']).is_file()


def test_strict_gap_and_explicit_allow(tmp_path):
    store = SQLiteCatalog(tmp_path)
    store.save_batch(MARKET, TF, batch(candle(0)))
    end = BASE + TF.duration * 2
    with pytest.raises(DataIntegrityError, match='missing'):
        create_snapshot(store, MARKET, TF, BASE, end)
    snapshot, quality = create_snapshot(store, MARKET, TF, BASE, end, allow_gaps=True)
    assert snapshot['missing_count'] == quality.missing_count == 1
    assert len(query_snapshot(store, snapshot['id'])['rows']) == 1


def test_snapshot_sha256_tamper_detected(tmp_path):
    store = SQLiteCatalog(tmp_path)
    store.save_batch(MARKET, TF, batch(candle(0)))
    meta, _ = create_snapshot(store, MARKET, TF, BASE, BASE + TF.duration)
    p = tmp_path / meta['relative_path']
    p.write_bytes(p.read_bytes() + b'TAMPER')
    with pytest.raises(DataIntegrityError, match='SHA256'):
        query_snapshot(store, meta['id'])
    with pytest.raises(DataIntegrityError, match='SHA256'):
        create_snapshot(store, MARKET, TF, BASE, BASE + TF.duration)
