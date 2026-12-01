"""Phase 12 pure domain modules for multi-asset sessions, time sync, adjustments & theaters."""

from cryptoquanttrading.core.markets.adjustments import (
    CorporateAction,
    CorporateActionType,
    apply_corporate_actions,
    bar_turnover,
)
from cryptoquanttrading.core.markets.events import (
    EventCategory,
    EventImpact,
    EventStandbyReport,
    ScheduledMarketEvent,
    build_scheduled_events,
    evaluate_event_standby,
)
from cryptoquanttrading.core.markets.feed_contract import (
    DataSourceKind,
    NormalizedSourceRecord,
    UnifiedDataSource,
    UnifiedSourceResult,
    run_unified_sources,
)
from cryptoquanttrading.core.markets.sessions import (
    CalendarOverride,
    MarketSessionState,
    SessionSnapshot,
    evaluate_market_session,
    is_closure_gap,
    krx_market_holidays,
    session_open_close_utc,
    us_early_closes,
    us_market_holidays,
)
from cryptoquanttrading.core.markets.theaters import (
    THEATER_PROFILES,
    TheaterRuleProfile,
    get_theater_profile,
)
from cryptoquanttrading.core.markets.time_sync import (
    AlignedCrossMarketPoint,
    align_cross_market_series,
    common_session_close_anchors,
    ensure_utc,
    format_kst,
    to_kst,
)

__all__ = [
    "AlignedCrossMarketPoint",
    "CalendarOverride",
    "CorporateAction",
    "CorporateActionType",
    "DataSourceKind",
    "EventCategory",
    "EventImpact",
    "EventStandbyReport",
    "MarketSessionState",
    "NormalizedSourceRecord",
    "ScheduledMarketEvent",
    "SessionSnapshot",
    "THEATER_PROFILES",
    "TheaterRuleProfile",
    "UnifiedDataSource",
    "UnifiedSourceResult",
    "align_cross_market_series",
    "apply_corporate_actions",
    "bar_turnover",
    "build_scheduled_events",
    "common_session_close_anchors",
    "ensure_utc",
    "evaluate_event_standby",
    "evaluate_market_session",
    "format_kst",
    "get_theater_profile",
    "is_closure_gap",
    "krx_market_holidays",
    "run_unified_sources",
    "session_open_close_utc",
    "to_kst",
    "us_early_closes",
    "us_market_holidays",
]
