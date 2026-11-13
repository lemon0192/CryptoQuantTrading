"""Tests for P9-B API interruption, gap handling, partial writes, crash cleanup & restart recovery."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.adapters.exchanges.bybit import KlineBatch, RawPage
from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.paper import (
    ForwardPaperEngine,
    PaperAccountConfig,
)
from cryptoquanttrading.data.ingest import collect
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import DataIntegrityError, DataSourceError, StorageError
from cryptoquanttrading.release.integrity_audit import build_deterministic_candles
from cryptoquanttrading.release.recovery import recover_and_verify_workspace
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.paper_store import PaperStore
from cryptoquanttrading.storage.snapshots import create_snapshot


class _InterruptingSource:
    """Fails on second batch call to simulate mid-ingest API outage, then recovers."""

    def __init__(self, candles, *, fail_once_after_first: bool = True) -> None:
        self._candles = candles
        self._calls = 0
        self._fail_once = fail_once_after_first

    def fetch_batch(self, market: Market, timeframe: Timeframe, start: datetime, end: datetime) -> KlineBatch:
        self._calls += 1
        if self._fail_once and self._calls == 2:
            self._fail_once = False
            raise DataSourceError("simulated Bybit 429 / network drop")
        window = tuple(c for c in self._candles if start <= c.open_time < end)
        page = RawPage(
            start=start,
            end=end,
            observed_at=window[-1].close_time,
            request_url="https://api.bybit.com/v5/market/kline?mock=recovery",
            payload={"retCode": 0, "result": {"list": [[str(c.close)] for c in window]}},
        )
        return KlineBatch(candles=window, pages=(page,))


def test_p9b_api_outage_resumable_ingest_and_gap_policy(tmp_path: Path) -> None:
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    tf = Timeframe.HOUR_1
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    candles = build_deterministic_candles(count=12, start=t0, timeframe=tf)
    end = t0 + 12 * tf.duration

    catalog = SQLiteCatalog(tmp_path)
    src = _InterruptingSource(candles, fail_once_after_first=True)
    with pytest.raises(DataSourceError):
        collect(src, catalog, market, tf, t0, end, page_limit=5)

    # First window (5 bars) must remain durably committed despite outage in window 2
    assert catalog.count(market, tf, t0, end) == 5

    resumed = collect(src, catalog, market, tf, t0, end, page_limit=5)
    assert resumed.skipped_complete_windows == 1
    assert resumed.inserted_candles == 7
    assert catalog.count(market, tf, t0, end) == 12

    # Missing bar gap policy: reject by default, allow explicitly
    gap_dir = tmp_path / "gap_cat"
    gap_cat = SQLiteCatalog(gap_dir)
    gapped = candles[:4] + candles[6:]
    g_src = _InterruptingSource(gapped, fail_once_after_first=False)
    collect(g_src, gap_cat, market, tf, t0, end, page_limit=20)
    with pytest.raises(DataIntegrityError, match="missing bars"):
        create_snapshot(gap_cat, market, tf, t0, end, allow_gaps=False)
    snap, quality = create_snapshot(gap_cat, market, tf, t0, end, allow_gaps=True)
    assert quality.missing_count == 2
    assert snap["missing_count"] == 2


def test_p9b_crash_orphan_cleanup_sha256_corruption_and_paper_restart_recovery(
    tmp_path: Path,
) -> None:
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    tf = Timeframe.HOUR_1
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    candles = build_deterministic_candles(count=20, start=t0, timeframe=tf)
    end = t0 + 20 * tf.duration

    cat = SQLiteCatalog(tmp_path)
    collect(_InterruptingSource(candles, fail_once_after_first=False), cat, market, tf, t0, end)
    snap, _ = create_snapshot(cat, market, tf, t0, end)

    # Create PaperStore checkpoint mid-stream
    pconf = PaperAccountConfig(
        account_id="p9b-crash",
        market=market,
        timeframe=tf,
        initial_cash=Decimal("10000"),
        execution_rule=ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
    )
    obs = {c.open_time: c.close_time for c in candles}
    def _decision(history, _bar, _now):
        if 4 <= len(history) < 14:
            return (Decimal("0.5"), "p9b_cycle", "enter_before_crash")
        return (Decimal("0"), "p9b_cycle", "exit_after_recovery")

    engine = ForwardPaperEngine(pconf, opened_at=t0)
    all_audits_first = []
    for bar in candles[:12]:
        step_res = engine.poll_and_step(
            [bar], decision_fn=_decision, observed_at_by_open_time=obs, polled_at=bar.close_time
        )
        assert step_res.processed_count == 1
        all_audits_first.extend(step_res.audits)
    pstore = PaperStore(tmp_path)
    pstore.save_checkpoint(engine.checkpoint())
    pstore.save_audits("p9b-crash", all_audits_first)

    # Inject crash-orphan temp files across snapshots, raw pages, and UI settings
    orphan_pq = cat.snapshot_dir / ".snapshot-crash-orphan.parquet"
    orphan_pq.write_bytes(b"partial-parquet")
    orphan_stage = cat.raw_dir / ".stage-crash-orphan"
    orphan_stage.parent.mkdir(parents=True, exist_ok=True)
    orphan_stage.write_bytes(b"partial-raw")
    orphan_ui = tmp_path / "ui_settings.json.tmp"
    orphan_ui.write_text("{partial", encoding="utf-8")

    audit_clean = recover_and_verify_workspace(tmp_path, clean_orphans=True)
    assert audit_clean.passed is True
    assert audit_clean.verified_snapshots == 1
    assert audit_clean.verified_raw_files >= 1
    assert audit_clean.verified_paper_accounts == 1
    assert len(audit_clean.cleaned_temp_files) == 3
    assert not orphan_pq.exists()
    assert not orphan_stage.exists()
    assert not orphan_ui.exists()

    # Restart paper engine from store, re-feed overlapping bars -> zero duplicate orders!
    restored = ForwardPaperEngine.restore(pstore.load_checkpoint("p9b-crash"))
    dup_skipped = 0
    new_processed = 0
    new_audits = []
    for bar in candles[8:20]:
        step_res = restored.poll_and_step(
            [bar],
            decision_fn=_decision,
            observed_at_by_open_time=obs,
            polled_at=bar.close_time,
        )
        dup_skipped += step_res.duplicate_skipped_count
        new_processed += step_res.processed_count
        new_audits.extend(step_res.audits)
    assert dup_skipped == 4
    assert new_processed == 8
    pstore.save_audits("p9b-crash", new_audits)
    pstore.save_checkpoint(restored.checkpoint())
    # Re-saving identical audits must insert 0 duplicates
    assert pstore.save_audits("p9b-crash", all_audits_first) == 0

    # Compare restarted outcome against uninterrupted single-run reference
    ref_engine = ForwardPaperEngine(pconf, opened_at=t0)
    for bar in candles:
        ref_engine.poll_and_step(
            [bar], decision_fn=_decision, observed_at_by_open_time=obs, polled_at=bar.close_time
        )
    assert restored.state_digest() == ref_engine.state_digest()
    assert len(restored.paper_session.fills) == len(ref_engine.paper_session.fills) >= 2
    assert restored.paper_session.fills
    assert restored.paper_session.cash == ref_engine.paper_session.cash
    assert restored.paper_session.position.quantity == ref_engine.paper_session.position.quantity

    # Corrupt Parquet snapshot -> detected cleanly by recovery audit
    pq_target = tmp_path / str(snap["relative_path"])
    pq_target.write_bytes(b"corrupted-bytes")
    corrupt_report = recover_and_verify_workspace(tmp_path, clean_orphans=False)
    assert corrupt_report.passed is False
    assert any("snapshot_sha256_mismatch" in item for item in corrupt_report.corrupted_artifacts)

    # Corrupt SQLite paper checkpoint digest -> rejected cleanly
    with pstore._connect() as con:
        con.execute("UPDATE paper_checkpoints SET state_digest = 'deadbeef' WHERE account_id = ?", ("p9b-crash",))
    with pytest.raises(StorageError, match="digest mismatch"):
        pstore.load_checkpoint("p9b-crash")
