"""SQLite persistence for the White House Situation Room (intel, weights, VIP Q&A)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from cryptoquanttrading.core.research.inspectorate import (
    ForecastOutcomeGrading,
    ImmutableForecastRecord,
    VipApprovalEntry,
)
from cryptoquanttrading.core.research.situation_room import (
    BriefingWeights,
    ImpactDirection,
    IntelDomain,
    IntelType,
    PresidentDailyBrief,
    SituationIntelItem,
    TrustTier,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe


def default_seed_situation_items() -> list[SituationIntelItem]:
    """Representative initial remarks & intel items clearly marked as examples."""
    return [
        SituationIntelItem(
            intel_id="seed_fed_chair_01",
            item_type=IntelType.OFFICIAL_REMARK,
            domain=IntelDomain.LIQUIDITY,
            trust_tier=TrustTier.TIER1_OFFICIAL,
            direction=ImpactDirection.BULLISH,
            impact_score=76,
            speaker_name="미 연준 의장 (예시)",
            speaker_role="통화정책 기자회견",
            source_name="연준 공식 회견록 (예시 사례)",
            published_at="예시 · 금일 브리핑 기준",
            surface_summary=(
                "고용 둔화 신호를 면밀히 살피고 있으며, 물가가 목표 경로에 부합하면 정책 제약 수준을 점진적으로 조정할 준비가 되어 있습니다."
            ),
            hidden_context=(
                "급격한 경기 냉각을 막기 위해 유동성 긴축 강도를 늦추겠다는 완화적 행간입니다. "
                "실제 시장에 저가 매수 거래량이 유입될 경우 추세 하단을 단단히 받쳐 주는 핵심 근거로 작동합니다."
            ),
            is_example=True,
        ),
        SituationIntelItem(
            intel_id="seed_treasury_sec_02",
            item_type=IntelType.OFFICIAL_REMARK,
            domain=IntelDomain.POLICY,
            trust_tier=TrustTier.TIER1_OFFICIAL,
            direction=ImpactDirection.NEUTRAL,
            impact_score=52,
            speaker_name="미 재무장관 (예시)",
            speaker_role="금융안정 감독 브리핑",
            source_name="재무부 공개 발언 (예시 사례)",
            published_at="예시 · 금일 브리핑 기준",
            surface_summary=(
                "디지털 자산 인프라의 제도권 편입은 자연스러운 흐름이나, 준비금 투명성과 자금세탁 방지 원칙은 엄격히 적용할 것입니다."
            ),
            hidden_context=(
                "시장 자체를 위축시키려는 전면 규제가 아니라 제도권 관리 틀을 세우겠다는 원론적 기조입니다. "
                "대형 종목에는 중립적이나 미확인 테마성 자금에는 경계 요인으로 작용합니다."
            ),
            is_example=True,
        ),
        SituationIntelItem(
            intel_id="seed_etf_flow_03",
            item_type=IntelType.MARKET_NEWS,
            domain=IntelDomain.MARKET,
            trust_tier=TrustTier.TIER2_CREDIBLE,
            direction=ImpactDirection.BULLISH,
            impact_score=68,
            speaker_name="기관 수급 집계",
            speaker_role="북미 현물 상장지수펀드 동향",
            source_name="주요 금융 매체 수급 집계 (예시 사례)",
            published_at="예시 · 최근 집계 기준",
            surface_summary=(
                "주요 현물 상장지수펀드로 기관 수탁 자금 순유입이 사흘 연속 이어지며 장중 눌림목 물량을 소화했습니다."
            ),
            hidden_context=(
                "단기 레버리지 추격 자금보다 현물 기반 대기 매수세가 유입되고 있음을 뜻하며, "
                "제2본부 이상 매매 감시망의 거래량 흐름과 일치하는지 지속 대조합니다."
            ),
            is_example=True,
        ),
        SituationIntelItem(
            intel_id="seed_strait_rumor_04",
            item_type=IntelType.FIELD_INTEL,
            domain=IntelDomain.DIPLOMACY,
            trust_tier=TrustTier.TIER3_RUMOR,
            direction=ImpactDirection.BEARISH,
            impact_score=64,
            speaker_name="익명 외교 소식통",
            speaker_role="미확인 현장 전언",
            source_name="사설 속보 채널 (예시 · 격리 대상)",
            published_at="예시 · 미확인 전언",
            surface_summary=(
                "중동 주요 해상 수송로 인근에서 우발적 마찰이 발생해 에너지 물류가 일시 지연될 수 있다는 미확인 소문이 돌고 있습니다."
            ),
            hidden_context=(
                "공식 당국 발표가 없는 3급 미확인 첩보입니다. 방첩·진위 검증실 원칙에 따라 기본 시나리오 확률 왜곡을 막기 위해 격리하며, "
                "실제 차트에서 비정상 투매 거래량이 터질 때만 경보를 격상합니다."
            ),
            is_example=True,
        ),
    ]


class SituationRoomStore:
    """Local SQLite store persisting remarks/intel, briefing weights, and Chief-of-Staff Q&A."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = Path(data_dir)
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._db_path = self._data_dir / "situation_room.sqlite3"
        self._init_schema()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS situation_state (
                    singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
                    symbol TEXT NOT NULL DEFAULT 'BTCUSDT',
                    timeframe TEXT NOT NULL DEFAULT '1h',
                    chart_weight INTEGER NOT NULL DEFAULT 25,
                    anomaly_weight INTEGER NOT NULL DEFAULT 25,
                    official_weight INTEGER NOT NULL DEFAULT 30,
                    intel_weight INTEGER NOT NULL DEFAULT 20,
                    executive_memo TEXT NOT NULL DEFAULT '',
                    last_refreshed_at TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS situation_daily_quotes (
                    symbol TEXT PRIMARY KEY,
                    venue TEXT NOT NULL,
                    received_at_utc TEXT NOT NULL,
                    bars_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS situation_intel (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    intel_id TEXT NOT NULL UNIQUE,
                    item_type TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    trust_tier TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    impact_score INTEGER NOT NULL,
                    speaker_name TEXT NOT NULL,
                    speaker_role TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    surface_summary TEXT NOT NULL,
                    hidden_context TEXT NOT NULL,
                    is_example INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS situation_qa (
                    qa_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    source_mode TEXT NOT NULL DEFAULT 'system',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS situation_brief_snapshots (
                    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    posture_level INTEGER NOT NULL,
                    up_prob_pct INTEGER NOT NULL,
                    flat_prob_pct INTEGER NOT NULL,
                    down_prob_pct INTEGER NOT NULL,
                    pattern_code TEXT NOT NULL,
                    invalidation_status TEXT NOT NULL,
                    latest_close REAL NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS inspectorate_forecasts (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    forecast_id TEXT NOT NULL UNIQUE,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    theater TEXT NOT NULL,
                    pattern_code TEXT NOT NULL,
                    issued_at_utc TEXT NOT NULL,
                    expires_at_utc TEXT NOT NULL,
                    horizon_bars INTEGER NOT NULL,
                    anchor_close TEXT NOT NULL,
                    up_prob_pct INTEGER NOT NULL,
                    flat_prob_pct INTEGER NOT NULL,
                    down_prob_pct INTEGER NOT NULL,
                    desk1_score TEXT NOT NULL,
                    desk2_score TEXT NOT NULL,
                    desk3_score TEXT NOT NULL,
                    desk4_score TEXT NOT NULL,
                    weights_chart INTEGER NOT NULL,
                    weights_anomaly INTEGER NOT NULL,
                    weights_official INTEGER NOT NULL,
                    weights_intel INTEGER NOT NULL,
                    posture_level INTEGER NOT NULL,
                    invalidation_price TEXT NOT NULL,
                    content_digest TEXT NOT NULL,
                    maturity_session TEXT
                );

                CREATE TRIGGER IF NOT EXISTS trg_inspectorate_forecasts_no_update
                BEFORE UPDATE ON inspectorate_forecasts
                BEGIN
                    SELECT RAISE(ABORT, 'immutable append-only inspectorate_forecasts ledger');
                END;

                CREATE TRIGGER IF NOT EXISTS trg_inspectorate_forecasts_no_delete
                BEFORE DELETE ON inspectorate_forecasts
                BEGIN
                    SELECT RAISE(ABORT, 'immutable append-only inspectorate_forecasts ledger');
                END;

                CREATE TABLE IF NOT EXISTS inspectorate_gradings (
                    forecast_id TEXT PRIMARY KEY REFERENCES inspectorate_forecasts(forecast_id),
                    realized_outcome TEXT NOT NULL,
                    realized_close TEXT NOT NULL,
                    realized_return_pct TEXT NOT NULL,
                    brier_score TEXT NOT NULL,
                    predicted_top TEXT NOT NULL,
                    is_hit INTEGER NOT NULL,
                    vip_hit INTEGER,
                    desk1_hit INTEGER,
                    desk2_hit INTEGER,
                    desk3_hit INTEGER,
                    desk4_hit INTEGER,
                    graded_at_utc TEXT NOT NULL,
                    outcome_bar_open_utc TEXT NOT NULL,
                    outcome_bar_known_utc TEXT NOT NULL,
                    miss_root_cause TEXT NOT NULL
                );

                CREATE TRIGGER IF NOT EXISTS trg_inspectorate_gradings_no_update
                BEFORE UPDATE ON inspectorate_gradings
                BEGIN
                    SELECT RAISE(ABORT, 'immutable append-only inspectorate_gradings ledger');
                END;

                CREATE TRIGGER IF NOT EXISTS trg_inspectorate_gradings_no_delete
                BEFORE DELETE ON inspectorate_gradings
                BEGIN
                    SELECT RAISE(ABORT, 'immutable append-only inspectorate_gradings ledger');
                END;

                CREATE TABLE IF NOT EXISTS inspectorate_approvals (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    approval_id TEXT NOT NULL UNIQUE,
                    target_type TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    vip_stance TEXT NOT NULL,
                    memo TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                );

                CREATE TRIGGER IF NOT EXISTS trg_inspectorate_approvals_no_update
                BEFORE UPDATE ON inspectorate_approvals
                BEGIN
                    SELECT RAISE(ABORT, 'immutable append-only inspectorate_approvals ledger');
                END;

                CREATE TRIGGER IF NOT EXISTS trg_inspectorate_approvals_no_delete
                BEFORE DELETE ON inspectorate_approvals
                BEGIN
                    SELECT RAISE(ABORT, 'immutable append-only inspectorate_approvals ledger');
                END;

                -- REPLACE can bypass DELETE triggers on SQLite connections with recursive triggers off.
                CREATE TRIGGER IF NOT EXISTS trg_inspectorate_forecasts_no_replace
                BEFORE INSERT ON inspectorate_forecasts
                WHEN EXISTS (SELECT 1 FROM inspectorate_forecasts WHERE seq = NEW.seq OR forecast_id = NEW.forecast_id)
                BEGIN
                    SELECT RAISE(ABORT, 'immutable append-only inspectorate_forecasts ledger');
                END;

                CREATE TRIGGER IF NOT EXISTS trg_inspectorate_gradings_no_replace
                BEFORE INSERT ON inspectorate_gradings
                WHEN EXISTS (SELECT 1 FROM inspectorate_gradings WHERE forecast_id = NEW.forecast_id)
                BEGIN
                    SELECT RAISE(ABORT, 'immutable append-only inspectorate_gradings ledger');
                END;

                CREATE TRIGGER IF NOT EXISTS trg_inspectorate_approvals_no_replace
                BEFORE INSERT ON inspectorate_approvals
                WHEN EXISTS (SELECT 1 FROM inspectorate_approvals WHERE seq = NEW.seq OR approval_id = NEW.approval_id)
                BEGIN
                    SELECT RAISE(ABORT, 'immutable append-only inspectorate_approvals ledger');
                END;

                CREATE TABLE IF NOT EXISTS korea_desk_cache (
                    source_key TEXT PRIMARY KEY,
                    payload_json TEXT,
                    succeeded_at_utc TEXT,
                    attempted_at_utc TEXT NOT NULL,
                    failed INTEGER NOT NULL CHECK (failed IN (0, 1))
                );
                """
            )
            if not any(r["name"] == "maturity_session" for r in conn.execute("PRAGMA table_info(inspectorate_forecasts)")):
                conn.execute("ALTER TABLE inspectorate_forecasts ADD COLUMN maturity_session TEXT")
            state_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(situation_state)").fetchall()
            }
            if "source_statuses_json" not in state_cols:
                conn.execute(
                    "ALTER TABLE situation_state ADD COLUMN source_statuses_json TEXT NOT NULL DEFAULT '[]'"
                )
            if "market_venue" not in state_cols:
                conn.execute(
                    "ALTER TABLE situation_state ADD COLUMN market_venue TEXT NOT NULL DEFAULT ''"
                )
            row = conn.execute(
                "SELECT singleton_id FROM situation_state WHERE singleton_id = 1"
            ).fetchone()
            if row is None:
                now_str = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M UTC")
                conn.execute(
                    """
                    INSERT INTO situation_state (
                        singleton_id, symbol, timeframe,
                        chart_weight, anomaly_weight, official_weight, intel_weight,
                        executive_memo, last_refreshed_at
                    ) VALUES (1, 'BTCUSDT', '1h', 25, 25, 30, 20, '', ?)
                    """,
                    (now_str,),
                )

            intel_count = conn.execute("SELECT COUNT(*) AS cnt FROM situation_intel").fetchone()
            if intel_count is not None and int(intel_count["cnt"]) == 0:
                for item in reversed(default_seed_situation_items()):
                    self._insert_intel_row(conn, item)

            qa_count = conn.execute("SELECT COUNT(*) AS cnt FROM situation_qa").fetchone()
            if qa_count is not None and int(qa_count["cnt"]) == 0:
                conn.execute(
                    """
                    INSERT INTO situation_qa (role, content, symbol, timeframe, source_mode, created_at)
                    VALUES (?, ?, 'BTCUSDT', '1h', 'chief_of_staff', ?)
                    """,
                    (
                        "assistant",
                        "각하, 백악관 상황실 6개 전담 본부가 가동 중입니다. 현재 관제 종목의 차트 보조지표, 이상 매매 흔적, "
                        "고위 공직자 발언 속뜻과 격리 첩보를 교차 대조해 두었으니 궁금하신 사안을 언제든 하문해 주십시오.",
                        datetime.now(tz=UTC).strftime("%H:%M"),
                    ),
                )
            conn.commit()

    def _insert_intel_row(self, conn: sqlite3.Connection, item: SituationIntelItem) -> None:
        conn.execute(
            """
            INSERT OR REPLACE INTO situation_intel (
                intel_id, item_type, domain, trust_tier, direction, impact_score,
                speaker_name, speaker_role, source_name, published_at,
                surface_summary, hidden_context, is_example
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item.intel_id,
                item.item_type.value,
                item.domain.value,
                item.trust_tier.value,
                item.direction.value,
                int(item.impact_score),
                item.speaker_name,
                item.speaker_role,
                item.source_name,
                item.published_at,
                item.surface_summary,
                item.hidden_context,
                1 if item.is_example else 0,
            ),
        )

    def load_state(self) -> dict[str, object]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM situation_state WHERE singleton_id = 1").fetchone()
            if row is None:
                return {
                    "symbol": "BTCUSDT",
                    "timeframe": "1h",
                    "weights": BriefingWeights(),
                    "executive_memo": "",
                    "last_refreshed_at": "",
                    "market_venue": "",
                    "source_statuses": [],
                }
            weights = BriefingWeights(
                chart=int(row["chart_weight"]),
                anomaly=int(row["anomaly_weight"]),
                official=int(row["official_weight"]),
                intel=int(row["intel_weight"]),
            )
            keys = set(row.keys())
            raw_statuses = str(row["source_statuses_json"]) if "source_statuses_json" in keys else "[]"
            try:
                parsed_statuses = json.loads(raw_statuses)
                if not isinstance(parsed_statuses, list):
                    parsed_statuses = []
            except json.JSONDecodeError:
                parsed_statuses = []
            return {
                "symbol": str(row["symbol"]),
                "timeframe": str(row["timeframe"]),
                "weights": weights,
                "executive_memo": str(row["executive_memo"]),
                "last_refreshed_at": str(row["last_refreshed_at"]),
                "market_venue": str(row["market_venue"]) if "market_venue" in keys else "",
                "source_statuses": parsed_statuses,
            }

    def save_context(self, symbol: str, timeframe: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE situation_state SET symbol = ?, timeframe = ? WHERE singleton_id = 1",
                (symbol, timeframe),
            )
            conn.commit()

    def save_daily_quotes(self, symbol: str, venue: str, received_at: datetime, bars: Sequence[Candle]) -> None:
        rows = [
            [bar.open_time.isoformat(), bar.known_at.isoformat(), *map(str, (bar.open, bar.high, bar.low, bar.close, bar.volume))]
            for bar in bars[-96:]
        ]
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO situation_daily_quotes VALUES (?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET venue = excluded.venue,
                    received_at_utc = excluded.received_at_utc, bars_json = excluded.bars_json
                WHERE excluded.received_at_utc >= situation_daily_quotes.received_at_utc
                """,
                (symbol, venue, received_at.astimezone(UTC).isoformat(timespec="microseconds"), json.dumps(rows)),
            )

    def load_daily_quotes(self, symbol: str) -> tuple[list[Candle], str, datetime] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM situation_daily_quotes WHERE symbol = ?", (symbol,)).fetchone()
        if row is None:
            return None
        market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol)
        bars = [
            Candle(market, Timeframe.DAY_1, datetime.fromisoformat(opened), *map(Decimal, prices),
                   available_at=datetime.fromisoformat(known))
            for opened, known, *prices in json.loads(row["bars_json"])
        ]
        return bars, row["venue"], datetime.fromisoformat(row["received_at_utc"])

    def load_korea_desk(self, key: str) -> dict[str, object] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM korea_desk_cache WHERE source_key = ?", (key,)).fetchone()
        if row is None:
            return None
        return {
            "payload": json.loads(row["payload_json"]) if row["payload_json"] is not None else None,
            "succeeded_at": row["succeeded_at_utc"], "attempted_at": row["attempted_at_utc"], "failed": bool(row["failed"]),
        }

    def save_korea_desk(self, key: str, at: datetime, payload: object = None) -> None:
        """A failed fetch updates its status but never replaces the last successful data."""
        stamp = at.astimezone(UTC).isoformat(timespec="microseconds")
        failed = payload is None
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO korea_desk_cache VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(source_key) DO UPDATE SET
                    payload_json = COALESCE(excluded.payload_json, korea_desk_cache.payload_json),
                    succeeded_at_utc = COALESCE(excluded.succeeded_at_utc, korea_desk_cache.succeeded_at_utc),
                    attempted_at_utc = excluded.attempted_at_utc, failed = excluded.failed
                WHERE excluded.attempted_at_utc >= korea_desk_cache.attempted_at_utc
                """,
                (key, None if failed else json.dumps(payload, ensure_ascii=False), None if failed else stamp, stamp, failed),
            )

    def save_weights(self, weights: BriefingWeights) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE situation_state
                SET chart_weight = ?, anomaly_weight = ?, official_weight = ?, intel_weight = ?
                WHERE singleton_id = 1
                """,
                (weights.chart, weights.anomaly, weights.official, weights.intel),
            )
            conn.commit()

    def save_executive_memo(self, memo: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE situation_state SET executive_memo = ? WHERE singleton_id = 1",
                (memo,),
            )
            conn.commit()

    def touch_refreshed_at(self, timestamp_label: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE situation_state SET last_refreshed_at = ? WHERE singleton_id = 1",
                (timestamp_label,),
            )
            conn.commit()

    def list_intel(self, limit: int = 60) -> list[SituationIntelItem]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM situation_intel ORDER BY seq DESC LIMIT ?",
                (limit,),
            ).fetchall()
        items: list[SituationIntelItem] = []
        for r in rows:
            items.append(
                SituationIntelItem(
                    intel_id=str(r["intel_id"]),
                    item_type=IntelType(str(r["item_type"])),
                    domain=IntelDomain(str(r["domain"])),
                    trust_tier=TrustTier(str(r["trust_tier"])),
                    direction=ImpactDirection(str(r["direction"])),
                    impact_score=int(r["impact_score"]),
                    speaker_name=str(r["speaker_name"]),
                    speaker_role=str(r["speaker_role"]),
                    source_name=str(r["source_name"]),
                    published_at=str(r["published_at"]),
                    surface_summary=str(r["surface_summary"]),
                    hidden_context=str(r["hidden_context"]),
                    is_example=bool(int(r["is_example"])),
                )
            )
        return items

    def upsert_intel(self, item: SituationIntelItem) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM situation_intel WHERE intel_id = ?", (item.intel_id,))
            self._insert_intel_row(conn, item)
            conn.commit()

    def upsert_many_intel(self, items: list[SituationIntelItem]) -> int:
        if not items:
            return 0
        added = 0
        with self._connect() as conn:
            existing_summaries = {
                str(r["surface_summary"]).strip().lower()
                for r in conn.execute("SELECT surface_summary FROM situation_intel").fetchall()
            }
            for item in items:
                key = item.surface_summary.strip().lower()
                if key in existing_summaries:
                    continue
                self._insert_intel_row(conn, item)
                existing_summaries.add(key)
                added += 1
            conn.commit()
        return added

    def delete_intel(self, intel_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM situation_intel WHERE intel_id = ?", (intel_id,))
            conn.commit()
            return cur.rowcount > 0

    def list_qa(self, limit: int = 30) -> list[dict[str, str]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM (SELECT * FROM situation_qa ORDER BY qa_id DESC LIMIT ?) ORDER BY qa_id ASC",
                (limit,),
            ).fetchall()
        return [
            {
                "id": str(r["qa_id"]),
                "role": str(r["role"]),
                "content": str(r["content"]),
                "symbol": str(r["symbol"]),
                "timeframe": str(r["timeframe"]),
                "source_mode": str(r["source_mode"]),
                "created_at": str(r["created_at"]),
            }
            for r in rows
        ]

    def append_qa(
        self,
        *,
        role: str,
        content: str,
        symbol: str,
        timeframe: str,
        source_mode: str = "chief_of_staff",
    ) -> None:
        now_label = datetime.now(tz=UTC).strftime("%H:%M")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO situation_qa (role, content, symbol, timeframe, source_mode, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (role, content, symbol, timeframe, source_mode, now_label),
            )
            conn.commit()

    def save_source_telemetry(self, market_venue: str, statuses: list[dict[str, object]]) -> None:
        payload = json.dumps(statuses, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                "UPDATE situation_state SET market_venue = ?, source_statuses_json = ? WHERE singleton_id = 1",
                (market_venue, payload),
            )
            conn.commit()

    def snapshot_count(self, symbol: str, timeframe: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM situation_brief_snapshots WHERE symbol = ? AND timeframe = ?",
                (symbol, timeframe),
            ).fetchone()
            return int(row["cnt"]) if row is not None else 0

    def record_brief_snapshot(self, brief: PresidentDailyBrief) -> None:
        inv_status = (
            brief.desk6.invalidation_watch.status
            if brief.desk6.invalidation_watch is not None
            else "safe"
        )
        now_str = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M UTC")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO situation_brief_snapshots (
                    symbol, timeframe, posture_level, up_prob_pct, flat_prob_pct,
                    down_prob_pct, pattern_code, invalidation_status, latest_close, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    brief.symbol,
                    brief.timeframe,
                    brief.posture_level,
                    brief.up_prob_pct,
                    brief.flat_prob_pct,
                    brief.down_prob_pct,
                    brief.desk5.pattern_code,
                    inv_status,
                    float(brief.desk1.latest_close),
                    now_str,
                ),
            )
            conn.execute(
                """
                DELETE FROM situation_brief_snapshots
                WHERE symbol = ? AND timeframe = ?
                  AND snapshot_id NOT IN (
                      SELECT snapshot_id FROM situation_brief_snapshots
                      WHERE symbol = ? AND timeframe = ?
                      ORDER BY snapshot_id DESC LIMIT 30
                  )
                """,
                (brief.symbol, brief.timeframe, brief.symbol, brief.timeframe),
            )
            conn.commit()

    def get_comparison_snapshot(self, brief: PresidentDailyBrief) -> dict[str, object] | None:
        inv_status = (
            brief.desk6.invalidation_watch.status
            if brief.desk6.invalidation_watch is not None
            else "safe"
        )
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM situation_brief_snapshots
                WHERE symbol = ? AND timeframe = ?
                ORDER BY snapshot_id DESC LIMIT 2
                """,
                (brief.symbol, brief.timeframe),
            ).fetchall()
        if not rows:
            return None
        latest = dict(rows[0])
        matches_latest = (
            int(latest["posture_level"]) == brief.posture_level
            and int(latest["up_prob_pct"]) == brief.up_prob_pct
            and str(latest["pattern_code"]) == brief.desk5.pattern_code
            and str(latest["invalidation_status"]) == inv_status
        )
        if matches_latest:
            if len(rows) >= 2:
                return dict(rows[1])
            return None
        return latest

    def append_inspectorate_forecast(self, record: ImmutableForecastRecord) -> bool:
        """Append an immutable forecast snapshot (returns False if already locked)."""
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT forecast_id FROM inspectorate_forecasts WHERE forecast_id = ?",
                (record.forecast_id,),
            ).fetchone()
            if existing is not None:
                return False
            conn.execute(
                """
                INSERT INTO inspectorate_forecasts (
                    forecast_id, symbol, timeframe, theater, pattern_code,
                    issued_at_utc, expires_at_utc, horizon_bars, anchor_close,
                    up_prob_pct, flat_prob_pct, down_prob_pct,
                    desk1_score, desk2_score, desk3_score, desk4_score,
                    weights_chart, weights_anomaly, weights_official, weights_intel,
                    posture_level, invalidation_price, content_digest, maturity_session
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.forecast_id,
                    record.symbol,
                    record.timeframe,
                    record.theater,
                    record.pattern_code,
                    record.issued_at_utc.astimezone(UTC).isoformat(),
                    record.expires_at_utc.astimezone(UTC).isoformat(),
                    int(record.horizon_bars),
                    str(record.anchor_close),
                    int(record.up_prob_pct),
                    int(record.flat_prob_pct),
                    int(record.down_prob_pct),
                    str(record.desk1_score),
                    str(record.desk2_score),
                    str(record.desk3_score),
                    str(record.desk4_score),
                    int(record.weights_chart),
                    int(record.weights_anomaly),
                    int(record.weights_official),
                    int(record.weights_intel),
                    int(record.posture_level),
                    str(record.invalidation_price),
                    record.content_digest,
                    record.maturity_session.isoformat() if record.maturity_session else None,
                ),
            )
            conn.commit()
            return True

    def list_inspectorate_forecasts(self, limit: int = 200) -> list[ImmutableForecastRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM inspectorate_forecasts ORDER BY seq ASC LIMIT ?",
                (limit,),
            ).fetchall()
            return self._forecast_records(conn, rows)

    @staticmethod
    def _forecast_records(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[ImmutableForecastRecord]:
        if not rows:
            return []
        stance_rows = conn.execute(
            """
            SELECT target_id, vip_stance, created_at_utc FROM inspectorate_approvals
            WHERE target_type = 'forecast_call' AND decision = 'approved' AND vip_stance IN ('up', 'flat', 'down')
            ORDER BY seq ASC
            """
        ).fetchall()
        stances: dict[str, list[tuple[datetime, str]]] = {}
        for r in stance_rows:
            stances.setdefault(str(r["target_id"]), []).append(
                (datetime.fromisoformat(str(r["created_at_utc"])).astimezone(UTC), str(r["vip_stance"]))
            )
        out: list[ImmutableForecastRecord] = []
        for r in rows:
            fid = str(r["forecast_id"])
            issued = datetime.fromisoformat(str(r["issued_at_utc"])).astimezone(UTC)
            deadline = issued + Timeframe(str(r["timeframe"])).duration
            stance = next((s for t, s in stances.get(fid, ()) if issued <= t < deadline), "none")
            out.append(
                ImmutableForecastRecord(
                    forecast_id=fid,
                    symbol=str(r["symbol"]),
                    timeframe=str(r["timeframe"]),
                    theater=str(r["theater"]),
                    pattern_code=str(r["pattern_code"]),
                    issued_at_utc=issued,
                    expires_at_utc=datetime.fromisoformat(str(r["expires_at_utc"])).astimezone(UTC),
                    horizon_bars=int(r["horizon_bars"]),
                    anchor_close=Decimal(str(r["anchor_close"])),
                    up_prob_pct=int(r["up_prob_pct"]),
                    flat_prob_pct=int(r["flat_prob_pct"]),
                    down_prob_pct=int(r["down_prob_pct"]),
                    desk1_score=Decimal(str(r["desk1_score"])),
                    desk2_score=Decimal(str(r["desk2_score"])),
                    desk3_score=Decimal(str(r["desk3_score"])),
                    desk4_score=Decimal(str(r["desk4_score"])),
                    weights_chart=int(r["weights_chart"]),
                    weights_anomaly=int(r["weights_anomaly"]),
                    weights_official=int(r["weights_official"]),
                    weights_intel=int(r["weights_intel"]),
                    posture_level=int(r["posture_level"]),
                    invalidation_price=Decimal(str(r["invalidation_price"])),
                    content_digest=str(r["content_digest"]),
                    vip_stance=stance,
                    maturity_session=date.fromisoformat(r["maturity_session"]) if r["maturity_session"] else None,
                )
            )
        return out

    def get_inspectorate_forecast(self, forecast_id: str) -> ImmutableForecastRecord | None:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM inspectorate_forecasts WHERE forecast_id = ?", (forecast_id,)).fetchall()
            records = self._forecast_records(conn, rows)
            return records[0] if records else None

    def list_ungraded_due_forecasts(self, as_of_utc: datetime) -> list[ImmutableForecastRecord]:
        ref_iso = as_of_utc.astimezone(UTC).isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                    """
                    SELECT f.*
                    FROM inspectorate_forecasts f
                    LEFT JOIN inspectorate_gradings g ON f.forecast_id = g.forecast_id
                    WHERE g.forecast_id IS NULL AND f.expires_at_utc <= ?
                    ORDER BY f.seq ASC
                    """,
                    (ref_iso,),
            ).fetchall()
            return self._forecast_records(conn, rows)

    def save_inspectorate_grading(self, grading: ForecastOutcomeGrading) -> bool:
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT forecast_id FROM inspectorate_gradings WHERE forecast_id = ?",
                (grading.forecast_id,),
            ).fetchone()
            if existing is not None:
                return False
            conn.execute(
                """
                INSERT INTO inspectorate_gradings (
                    forecast_id, realized_outcome, realized_close, realized_return_pct,
                    brier_score, predicted_top, is_hit, vip_hit,
                    desk1_hit, desk2_hit, desk3_hit, desk4_hit,
                    graded_at_utc, outcome_bar_open_utc, outcome_bar_known_utc, miss_root_cause
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    grading.forecast_id,
                    grading.realized_outcome,
                    str(grading.realized_close),
                    str(grading.realized_return_pct),
                    str(grading.brier_score),
                    grading.predicted_top,
                    1 if grading.is_hit else 0,
                    (1 if grading.vip_hit else 0) if grading.vip_hit is not None else None,
                    (1 if grading.desk1_hit else 0) if grading.desk1_hit is not None else None,
                    (1 if grading.desk2_hit else 0) if grading.desk2_hit is not None else None,
                    (1 if grading.desk3_hit else 0) if grading.desk3_hit is not None else None,
                    (1 if grading.desk4_hit else 0) if grading.desk4_hit is not None else None,
                    grading.graded_at_utc.astimezone(UTC).isoformat(),
                    grading.outcome_bar_open_utc.astimezone(UTC).isoformat(),
                    grading.outcome_bar_known_utc.astimezone(UTC).isoformat(),
                    grading.miss_root_cause,
                ),
            )
            conn.commit()
            return True

    def list_inspectorate_gradings(self, limit: int = 200) -> list[ForecastOutcomeGrading]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM inspectorate_gradings ORDER BY graded_at_utc ASC LIMIT ?",
                (limit,),
            ).fetchall()

        def _opt_bool(v: object) -> bool | None:
            if v is None:
                return None
            return bool(int(v))  # type: ignore[arg-type]

        return [
            ForecastOutcomeGrading(
                forecast_id=str(r["forecast_id"]),
                realized_outcome=str(r["realized_outcome"]),
                realized_close=Decimal(str(r["realized_close"])),
                realized_return_pct=Decimal(str(r["realized_return_pct"])),
                brier_score=Decimal(str(r["brier_score"])),
                predicted_top=str(r["predicted_top"]),
                is_hit=bool(int(r["is_hit"])),
                vip_hit=_opt_bool(r["vip_hit"]),
                desk1_hit=_opt_bool(r["desk1_hit"]),
                desk2_hit=_opt_bool(r["desk2_hit"]),
                desk3_hit=_opt_bool(r["desk3_hit"]),
                desk4_hit=_opt_bool(r["desk4_hit"]),
                graded_at_utc=datetime.fromisoformat(str(r["graded_at_utc"])).astimezone(UTC),
                outcome_bar_open_utc=datetime.fromisoformat(str(r["outcome_bar_open_utc"])).astimezone(UTC),
                outcome_bar_known_utc=datetime.fromisoformat(str(r["outcome_bar_known_utc"])).astimezone(UTC),
                miss_root_cause=str(r["miss_root_cause"]),
            )
            for r in rows
        ]

    def append_inspectorate_approval(self, entry: VipApprovalEntry, *, weights: BriefingWeights | None = None) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO inspectorate_approvals (
                    approval_id, target_type, target_id, decision, vip_stance, memo, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.approval_id,
                    entry.target_type,
                    entry.target_id,
                    entry.decision,
                    entry.vip_stance,
                    entry.memo,
                    entry.created_at_utc.astimezone(UTC).isoformat(),
                ),
            )
            if weights is not None:
                conn.execute(
                    """
                    UPDATE situation_state SET chart_weight = ?, anomaly_weight = ?, official_weight = ?, intel_weight = ?
                    WHERE singleton_id = 1
                    """,
                    (weights.chart, weights.anomaly, weights.official, weights.intel),
                )
            conn.commit()

    def list_inspectorate_approvals(
        self, limit: int = 100, *, include_weight_since: datetime | None = None,
    ) -> list[VipApprovalEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM inspectorate_approvals
                WHERE seq IN (SELECT seq FROM inspectorate_approvals ORDER BY seq DESC LIMIT ?)
                   OR (target_type = 'weight_proposal' AND created_at_utc >= ?)
                ORDER BY seq ASC
                """,
                (limit, include_weight_since.astimezone(UTC).isoformat() if include_weight_since else None),
            ).fetchall()
        return [
            VipApprovalEntry(
                approval_id=str(r["approval_id"]),
                target_type=str(r["target_type"]),
                target_id=str(r["target_id"]),
                decision=str(r["decision"]),
                vip_stance=str(r["vip_stance"]),
                memo=str(r["memo"]),
                created_at_utc=datetime.fromisoformat(str(r["created_at_utc"])).astimezone(UTC),
            )
            for r in rows
        ]

    def pattern_graded_counts(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT f.pattern_code, COUNT(*) AS cnt
                FROM inspectorate_forecasts f
                JOIN inspectorate_gradings g ON f.forecast_id = g.forecast_id
                GROUP BY f.pattern_code
                """
            ).fetchall()
        return {str(r["pattern_code"]): int(r["cnt"]) for r in rows}
