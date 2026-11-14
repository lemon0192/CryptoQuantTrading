"""Read-only market polling + durable restart-safe Forward Paper service (P7-D)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptoquanttrading.adapters.exchanges.bybit import BybitKlineSource
from cryptoquanttrading.core.backtest import LiveMarketClock, MarketClock
from cryptoquanttrading.core.paper.forward import (
    ForwardDecisionFn,
    ForwardPaperEngine,
    ForwardPollResult,
    ForwardStalenessPolicy,
)
from cryptoquanttrading.core.paper.risk_gate import RiskGate
from cryptoquanttrading.core.paper.wallet_runner import PaperAccountConfig
from cryptoquanttrading.core.strategies import PureStrategy
from cryptoquanttrading.storage.paper_store import PaperStore


class ForwardPaperService:
    """Connects read-only Bybit public kline polling with durable SQLite paper execution."""

    def __init__(
        self,
        *,
        data_dir: Path,
        config: PaperAccountConfig,
        source: BybitKlineSource | None = None,
        staleness_policy: ForwardStalenessPolicy | None = None,
        market_clock: MarketClock | None = None,
        risk_gate: RiskGate | None = None,
    ) -> None:
        self.store = PaperStore(data_dir)
        self.config = config
        self.source = source if source is not None else BybitKlineSource()
        self.staleness_policy = staleness_policy
        self.clock: MarketClock = (
            market_clock if market_clock is not None else LiveMarketClock()
        )
        self.risk_gate: RiskGate = risk_gate if risk_gate is not None else RiskGate()

    def load_or_create_engine(self, *, opened_at: datetime) -> ForwardPaperEngine:
        if self.store.has_checkpoint(self.config.account_id):
            cp = self.store.load_checkpoint(self.config.account_id)
            return ForwardPaperEngine.restore(
                cp,
                staleness_policy=self.staleness_policy,
                market_clock=self.clock,
                risk_gate=self.risk_gate,
            )
        return ForwardPaperEngine(
            self.config,
            opened_at=opened_at,
            staleness_policy=self.staleness_policy,
            market_clock=self.clock,
            risk_gate=self.risk_gate,
        )

    def poll_once(
        self,
        *,
        lookback_bars: int = 5,
        decision_fn: ForwardDecisionFn | None = None,
        strategy: PureStrategy | None = None,
        now_utc: datetime | None = None,
    ) -> ForwardPollResult:
        """Fetch latest closed public klines, filter duplicates/stale bars, step wallet & save."""
        raw_now = now_utc if now_utc is not None else self.clock.now
        step_sec = int(self.config.timeframe.duration.total_seconds())
        aligned_end_ts = (int(raw_now.timestamp()) // step_sec) * step_sec
        end = datetime.fromtimestamp(aligned_end_ts, tz=UTC)
        start = end - (self.config.timeframe.duration * max(lookback_bars, 2))

        engine = self.load_or_create_engine(opened_at=start)
        batch = self.source.fetch_batch(
            self.config.market,
            self.config.timeframe,
            start,
            end,
        )
        poll_ts = now_utc if now_utc is not None else self.clock.now
        observed_map = {
            c.open_time: min(batch.pages[-1].observed_at, poll_ts) if batch.pages else poll_ts
            for c in batch.candles
        }
        result = engine.poll_and_step(
            batch.candles,
            decision_fn=decision_fn,
            strategy=strategy,
            observed_at_by_open_time=observed_map,
            polled_at=poll_ts,
        )
        self.store.save_audits(self.config.account_id, result.audits)
        self.store.save_checkpoint(result.checkpoint, saved_at=poll_ts)
        return result


def align_closed_window_end(now_utc: datetime, duration: timedelta) -> datetime:
    sec = int(duration.total_seconds())
    return datetime.fromtimestamp((int(now_utc.timestamp()) // sec) * sec, tz=UTC)
