"""Tests for P7-D Forward Paper Trading: dedup, staleness rejection, and restart recovery."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.adapters.exchanges.bybit import BybitKlineSource
from cryptoquanttrading.core.backtest import ExecutionRule, LiveMarketClock, SimulatedMarketClock
from cryptoquanttrading.core.paper import (
    ForwardPaperEngine,
    ForwardStalenessPolicy,
    PaperAccountConfig,
)
from cryptoquanttrading.core.strategies import BuyAndHoldStrategy
from cryptoquanttrading.data.paper import ForwardPaperService
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import StorageError
from cryptoquanttrading.storage.paper_store import PaperStore

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_T0 = datetime(2026, 7, 1, 0, tzinfo=UTC)


def _candle(idx: int, close: str) -> Candle:
    t = _T0 + timedelta(hours=idx)
    c = Decimal(close)
    return Candle(
        market=_BTC,
        timeframe=_TF,
        open_time=t,
        open=c - Decimal("1"),
        high=c + Decimal("2"),
        low=c - Decimal("2"),
        close=c,
        volume=Decimal("25"),
        available_at=t + timedelta(hours=1),
    )


def _config(account_id: str = "fwd-001") -> PaperAccountConfig:
    return PaperAccountConfig(
        account_id=account_id,
        market=_BTC,
        timeframe=_TF,
        initial_cash=Decimal("1000"),
        execution_rule=ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("0")),
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
    )


def test_forward_engine_deduplicates_bars_and_blocks_stale_data() -> None:
    cfg = _config()
    now_clock = SimulatedMarketClock(_T0 + timedelta(hours=3))
    engine = ForwardPaperEngine(
        cfg,
        opened_at=_T0,
        staleness_policy=ForwardStalenessPolicy(max_bar_age=timedelta(hours=2)),
        market_clock=now_clock,
    )

    c_stale = _candle(0, "100")  # close = T0+1h -> at T0+3h age=2h (borderline ok if <=2h); at +4h stale!
    c1 = _candle(1, "102")
    c2 = _candle(2, "105")
    c_future = _candle(3, "110")  # close = T0+4h > now

    now_clock.advance_to(_T0 + timedelta(hours=3, minutes=30))
    obs = {
        c_stale.open_time: c_stale.close_time,
        c1.open_time: c1.close_time,
        c2.open_time: c2.close_time,
        c_future.open_time: c_future.close_time,
    }

    res1 = engine.poll_and_step(
        [c_stale, c1, c2, c_future],
        decision_fn=lambda _h, _b, _t: (Decimal("0.5"), "sma_cross", "half weight"),
        observed_at_by_open_time=obs,
        polled_at=now_clock.now,
    )
    # c_stale has age 2h30m > 2h (rejected), c_future close_time 04:00 > 03:30 (rejected)
    assert res1.processed_count == 2  # c1 and c2 processed
    assert res1.stale_rejected_count == 2
    # P9-H3: decision made at T0+3h30m cannot back-fill on c2.open_time (T0+2h)
    assert len(engine.paper_session.fills) == 0

    # Re-polling exact same candles at T0+3h45m must produce ZERO duplicate fills!
    res_dup = engine.poll_and_step(
        [c1, c2],
        decision_fn=lambda _h, _b, _t: (Decimal("0.5"), "sma_cross", "half weight"),
        observed_at_by_open_time=obs,
        polled_at=_T0 + timedelta(hours=3, minutes=45),
    )
    assert res_dup.processed_count == 0
    assert res_dup.duplicate_skipped_count == 2
    assert len(engine.paper_session.fills) == 0

    # Next eligible bar open_time >= T0+3h30m (c4 open=T0+4h) executes the pending order
    c4 = _candle(4, "108")
    res_fill = engine.poll_and_step(
        [c4],
        decision_fn=lambda _h, _b, _t: (Decimal("0.5"), "sma_cross", "half weight"),
        observed_at_by_open_time={c4.open_time: c4.close_time},
        polled_at=c4.close_time,
    )
    assert res_fill.processed_count == 1
    assert len(engine.paper_session.fills) == 1
    assert engine.paper_session.fills[0].executed_at == c4.open_time


def test_forward_engine_sqlite_restart_recovery_and_bybit_mock_service(tmp_path: Path) -> None:
    cfg = _config("fwd-recover")
    candles = [_candle(0, "100"), _candle(1, "104"), _candle(2, "108")]
    obs = {c.open_time: c.close_time for c in candles}

    # Baseline continuous run across bars 0..2
    cont = ForwardPaperEngine(
        cfg,
        opened_at=_T0,
        staleness_policy=ForwardStalenessPolicy(max_bar_age=timedelta(hours=4)),
        market_clock=SimulatedMarketClock(_T0 + timedelta(hours=2)),
    )
    cont.poll_and_step(
        candles[:2],
        strategy=BuyAndHoldStrategy(availability_mode=AvailabilityMode.STRICT_OBSERVED),
        observed_at_by_open_time=obs,
        polled_at=_T0 + timedelta(hours=2, minutes=10),
    )

    store = PaperStore(tmp_path)
    store.save_audits(cfg.account_id, cont.paper_session.audits)
    store.save_checkpoint(cont.checkpoint(), saved_at=_T0 + timedelta(hours=2, minutes=10))

    # Simulate process crash & restart from SQLite checkpoint
    loaded_cp = store.load_checkpoint(cfg.account_id)
    recovered = ForwardPaperEngine.restore(
        loaded_cp,
        staleness_policy=ForwardStalenessPolicy(max_bar_age=timedelta(hours=4)),
        market_clock=SimulatedMarketClock(_T0 + timedelta(hours=2, minutes=10)),
    )
    assert recovered.state_digest() == cont.state_digest()

    # Step bar 2 on both continuous and recovered (including duplicate bar 1 in poll!)
    cont_res = cont.poll_and_step(
        candles[1:],
        strategy=BuyAndHoldStrategy(availability_mode=AvailabilityMode.STRICT_OBSERVED),
        observed_at_by_open_time=obs,
        polled_at=_T0 + timedelta(hours=3, minutes=5),
    )
    rec_res = recovered.poll_and_step(
        candles[1:],
        strategy=BuyAndHoldStrategy(availability_mode=AvailabilityMode.STRICT_OBSERVED),
        observed_at_by_open_time=obs,
        polled_at=_T0 + timedelta(hours=3, minutes=5),
    )
    assert rec_res.duplicate_skipped_count == 1
    assert rec_res.processed_count == 1
    assert recovered.state_digest() == cont.state_digest()
    assert recovered.paper_session.cash == cont.paper_session.cash
    assert recovered.paper_session.position == cont.paper_session.position
    assert len(cont_res.audits) == 1

    # Tampered state_digest must be rejected cleanly on recovery
    with store._connect() as con:
        con.execute(
            "UPDATE paper_checkpoints SET state_digest = 'tampered' WHERE account_id = ?",
            (cfg.account_id,),
        )
    with pytest.raises(StorageError, match="digest mismatch"):
        ForwardPaperEngine.restore(store.load_checkpoint(cfg.account_id))

    # Read-only Bybit mock service poll_once end-to-end
    service_now = _T0 + timedelta(hours=4)

    def _fake_opener(req: object, timeout: float = 15.0) -> object:
        rows = [
            [
                str(int((_T0 + timedelta(hours=i)).timestamp() * 1000)),
                "100",
                "106",
                "99",
                "105",
                "12",
            ]
            for i in range(2, 4)
        ]
        body = json.dumps(
            {"retCode": 0, "result": {"symbol": "BTCUSDT", "category": "spot", "list": rows}}
        ).encode("utf-8")
        return io.BytesIO(body)

    svc = ForwardPaperService(
        data_dir=tmp_path / "svc",
        config=_config("svc-bybit"),
        source=BybitKlineSource(opener=_fake_opener, clock=lambda: service_now),
        staleness_policy=ForwardStalenessPolicy(max_bar_age=timedelta(hours=3)),
        market_clock=LiveMarketClock(clock_fn=lambda: service_now),
    )
    svc_res = svc.poll_once(
        lookback_bars=4,
        strategy=BuyAndHoldStrategy(availability_mode=AvailabilityMode.STRICT_OBSERVED),
    )
    assert svc_res.processed_count == 2
    assert svc.store.has_checkpoint("svc-bybit")
    # Immediate repeat poll produces 0 duplicate fills and 0 duplicate DB audits
    svc_res_2 = svc.poll_once(
        lookback_bars=4,
        strategy=BuyAndHoldStrategy(availability_mode=AvailabilityMode.STRICT_OBSERVED),
    )
    assert svc_res_2.processed_count == 0
    assert svc_res_2.duplicate_skipped_count == 2
    assert len(svc.store.list_audits("svc-bybit")) == 2


def test_p9_h2_strict_observed_warmup_history_and_checkpoint_restore() -> None:
    from cryptoquanttrading.core.strategies import SmaCrossStrategy

    cfg = _config("fwd-sma")
    candles = [
        _candle(0, "100"),
        _candle(1, "98"),
        _candle(2, "105"),
        _candle(3, "112"),
        _candle(4, "118"),
    ]
    obs = {c.open_time: c.close_time for c in candles}
    strat = SmaCrossStrategy(
        fast_period=2, slow_period=3, availability_mode=AvailabilityMode.STRICT_OBSERVED
    )
    engine = ForwardPaperEngine(
        cfg,
        opened_at=_T0,
        staleness_policy=ForwardStalenessPolicy(max_bar_age=timedelta(hours=2)),
        market_clock=SimulatedMarketClock(_T0),
    )
    reasons: list[str] = []
    for idx, bar in enumerate(candles[:3]):
        res = engine.poll_and_step(
            [bar],
            strategy=strat,
            observed_at_by_open_time=obs,
            polled_at=bar.close_time,
        )
        assert res.processed_count == 1
        reasons.append(res.audits[0].reason)
        if idx == 2:
            assert "insufficient_warmup" not in res.audits[0].reason

    assert "insufficient_warmup" in reasons[0]
    assert "insufficient_warmup" in reasons[1]

    # Checkpoint & restore preserves prior observed_at history so bar 3 evaluates immediately
    restored = ForwardPaperEngine.restore(
        engine.checkpoint(),
        staleness_policy=ForwardStalenessPolicy(max_bar_age=timedelta(hours=2)),
        market_clock=SimulatedMarketClock(candles[2].close_time),
    )
    res3 = restored.poll_and_step(
        [candles[3]],
        strategy=strat,
        observed_at_by_open_time=obs,
        polled_at=candles[3].close_time,
    )
    assert res3.processed_count == 1
    assert "insufficient_warmup" not in res3.audits[0].reason
    assert len(restored.paper_session.fills) == 1


def test_p9_h3_delayed_batch_poll_never_backfills_past_bar_opens() -> None:
    from cryptoquanttrading.core.paper.risk_gate import RiskGate, RiskPolicyConfig

    cfg = _config("fwd-p9h3")
    candles = [_candle(i, str(100 + i)) for i in range(5)]  # 00:00..04:00
    obs = {c.open_time: c.close_time for c in candles}
    polled_late = _T0 + timedelta(hours=6)
    policy = RiskPolicyConfig(max_data_staleness=timedelta(hours=10))

    engine = ForwardPaperEngine(
        cfg,
        opened_at=_T0,
        staleness_policy=ForwardStalenessPolicy(max_bar_age=timedelta(hours=10)),
        market_clock=SimulatedMarketClock(polled_late),
        risk_gate=RiskGate(policy),
    )
    res = engine.poll_and_step(
        candles,
        decision_fn=lambda _h, _b, _t: (Decimal("0.5"), "sma_cross", "late batch buy"),
        observed_at_by_open_time=obs,
        polled_at=polled_late,
    )
    assert res.processed_count == 5
    # Decision was made at 06:00 -> ZERO fills allowed at 01:00..04:00
    assert len(engine.paper_session.fills) == 0

    # Restore preserves decision_at=06:00 deterministically
    restored = ForwardPaperEngine.restore(
        engine.checkpoint(),
        staleness_policy=ForwardStalenessPolicy(max_bar_age=timedelta(hours=10)),
        market_clock=SimulatedMarketClock(polled_late),
        risk_gate=RiskGate(policy),
    )
    assert restored.state_digest() == engine.state_digest()

    # Only a bar opening at or after 06:00 can fill the pending order
    bar6 = _candle(6, "110")
    res6 = restored.poll_and_step(
        [bar6],
        decision_fn=lambda _h, _b, _t: (Decimal("0.5"), "sma_cross", "hold"),
        observed_at_by_open_time={bar6.open_time: bar6.close_time},
        polled_at=bar6.close_time,
    )
    assert res6.processed_count == 1
    assert len(restored.paper_session.fills) == 1
    assert restored.paper_session.fills[0].executed_at == bar6.open_time


def test_p9_h5_forward_engine_enforces_risk_gate_and_marks_manual_unmanaged() -> None:
    from cryptoquanttrading.core.paper import PaperExecutionSession

    cfg = _config("fwd-risk")
    c0 = _candle(0, "100")
    engine = ForwardPaperEngine(
        cfg,
        opened_at=_T0,
        market_clock=SimulatedMarketClock(c0.close_time),
    )
    res = engine.poll_and_step(
        [c0],
        decision_fn=lambda _h, _b, _t: (Decimal("1.0"), "over_exposed", "100% weight"),
        observed_at_by_open_time={c0.open_time: c0.close_time},
        polled_at=c0.close_time,
    )
    assert res.processed_count == 1
    audit = res.audits[0]
    assert audit.risk_managed is True
    assert audit.risk_status == "capped"
    assert audit.requested_weight == Decimal("0.50")

    manual = PaperExecutionSession(cfg, opened_at=c0.open_time)
    manual_audit = manual.step_bar(
        c0, target_weight=Decimal("1"), strategy_id="manual", observed_at=c0.close_time
    )
    assert manual_audit.risk_managed is False
    assert manual_audit.risk_status == "unmanaged_manual_simulation"
