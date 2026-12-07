import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { SituationRoomPayload, TaskRecord } from "../../src/api/types";
import { Layout } from "../../src/components/Layout";
import { SettingsModal } from "../../src/components/SettingsModal";
import { ChartSurveillancePage } from "../../src/pages/ChartSurveillancePage";
import { ConnectionSettingsPage } from "../../src/pages/ConnectionSettingsPage";
import { ExecutiveBriefPage } from "../../src/pages/ExecutiveBriefPage";
import { IntelVerificationPage } from "../../src/pages/IntelVerificationPage";
import { ScenarioCommandPage } from "../../src/pages/ScenarioCommandPage";
import { useWorkspaceStore } from "../../src/store/useWorkspaceStore";

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const themeSummary = { gain: [{ id: "semi", name: "반도체", relative: 2.5 }], loss: [], funds: [], month: "", jobs: [], benchmarks: {}, observed: 2 };
const responseFor = (data: unknown) => ({ ok: true, text: async () => JSON.stringify(data) });

function makeSituationFixture(calm = false): SituationRoomPayload {
  return {
    live_trading_enabled: false,
    simulation_only: true,
    symbol: "BTCUSDT",
    symbol_label: "BTCUSDT · 비트코인",
    supported_symbols: [
      { value: "BTCUSDT", label: "비트코인", market: "crypto", asset_class: "crypto", daily_only: false },
      { value: "ETHUSDT", label: "이더리움", market: "crypto", asset_class: "crypto", daily_only: false },
      { value: "KOSPI", label: "코스피", market: "kr_equity", asset_class: "index", daily_only: true },
      { value: "005930", label: "삼성전자", market: "kr_equity", asset_class: "equity", daily_only: true },
      { value: "NDX", label: "나스닥 100 지수", market: "us_equity", asset_class: "index", daily_only: true },
      { value: "QQQ", label: "나스닥 100 ETF (QQQ)", market: "us_equity", asset_class: "etf", daily_only: true },
    ],
    timeframe: "1h",
    timeframe_label: "1시간 흐름",
    supported_timeframes: [
      { value: "1h", label: "1시간 흐름" },
      { value: "4h", label: "4시간 흐름" },
    ],
    theater: "crypto",
    theater_label: "코인 전구",
    session_status: {
      calendar_code: "CRYPTO_24_7",
      state: "continuous_24_7",
      state_label: "24시간 가동",
      is_trading_active: true,
      is_regular: true,
      local_timezone: "UTC",
      local_time_str: "2026-11-27 04:00 UTC",
      kst_time_str: "2026-11-27 13:00 KST",
      as_of_utc: "2026-11-27T04:00:00Z",
    },
    theater_sessions: [
      {
        theater: "crypto",
        theater_label: "코인 전구",
        calendar_code: "CRYPTO_24_7",
        state: "continuous_24_7",
        state_label: "24시간 가동",
        is_trading_active: true,
        is_regular: true,
        local_timezone: "UTC",
        local_time_str: "2026-11-27 04:00 UTC",
        kst_time_str: "2026-11-27 13:00 KST",
        as_of_utc: "2026-11-27T04:00:00Z",
      },
      {
        theater: "us_equity",
        theater_label: "미국 주식·ETF 전구",
        calendar_code: "US_EQUITY",
        state: "closed",
        state_label: "장 마감",
        is_trading_active: false,
        is_regular: false,
        local_timezone: "America/New_York",
        local_time_str: "2026-11-26 23:00",
        kst_time_str: "2026-11-27 13:00 KST",
        as_of_utc: "2026-11-27T04:00:00Z",
        is_delayed: true,
      },
    ],
    is_delayed: false,
    event_standby: {
      is_standby: true,
      standby_label: "이벤트 대기 · 미 연준 FOMC 금리 결정 (18시간 전)",
      widen_scenario_dispersion: true,
      standby_events: [],
      next_event: null,
    },
    cross_market: {
      coupling: {
        regime: "coupled_risk_on",
        regime_label: "동반 위험선호",
        correlation: 0.68,
        btc_change_pct: 1.5,
        qqq_change_pct: 0.9,
        breakdown_detected: false,
        summary_line: "비트코인과 나스닥이 같은 방향입니다.",
      },
      headwind: {
        headwind_active: false,
        us10y_level: 4.25,
        us10y_change_bp: 1.0,
        dxy_level: 105.8,
        dxy_change_pct: 0.1,
        status_label: "거시 압력 보통",
        summary_line: "금리·달러 압력이 안정적입니다.",
      },
      kimchi_premium: {
        premium_pct: 1.2,
        status_label: "김프 정상 (+1.2%)",
        tone: "neutral",
        summary_line: "정상 범위입니다.",
      },
      vip_agendas: [
        { agenda_id: "agenda_coupling", tag: "크로스마켓 · ⑬", title: "동반 위험선호", detail: "비트코인과 나스닥이 같은 방향입니다.", tone: "bull" },
        { agenda_id: "agenda_macro", tag: "거시 유동성 · ⑪", title: "거시 압력 보통", detail: "금리·달러 안정", tone: "neutral" },
        { agenda_id: "agenda_event", tag: "48시간 일정", title: "이벤트 대기 경계", detail: "FOMC 18시간 전", tone: "warn" },
      ],
    },
    data_origin: "LIVE",
    data_origin_label: "실시간 공개 거래소 시세",
    last_refreshed_at: "2026-11-27 04:00 UTC",
    ai_enabled: true,
    feed_warnings: [],
    brief: {
      symbol: "BTCUSDT",
      timeframe: "1h",
      posture_level: 4,
      posture_label: "4단계 · 우호적 흐름 (분할 대응 구간)",
      posture_tag: "BULLISH_WATCH",
      composite_score: 34.5,
      up_prob_pct: 54,
      flat_prob_pct: 30,
      down_prob_pct: 16,
      vip_summary: {
        essence: "BTCUSDT 현재 상승 정배열과 매수 유입 우세가 유지되고 있습니다.",
        crosscheck: "공식 발언 완화 신호와 실제 저가 매수 거래량이 서로 일치합니다.",
        directive: "핵심 지지선 $86,500 이탈 전까지 분할 우호 관점을 유지하십시오.",
      },
      desk1_technical: {
        latest_close: 88420.5,
        price_change_pct: 1.25,
        sma_fast_period: 7,
        sma_slow_period: 25,
        sma_fast: 88100,
        sma_slow: 87400,
        rsi_14: 58.4,
        channel_upper: 89500,
        channel_middle: 88000,
        channel_lower: 86500,
        channel_position_pct: 64,
        support_price: 86500,
        resistance_price: 89500,
        trend_label: "상승 정배열 순항",
        trend_detail: "단기선이 장기선 위에 위치한 안정적 상승 구조입니다.",
        rsi_label: "매수 에너지 우위",
        rsi_detail: "과열 부담 없이 매수세가 우위를 점하고 있습니다.",
        channel_label: "통로 중단 상방",
        channel_detail: "변동성 통로 중심선 위에서 순항 중입니다.",
        summary_line: "단기·장기 정배열 유지 · 핵심 지지 $86,500",
        technical_score: 42,
        sma_fast_points: [{ timestamp_ms: 1732676400000, value: 88100 }],
        sma_slow_points: [{ timestamp_ms: 1732676400000, value: 87400 }],
        channel_upper_points: [{ timestamp_ms: 1732676400000, value: 89500 }],
        channel_lower_points: [{ timestamp_ms: 1732676400000, value: 86500 }],
        rsi_points: [{ timestamp_ms: 1732676400000, value: 58.4 }],
      },
      desk2_anomaly: {
        alert_level: calm ? "평온" : "주의",
        flow_bias_label: calm ? "특이 수급 쏠림 없음" : "이상 매수 자금 유입 우세",
        latest_volume_multiple: calm ? 1.0 : 2.4,
        recent_anomaly_count: calm ? 0 : 1,
        summary_line: calm ? "비정상 거래 폭증 없이 평온합니다." : "평균 2.4배 매수 거래량 포착",
        flow_score: calm ? 0 : 35,
        events: calm
          ? []
          : [
              {
                timestamp_ms: 1732676400000,
                iso_time: "2026-11-27T03:00:00Z",
                kind: "volume_explosion",
                kind_label: "거래량 2.4배 폭증 (대량 매수 유입)",
                severity: "주의",
                is_bullish_flow: true,
                price: 88420.5,
                volume_multiple: 2.4,
                price_change_pct: 1.25,
                explanation: "평소 대비 2.4배 매수 체결이 유입되었습니다.",
              },
            ],
      },
      desk3_official_remarks: [
        {
          intel_id: "off_1",
          item_type: "official_remark",
          item_type_label: "고위 공직자 발언",
          domain: "liquidity",
          domain_label: "금리 · 유동성",
          trust_tier: "tier1_official",
          trust_tier_label: "1급 공식 확인",
          direction: "bullish",
          direction_label: "완화 · 상승 호재",
          impact_score: 78,
          speaker_name: "미 연준 의장 (예시)",
          speaker_role: "통화정책 회견",
          source_name: "연준 회견록",
          published_at: "예시 · 금일 기준",
          surface_summary: "정책 제약 수준을 점진적으로 조정할 준비가 되어 있습니다.",
          hidden_context: "유동성 긴축 강도를 완화하겠다는 행간 신호입니다.",
          is_example: true,
          is_rumor: false,
          cross_check_note: "차트 매수 수급과 방향 일치",
        },
      ],
      desk4_all_intel: [
        {
          intel_id: "off_1",
          item_type: "official_remark",
          item_type_label: "고위 공직자 발언",
          domain: "liquidity",
          domain_label: "금리 · 유동성",
          trust_tier: "tier1_official",
          trust_tier_label: "1급 공식 확인",
          direction: "bullish",
          direction_label: "완화 · 상승 호재",
          impact_score: 78,
          speaker_name: "미 연준 의장 (예시)",
          speaker_role: "통화정책 회견",
          source_name: "연준 회견록",
          published_at: "예시 · 금일 기준",
          surface_summary: "정책 제약 수준을 점진적으로 조정할 준비가 되어 있습니다.",
          hidden_context: "유동성 긴축 강도를 완화하겠다는 행간 신호입니다.",
          is_example: true,
          is_rumor: false,
          cross_check_note: "차트 매수 수급과 방향 일치",
        },
        {
          intel_id: "rum_1",
          item_type: "field_intel",
          item_type_label: "현장 첩보",
          domain: "diplomacy",
          domain_label: "외교 · 지정학",
          trust_tier: "tier3_rumor",
          trust_tier_label: "3급 격리 루머",
          direction: "bearish",
          direction_label: "긴축 · 하락 경계",
          impact_score: 62,
          speaker_name: "익명 소식통",
          speaker_role: "미확인 전언",
          source_name: "사설 채널",
          published_at: "예시",
          surface_summary: "미확인 해상 물류 지연 루머",
          hidden_context: "단독 판단에서 격리하고 거래량만 감시합니다.",
          is_example: true,
          is_rumor: true,
          cross_check_note: "3급 미확인 첩보 격리 완료",
        },
      ],
      desk5_verification: {
        pattern_code: "CONFIRMED_BULL",
        pattern_title: "정방향 확증 상승",
        alignment_status: "부서 간 일치 · 확증",
        summary_verdict: "공식 완화 발언과 매수 거래량이 일치합니다.",
        detail_explanation: "3급 루머 1건은 확률 계산에서 격리했습니다.",
        official_score: 40,
        intel_score: 30,
        verified_count: 1,
        official_count: 1,
        quarantined_rumor_count: 1,
        cross_adjustment: 10,
        evidence_links: [
          {
            ref_id: "desk1-trend",
            category_label: "제1본부 차트",
            title: "상승 정배열 순항",
            reason: "단기·장기 정배열 유지",
            stance: "bullish",
          },
        ],
      },
      desk6_red_team: {
        dissent_headline: "기대감 선반영 후 차익 매물 출회 가능성 점검",
        dissent_detail: "지지선 이탈 시 추세 훼손 가능성을 열어 두어야 합니다.",
        blind_spots: ["단기 차익 실현 물량"],
        invalidation_price: 86500,
        invalidation_rule: "$86,500 하향 이탈 시 상승 우위 판단 즉시 폐기",
        invalidation_watch: {
          status: calm ? "safe" : "approaching",
          status_label: calm ? "안전 거리 유지" : "폐기선 접근 주의",
          headline: calm ? "여유 유지 중" : "폐기 기준선까지 1.10% 남아 접근 경보가 켜졌습니다.",
          detail: "직전 마감 봉 기준",
          distance_pct: calm ? 4.2 : 1.1,
          checked_closed_close: 87450,
          checked_bar_time: "11-27 03:00 UTC",
          skipped_incomplete_bars: 0,
        },
      },
      freshness: {
        level: "fresh",
        label: "실시간 양호",
        stale_minutes: 0,
        confidence_multiplier: 1.0,
        extremes_suppressed: false,
        notice: "최신 시세 기준으로 정상 판독 중입니다.",
      },
      scenarios: [
        {
          code: "bull",
          title: "강세 확장 시나리오",
          stance: "bullish",
          probability_pct: 54,
          trigger_condition: "$89,500 거래량 동반 돌파 시",
          target_zone: "$89,500 ~ $92,000",
          vip_action: "눌림목 지지 확인 후 분할 대응",
          invalidation_line: "$86,500 이탈 시 폐기",
        },
        {
          code: "base",
          title: "박스권 수렴 시나리오",
          stance: "neutral",
          probability_pct: 30,
          trigger_condition: "추가 정책 발표 대기 시",
          target_zone: "$86,500 ~ $89,500",
          vip_action: "추격 매수 자제 및 관망",
          invalidation_line: "상·하단 거래량 동반 이탈 시 종료",
        },
        {
          code: "bear",
          title: "약세 반전 시나리오",
          stance: "bearish",
          probability_pct: 16,
          trigger_condition: "$86,500 대량 매도 붕괴 시",
          target_zone: "$84,000 방어 탐색",
          vip_action: "즉시 방어 태세 전환",
          invalidation_line: "$89,500 재탈환 시 해제",
        },
      ],
      weights: { chart: 25, anomaly: 25, official: 30, intel: 20 },
    },
    chart_series: {
      candles: [
        {
          timestamp_ms: 1732676400000,
          open: 87900,
          high: 88600,
          low: 87800,
          close: 88420.5,
          volume: 320,
          bullish: true,
          is_volume_spike: !calm,
        },
      ],
    },
    executive_memo: "비서실장 종합 메모입니다.",
    brief_delta: "지난 보고 대비: 상승 확률 +6%p",
    timeframe_consensus: {
      dominant_stance: "bullish",
      aligned_count: 3,
      total_count: 4,
      summary_line: "4개 시간 단위 중 3개 상승 합의 (완성 봉 기준)",
      votes: [
        { timeframe: "15m", label: "15분", stance: "bullish", stance_label: "상승", score: 25, closed_bars: 40 },
        { timeframe: "1h", label: "1시간", stance: "bullish", stance_label: "상승", score: 42, closed_bars: 40 },
        { timeframe: "4h", label: "4시간", stance: "bullish", stance_label: "상승", score: 30, closed_bars: 40 },
        { timeframe: "1d", label: "일간", stance: "neutral", stance_label: "중립", score: 5, closed_bars: 40 },
      ],
    },
    source_statuses: [
      { name: "Bybit 현물 시세", kind: "market", status: "ok", item_count: 96, last_ok_at: "04:00 UTC", message: "정상" },
    ],
    ai_stats: {
      configured: true,
      daily_used: 2,
      daily_limit: 50,
      budget_exhausted: false,
      cache_hits: 1,
      fast_model: "gpt-6-luna",
      reasoning_model: "gpt-6-luna",
    },
    qa_messages: [
      {
        id: "1",
        role: "assistant",
        content: "각하, 6개 본부 브리핑이 준비되었습니다.",
        symbol: "BTCUSDT",
        timeframe: "1h",
        source_mode: "chief_of_staff",
        created_at: "04:00",
      },
    ],
  };
}

