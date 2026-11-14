"""Requires actual PyArrow and DuckDB; tests run on standard installed environments."""

import hashlib
import json
import os
import shutil
import sqlite3
import urllib.request
from pathlib import Path

import pytest

from cryptoquanttrading.errors import DataIntegrityError, StorageError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import (
    _streaming_sha256,
    create_snapshot,
    query_snapshot,
)
from phase12_helpers import BASE, MARKET, TF, batch, candle
from test_cli import invoke

if os.environ.get('CQT_REQUIRE_STORAGE_DEPS') == '1':
    import duckdb  # noqa: F401
    import pyarrow  # noqa: F401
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


def test_doctor_reports_storage_dependencies_available(tmp_path):
    result = invoke(['doctor', '--json'], tmp_path)
    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report['pyarrow_available'] is True
    assert report['duckdb_available'] is True


def test_cli_snapshots_and_query_snapshot_roundtrip(tmp_path):
    data_dir = tmp_path / 'my_data'
    store = SQLiteCatalog(data_dir)
    store.save_batch(MARKET, TF, batch(candle(0), candle(1)))
    meta, _ = create_snapshot(store, MARKET, TF, BASE, BASE + TF.duration * 2)

    listed = invoke(['snapshots', '--json'], tmp_path)
    assert listed.returncode == 0
    snapshots = json.loads(listed.stdout)
    assert [row['id'] for row in snapshots] == [meta['id']]

    queried = invoke(['query-snapshot', meta['id'], '--limit', '1', '--json'], tmp_path)
    assert queried.returncode == 0
    payload = json.loads(queried.stdout)
    assert payload['snapshot']['id'] == meta['id']
    assert len(payload['rows']) == 1
    assert payload['rows'][0]['open'] == '100.00'
    assert payload['rows'][0]['volume'] == '3.000000001'

    parquet_path = data_dir / meta['relative_path']
    parquet_path.write_bytes(parquet_path.read_bytes() + b'TAMPER')
    tampered = invoke(['query-snapshot', meta['id'], '--json'], tmp_path)
    assert tampered.returncode == 2
    assert json.loads(tampered.stderr)['code'] == 'DATA_INTEGRITY_ERROR'


def test_snapshot_recovers_valid_unregistered_parquet_after_crash(tmp_path):
    donor_dir = tmp_path / 'donor'
    donor = SQLiteCatalog(donor_dir)
    donor.save_batch(MARKET, TF, batch(candle(0), candle(1)))
    end = BASE + TF.duration * 2
    donor_meta, _ = create_snapshot(donor, MARKET, TF, BASE, end)

    target_dir = tmp_path / 'target'
    target = SQLiteCatalog(target_dir)
    target.save_batch(MARKET, TF, batch(candle(0), candle(1)))
    orphan = target_dir / donor_meta['relative_path']
    orphan.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(donor_dir / donor_meta['relative_path'], orphan)

    recovered, quality = create_snapshot(target, MARKET, TF, BASE, end)
    assert quality.complete
    assert recovered['id'] == donor_meta['id']
    assert recovered['parquet_sha256'] == donor_meta['parquet_sha256']
    assert len(query_snapshot(target, recovered['id'])['rows']) == 2


def test_snapshot_rejects_conflicting_or_corrupt_unregistered_parquet(tmp_path):
    donor_dir = tmp_path / 'donor'
    donor = SQLiteCatalog(donor_dir)
    donor.save_batch(MARKET, TF, batch(candle(0)))
    end = BASE + TF.duration
    meta_a, _ = create_snapshot(donor, MARKET, TF, BASE, end)

    conflict_dir = tmp_path / 'conflict'
    conflict_store = SQLiteCatalog(conflict_dir)
    conflict_store.save_batch(MARKET, TF, batch(candle(0, price='105.00')))

    # Write a Parquet file from price='100.00' under the ID expected for price='105.00'.
    alt_dir = tmp_path / 'alt'
    alt = SQLiteCatalog(alt_dir)
    alt.save_batch(MARKET, TF, batch(candle(0, price='105.00')))
    expected_meta, _ = create_snapshot(alt, MARKET, TF, BASE, end)

    orphan = conflict_dir / expected_meta['relative_path']
    orphan.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(donor_dir / meta_a['relative_path'], orphan)
    with pytest.raises(DataIntegrityError, match='conflicts'):
        create_snapshot(conflict_store, MARKET, TF, BASE, end)

    corrupt_dir = tmp_path / 'corrupt'
    corrupt_store = SQLiteCatalog(corrupt_dir)
    corrupt_store.save_batch(MARKET, TF, batch(candle(0)))
    bad_orphan = corrupt_dir / meta_a['relative_path']
    bad_orphan.parent.mkdir(parents=True, exist_ok=True)
    bad_orphan.write_bytes(b'not-a-parquet-file')
    with pytest.raises(DataIntegrityError, match='unreadable'):
        create_snapshot(corrupt_store, MARKET, TF, BASE, end)


def test_snapshot_missing_file_unsafe_path_and_limit_bounds(tmp_path):
    store = SQLiteCatalog(tmp_path)
    store.save_batch(MARKET, TF, batch(candle(0)))
    meta, _ = create_snapshot(store, MARKET, TF, BASE, BASE + TF.duration)

    for bad_limit in (0, 1001):
        with pytest.raises(StorageError, match='limit'):
            query_snapshot(store, meta['id'], limit=bad_limit)

    (tmp_path / meta['relative_path']).unlink()
    with pytest.raises(StorageError, match='missing'):
        query_snapshot(store, meta['id'])

    with sqlite3.connect(store.db_path) as con:
        con.execute('UPDATE snapshots SET relative_path=? WHERE id=?', ('../escape.parquet', meta['id']))
    with pytest.raises(DataIntegrityError, match='unsafe'):
        query_snapshot(store, meta['id'])


def test_empty_snapshot_and_offline_query(tmp_path, monkeypatch):
    def forbid_network(*_args, **_kwargs):
        raise AssertionError('network access is forbidden during offline query')

    monkeypatch.setattr(urllib.request, 'urlopen', forbid_network)

    store = SQLiteCatalog(tmp_path)
    end = BASE + TF.duration * 2
    meta, quality = create_snapshot(store, MARKET, TF, BASE, end, allow_gaps=True)
    assert not quality.complete
    assert meta['row_count'] == 0
    assert meta['missing_count'] == 2
    res = query_snapshot(store, meta['id'])
    assert res['rows'] == []


def test_p9_h6_streaming_sha256_avoids_full_read_bytes_and_enforces_size_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"chunked-parquet-payload-" * 500
    target = tmp_path / "sample.parquet"
    target.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()

    def _forbid_read_bytes(self: Path) -> bytes:
        raise AssertionError(f"read_bytes() should not be called on {self}")

    monkeypatch.setattr(Path, "read_bytes", _forbid_read_bytes)
    assert _streaming_sha256(target, chunk_size=128) == expected

    with pytest.raises(DataIntegrityError, match="maximum allowed size"):
        _streaming_sha256(target, chunk_size=128, max_bytes=len(payload) - 1)