describe("White House Situation Room 4-Screen Suite", () => {
  beforeEach(() => {
    useWorkspaceStore.setState({ settingsOpen: false, activeTask: null, refreshTask: null });
    useWorkspaceStore.getState().clearBanner();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders ExecutiveBriefPage with VIP 3-line summary, Desk 5/6, and zero live order buttons", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => responseFor(url.endsWith("/themes/summary") ? themeSummary : makeSituationFixture(false))),
    );

    wrap(<ExecutiveBriefPage />);
    expect(await screen.findByRole("heading", { name: "시장 경계 태세" })).toBeVisible();
    expect(await screen.findByRole("link", { name: /반도체.*2\.50%p/ })).toHaveAttribute("href", "/themes?theme=semi");
    const overview = screen.getByRole("region", { name: "지금 상황" });
    expect(overview).toHaveTextContent("4단계 · 우호적 흐름");
    expect(overview).toHaveTextContent(makeSituationFixture(false).brief.vip_summary.directive);
    expect(screen.queryByText("지금 할 일 없어요.")).not.toBeInTheDocument();
    expect(screen.getByText("자동매매 미연결")).toBeVisible();
    expect(screen.queryByRole("heading", { name: /4단계 · 우호적 흐름/ })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "가격 흐름과 대응 시나리오" })).toBeVisible();
    fireEvent.click(screen.getByText("왜 이렇게 판단했나요?"));
    expect(await screen.findByTestId("vip-three-lines")).toHaveTextContent("핵심 본질");
    expect(screen.queryByTestId("desk-signal-matrix")).not.toBeInTheDocument();
    expect(screen.getByTestId("redteam-invalidation")).toHaveTextContent("$86,500.00");
    expect(screen.getByTestId("brief-delta-line")).toHaveTextContent("상승 확률 +6%p");
    const dossier = screen.getByRole("region", { name: "VIP 일일 종합 결재판" });
    expect(dossier.querySelector(".pdb-submeta .pill")).toBeNull();
    expect(dossier).not.toHaveTextContent("코인 전구 · 24시간 가동");
    expect(screen.getByTestId("vip-agenda-cards")).toHaveTextContent("크로스마켓 · ⑬");
    expect(screen.getByTestId("invalidation-watch-badge")).toHaveTextContent("폐기선 접근 주의");
    expect(screen.getByTestId("timeframe-consensus")).toHaveTextContent("3개 상승 합의");
    expect(screen.queryByTestId("source-status-strip")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("toggle-evidence-btn"));
    expect(screen.getByTestId("evidence-trace-list")).toHaveTextContent("상승 정배열 순항");

    expect(screen.queryByRole("button", { name: /실거래|실주문|매수 주문|매도 주문/ })).toBeNull();
  });

  it("distinguishes a delayed daily quote from its reception time and example automation", async () => {
    const fixture = makeSituationFixture();
    fixture.symbol = "KOSPI";
    fixture.symbol_label = "코스피";
    fixture.theater = "kr_equity";
    fixture.timeframe = "1d";
    fixture.timeframe_label = "일간 흐름";
    fixture.instrument = {
      symbol: "KOSPI", display_name_ko: "코스피", asset_class: "index", asset_class_label: "지수",
      theater: "kr_equity", theater_label: "한국 주식 전구", venue: "krx", currency: "PTS",
      calendar_code: "KR_EQUITY", tick_size: "0.01", lot_size: "1",
    };
    const bar = fixture.chart_series.candles[0];
    fixture.chart_series.candles = [
      { ...bar, timestamp_ms: Date.parse("2026-11-25"), open: 5120, high: 5250, low: 5090, close: 5221.17 },
      { ...bar, timestamp_ms: Date.parse("2026-11-26"), open: 5240, high: 5300, low: 5210, close: 5284.58 },
    ];
    fixture.brief.desk1_technical.support_price = 5100;
    fixture.brief.desk1_technical.resistance_price = 5300;
    fixture.brief.desk6_red_team.invalidation_price = 5300;
    fixture.data_origin = "DELAYED";
    fixture.is_delayed = true;
    fixture.brief.posture_level = 2;
    fixture.brief.posture_label = "2단계 · 경계 강화 (하방·변동성 주의)";
    fixture.brief.vip_summary.directive = "지수 회복과 거래량 안정 여부를 확인해 주세요.";
    fixture.source_statuses = [{
      name: "Yahoo Finance 일간 시세", kind: "market", status: "delayed", item_count: 2,
      last_ok_at: "04:00 UTC", received_at_utc: "2026-11-27T04:00:00+00:00", message: "무료 일봉으로 수신했어요.",
    }];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, text: async () => JSON.stringify(fixture) }));

    wrap(<ExecutiveBriefPage />);
    expect(await screen.findByRole("heading", { name: "코스피" })).toBeVisible();
    expect(screen.getByText("5,284.58p")).toBeVisible();
    expect(screen.getByText("(지연)")).toBeVisible();
    expect(screen.getByText("+1.21%")).toBeVisible();
    expect(screen.getByText(fixture.brief.posture_label)).toBeVisible();
    expect(screen.getByText(fixture.brief.vip_summary.directive)).toBeVisible();
    expect(screen.queryByText("지연 시세를 보고 있어요.")).not.toBeInTheDocument();
    expect(screen.getByText("자동매매 미연결")).toBeVisible();
    expect(screen.getByText("마지막 시세 수신")).toBeVisible();
    expect(screen.getByText("마지막 일간 시세")).toBeVisible();
    expect(screen.getByText("2026년 11월 26일")).toHaveAttribute("datetime", "2026-11-26T00:00:00.000Z");
    expect(screen.getByText(/11월 27일.*13:00 한국 시간/)).toHaveAttribute("datetime", "2026-11-27T04:00:00.000Z");
    fireEvent.click(screen.getByText("시세 상태 보기"));
    expect(screen.getByText(/Yahoo Finance 일간 시세/)).toBeVisible();
    expect(screen.getByText("장중 움직임은 일간 시세에 바로 반영되지 않아요.")).toBeVisible();
    fireEvent.click(screen.getByText("왜 이렇게 판단했나요?"));
    const map = await screen.findByRole("region", { name: "가격 흐름과 대응 시나리오" });
    expect(screen.getByRole("img", { name: /가격 캔들: 마지막 가격 5,284.58p.*강조 구간: 지지선과 저항선 사이/ })).toBeVisible();
    expect(screen.getByRole("button", { name: /횡보 30%/, pressed: true })).toBeVisible();
    expect(map).toHaveTextContent(fixture.brief.scenarios[1].trigger_condition);
    fireEvent.click(screen.getByRole("button", { name: /상승 54%/, pressed: false }));
    expect(screen.getByRole("img", { name: /강조 구간: 저항선 위 돌파/ })).toBeVisible();
    expect(map).toHaveTextContent(fixture.brief.scenarios[0].trigger_condition);
    fireEvent.click(screen.getByRole("button", { name: /하락 16%/, pressed: false }));
    expect(screen.getByRole("img", { name: /강조 구간: 지지선 아래 이탈/ })).toBeVisible();
    expect(map).toHaveTextContent(fixture.brief.scenarios[2].trigger_condition);
    fireEvent.click(screen.getByText("모의 자동매매 화면 예시"));
    expect(screen.getByText(/현재 상태가 아니며/)).toBeVisible();
    expect(screen.getByText("주문 중단 예시")).toBeVisible();
  });

  it("uses stale-quote guidance even when the market rose, without claiming an order pause", async () => {
    const fixture = makeSituationFixture();
    fixture.brief.freshness!.level = "stale";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, text: async () => JSON.stringify(fixture) }));

    wrap(<ExecutiveBriefPage />);
    expect(await screen.findByText("마지막으로 확인한 시세가 오래됐어요.")).toBeVisible();
    expect(screen.getByText("이전 시세 기준이에요. 판단하기 전에 새 자료를 받아 주세요.")).toBeVisible();
    expect(screen.getByText("$88,420.50")).toBeVisible();
    expect(screen.queryByText("(지연)")).not.toBeInTheDocument();
  });

  it("does not treat retained quotes as normal after a failed market refresh", async () => {
    const fixture = makeSituationFixture();
    fixture.source_statuses![0].status = "refresh_failed";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, text: async () => JSON.stringify(fixture) }));

    wrap(<ExecutiveBriefPage />);
    expect(await screen.findByText("새 시세를 받지 못했어요. 이전 시세를 표시해요.")).toBeVisible();
    expect(screen.getByText("$88,420.50")).toBeVisible();
    expect(screen.getByText("확인할 수 없어요.")).toBeVisible();
  });

  it("never presents an example candle as the current market price", async () => {
    const fixture = makeSituationFixture();
    fixture.data_origin = "SEED";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, text: async () => JSON.stringify(fixture) }));

    wrap(<ExecutiveBriefPage />);
    expect(await screen.findByText("아직 실제 시세가 없어요.")).toBeVisible();
    const overview = screen.getByRole("region", { name: "지금 상황" });
    expect(overview).toHaveTextContent("판단 보류");
    expect(overview).not.toHaveTextContent(fixture.brief.vip_summary.directive);
    expect(screen.queryByText("$88,420.50")).not.toBeInTheDocument();
    expect(screen.queryByText("(지연)")).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("왜 이렇게 판단했나요?"));
    const map = await screen.findByRole("region", { name: "가격 흐름과 대응 시나리오" });
    expect(map).toHaveTextContent("실제 시세를 받으면 차트와 대응 시나리오를 보여드려요.");
    expect(screen.queryByRole("img", { name: /가격 캔들/ })).not.toBeInTheDocument();
  });

  it("shows an unknown state on load failure and retries the existing request", async () => {
    let attempts = 0;
    const fetchMock = vi.fn(async (url: string) => {
      if (url.endsWith("/themes/summary")) return responseFor(themeSummary);
      if (++attempts === 1) throw new Error("offline");
      return responseFor(makeSituationFixture());
    });
    vi.stubGlobal("fetch", fetchMock);

    wrap(<ExecutiveBriefPage />);
    expect(await screen.findByRole("heading", { name: "관제 자료를 불러오지 못했어요." })).toBeVisible();
    expect(screen.queryByText("시세 정상")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "다시 불러오기" }));
    expect(await screen.findByText("$88,420.50")).toBeVisible();
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/api/situation"))).toHaveLength(2);
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/themes/summary"))).toHaveLength(1);
  });

  it("switches again while the previous market fetch is pending and ignores its late result", async () => {
    vi.stubGlobal("WebSocket", class { close() {} });
    const initial = makeSituationFixture();
    const response = (data: unknown) => ({ ok: true, text: async () => JSON.stringify(data) });
    let finishMarket!: () => void;
    const market = new Promise<void>((resolve) => { finishMarket = resolve; });
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/settings")) return response(useWorkspaceStore.getState().settings);
      if (url.endsWith("/context/market")) {
        await market;
        return response({});
      }
      if (url.endsWith("/context")) {
        const context = JSON.parse(String(init?.body));
        return response({ ...initial, ...context, market_update_needed: context.symbol === "ETHUSDT" });
      }
      return response(initial);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { container } = wrap(<Layout />);
    const dialog = container.querySelector("dialog")!;
    dialog.showModal = () => { dialog.open = true; };
    dialog.close = () => { dialog.open = false; };
    const trigger = await screen.findByRole("button", { name: "관제 종목 비트코인" });
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("button", { name: "미국 시장" }));
    expect(screen.getByRole("region", { name: "주요 지수" })).toHaveTextContent("나스닥 100 지수");
    expect(screen.getByRole("region", { name: "ETF" })).toHaveTextContent("나스닥 100 ETF");
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/context"))).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "코인" }));
    fireEvent.click(screen.getByRole("button", { name: "이더리움 ETHUSDT" }));
    await waitFor(() => {
      expect(trigger).toHaveTextContent("이더리움");
      expect(trigger).toHaveAttribute("aria-disabled", "false");
      expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/context/market"))).toHaveLength(1);
    });
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("button", { name: "비트코인 BTCUSDT" }));
    await waitFor(() => {
      expect(trigger).toHaveTextContent("비트코인");
      expect(trigger).toHaveAttribute("aria-disabled", "false");
    });
    await act(async () => { finishMarket(); });
    expect(trigger).toHaveTextContent("비트코인");
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/context/market"))).toHaveLength(1);
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/api/situation"))).toHaveLength(1);
  });

  it("continues refreshing under the closed status panel and reopens the result without another request", async () => {
    const task: TaskRecord = {
      task_id: "refresh-1", label: "새 자료 받기", kind: "situation_refresh", status: "running",
      percent: 33, message: "", error: null, result: null, created_at: "2026-12-02T00:00:00Z",
    };
    let finished = false;
    const fetchMock = vi.fn(async (url: string) => {
      const data = url.endsWith("/settings") ? useWorkspaceStore.getState().settings
        : url.endsWith("/refresh") ? { task }
        : url.endsWith("/tasks/refresh-1") ? (finished ? { ...task, status: "succeeded", percent: 100, result: { feed_warnings: [] } } : task)
        : makeSituationFixture();
      return { ok: true, text: async () => JSON.stringify(data) };
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("WebSocket", class { close() {} });

    const { container } = wrap(<Layout />);
    fireEvent.click(screen.getByRole("button", { name: "새 자료 받기" }));
    expect(await screen.findByRole("progressbar")).toHaveAttribute("value", "33");
    expect(container.querySelector(".main-pane .status-banner")).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("region", { name: "자료 받기 상태" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "진행 상태 보기" })).toHaveFocus();

    finished = true;
    await waitFor(() => expect(useWorkspaceStore.getState().refreshTask?.status).toBe("succeeded"));
    expect(screen.queryByRole("region", { name: "자료 받기 상태" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "진행 상태 보기" }));
    expect(screen.getByText("새 자료를 반영했어요.")).toBeVisible();
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/refresh"))).toHaveLength(1);
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/cancel"))).toBe(false);
  });

  it("puts a refresh request failure in the popup rather than the workspace banner", async () => {
    vi.stubGlobal("WebSocket", class { close() {} });
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/refresh")) throw new Error("offline");
      const data = url.endsWith("/settings") ? useWorkspaceStore.getState().settings : makeSituationFixture();
      return { ok: true, text: async () => JSON.stringify(data) };
    }));

    const { container } = wrap(<Layout />);
    fireEvent.click(screen.getByRole("button", { name: "새 자료 받기" }));
    expect(await screen.findByText("자료 받기를 시작하지 못했어요.")).toBeVisible();
    expect(container.querySelector(".main-pane .status-banner")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "새 자료 받기" })).toBeEnabled();
  });

  it("lists connection targets and checks only the configured source on demand", async () => {
    const situation = makeSituationFixture();
    const common = { group: "market", role: "공개 시세", module: "adapters/exchanges/bybit.py" };
    const sources = [
      { ...common, id: "bybit", name: "Bybit", target: "https://api.bybit.com/v5/market/kline", setting: "", configured: true },
      { ...common, id: "ecos", group: "intel", name: "한국은행 ECOS", target: "https://ecos.bok.or.kr/api/StatisticSearch/{키 비공개}/…", setting: "ECOS_API_KEY", configured: false },
    ];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const data = url.endsWith("/check")
        ? { status: "denied", message: "조회 요청이 거절됐어요.", checked_at: "2026-12-02T01:00:00Z", elapsed_ms: 140 }
        : url.endsWith("/connections") ? { sources, ai: situation.ai_stats } : situation;
      if (url.endsWith("/check")) expect(JSON.parse(String(init?.body))).toEqual({ source: "bybit" });
      return { ok: true, text: async () => JSON.stringify(data) };
    });
    vi.stubGlobal("fetch", fetchMock);

    wrap(<ConnectionSettingsPage />);
    expect(await screen.findByText("https://api.bybit.com/v5/market/kline")).toBeVisible();
    const status = await screen.findByRole("region", { name: "외부 연결 상태" });
    expect(status).toHaveTextContent("Bybit 현물 시세");
    expect(status).toHaveTextContent("2/50회");
    expect(screen.getByRole("button", { name: "한국은행 ECOS 연결 확인" })).toBeDisabled();
    expect(screen.getByRole("heading", { name: "사용 중인 엔진과 모듈" })).toBeVisible();
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/check"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "설정된 연결 모두 확인" }));
    expect(await screen.findByText("접근 거절")).toBeVisible();
    expect(screen.getByText("조회 요청이 거절됐어요.")).toBeVisible();
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/check"))).toHaveLength(1);
  });

  it("renders ChartSurveillancePage calm state when no anomalies exist", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () => JSON.stringify(makeSituationFixture(true)),
      }),
    );

    wrap(<ChartSurveillancePage />);
    expect(await screen.findByTestId("anomaly-calm-state")).toHaveTextContent(
      /특이 동향 없음 · 평온/,
    );
  });

  it("preserves user remark input on recoverable AI error in IntelVerificationPage", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        text: async () => JSON.stringify(makeSituationFixture(false)),
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 502,
        text: async () =>
          JSON.stringify({
            message: "AI 요청을 완료하지 못했어요.",
            detail: "AI 요청을 완료하지 못했어요. 다시 시도해 주세요.",
            recoverable: true,
          }),
      });
    vi.stubGlobal("fetch", fetchMock);

    wrap(<IntelVerificationPage />);
    expect(await screen.findByText(/통합 발언 · 첩보 검증 기록부/)).toBeInTheDocument();

    const textarea = screen.getByLabelText(/발언 원문 또는 첩보 내용/);
    fireEvent.change(textarea, {
      target: { value: "재무장관 긴급 유동성 점검 발언 원문 테스트" },
    });
    fireEvent.click(screen.getByRole("button", { name: "상황실 접수 및 해독" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/AI 요청을 완료하지 못했어요/);
    expect((textarea as HTMLTextAreaElement).value).toBe(
      "재무장관 긴급 유동성 점검 발언 원문 테스트",
    );
  });

  it("renders ScenarioCommandPage 3 scenarios, validates 100% weight sum, and opens SettingsModal", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => ({
        ok: true,
        text: async () => JSON.stringify(url === "/api/situation/desk/exercises"
          ? { presets: [{ id: "rates_up", title: "미국 기준금리 0.5%p 인상" }], items: [] }
          : makeSituationFixture(false)),
      })),
    );

    wrap(<ScenarioCommandPage />);
    expect(await screen.findByText("강세 확장 시나리오")).toBeInTheDocument();
    expect(screen.getByText("박스권 수렴 시나리오")).toBeInTheDocument();
    expect(screen.getByText("약세 반전 시나리오")).toBeInTheDocument();

    const chartSlider = screen.getByLabelText(/제1본부 · 차트 보조지표 감시/);
    fireEvent.change(chartSlider, { target: { value: "40" } });
    fireEvent.click(screen.getByRole("button", { name: "반영 비중 적용" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/합이 정확히 100%/);

    useWorkspaceStore.setState({ settingsOpen: true });
    wrap(<SettingsModal />);
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: "화면 · 접근성 설정" })).toBeInTheDocument();
    });
    expect(screen.getByRole("link", { name: "API 연결 설정 열기" })).toHaveAttribute("href", "/settings/connections");
  });
});
