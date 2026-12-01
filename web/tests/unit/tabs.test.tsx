import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { SituationRoomPayload } from "../../src/api/types";
import { SettingsModal } from "../../src/components/SettingsModal";
import { ChartSurveillancePage } from "../../src/pages/situation/ChartSurveillancePage";
import { ExecutiveBriefPage } from "../../src/pages/situation/ExecutiveBriefPage";
import { InspectoratePage } from "../../src/pages/situation/InspectoratePage";
import { IntelVerificationPage } from "../../src/pages/situation/IntelVerificationPage";
import { ScenarioCommandPage } from "../../src/pages/situation/ScenarioCommandPage";
import { useWorkspaceStore } from "../../src/store/useWorkspaceStore";

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

function makeSituationFixture(calm = false): SituationRoomPayload {
  return {
    live_trading_enabled: false,
    simulation_only: true,
    symbol: "BTCUSDT",
    symbol_label: "BTCUSDT · 비트코인",
    supported_symbols: [
      { value: "BTCUSDT", label: "BTCUSDT · 비트코인" },
      { value: "ETHUSDT", label: "ETHUSDT · 이더리움" },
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
    useWorkspaceStore.setState({ settingsOpen: false });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders ExecutiveBriefPage with VIP 3-line summary, Desk 5/6, and zero live order buttons", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () => JSON.stringify(makeSituationFixture(false)),
      }),
    );

    wrap(<ExecutiveBriefPage />);
    expect(await screen.findByText(/4단계 · 우호적 흐름/)).toBeInTheDocument();
    expect(screen.getByTestId("vip-three-lines")).toHaveTextContent("핵심 본질");
    expect(screen.getByTestId("redteam-invalidation")).toHaveTextContent("$86,500.00");
    expect(screen.getByTestId("brief-delta-line")).toHaveTextContent("상승 확률 +6%p");
    expect(screen.getByTestId("data-freshness-badge")).toHaveTextContent("실시간 양호");
    expect(screen.getByTestId("theater-session-badge")).toHaveTextContent("코인 전구 · 24시간 가동");
    expect(screen.getByTestId("theater-status-strip")).toHaveTextContent("코인 전구");
    expect(screen.getByTestId("event-standby-strip")).toHaveTextContent("이벤트 대기");
    expect(screen.getByTestId("vip-agenda-cards")).toHaveTextContent("크로스마켓 · ⑬");
    expect(screen.getByTestId("invalidation-watch-badge")).toHaveTextContent("폐기선 접근 주의");
    expect(screen.getByTestId("timeframe-consensus")).toHaveTextContent("3개 상승 합의");
    expect(screen.getByTestId("source-status-strip")).toHaveTextContent("Bybit 현물 시세");

    fireEvent.click(screen.getByTestId("toggle-evidence-btn"));
    expect(screen.getByTestId("evidence-trace-list")).toHaveTextContent("상승 정배열 순항");

    expect(screen.queryByRole("button", { name: /실거래|실주문|매수 주문|매도 주문/ })).toBeNull();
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
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () => JSON.stringify(makeSituationFixture(false)),
      }),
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
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <SettingsModal />
      </QueryClientProvider>,
    );
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: "화면 · 접근성 설정" })).toBeInTheDocument();
    });
  });

  it("renders InspectoratePage summary and triggers forecast lock mutation", async () => {
    const fixture = makeSituationFixture(false);
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        text: async () => JSON.stringify(fixture),
      })
      .mockResolvedValueOnce({
        ok: true,
        text: async () => JSON.stringify(fixture),
      });
    vi.stubGlobal("fetch", fetchMock);

    wrap(<InspectoratePage />);
    expect(await screen.findByTestId("inspectorate-summary-grid")).toBeInTheDocument();
    const lockBtn = screen.getByTestId("lock-forecast-btn");
    expect(lockBtn).toHaveTextContent(/현재 3대 시나리오 원장 기록/);

    fireEvent.click(lockBtn);
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2);
    });
  });

  it("renders Phase 15 KR pre-open brief, cross-checks 7-12, and disclosures on ExecutiveBriefPage", async () => {
    const fixture = makeSituationFixture(false);
    fixture.kr_preopen_brief = {
      headline: "미국 밤장 강세(+1.10%) · 한국 반도체·대형주 우호적 개장 기대",
      us_session_summary: "미 기술주(QQQ) +1.10% 마감 · 원/달러 1,398.0원(-0.10%) · 금리/달러 중립",
      kr_outlook_tone: "bull",
      key_watchpoints: ["장 시작 30분 외국인 순매수 방향 확인"],
      generated_at_utc: "2026-12-01T00:00:00+00:00",
    };
    fixture.kr_supply = {
      symbol: "005930",
      regime: "twin_buy",
      regime_label: "외국인 · 기관 쌍끌이 매수",
      severity: "주의",
      score: 32,
      fx_foreign_outflow_alert: false,
      summary_line: "동반 순매수",
      foreign_net_krw_100m: 420,
      institution_net_krw_100m: 260,
      retail_net_krw_100m: -610,
      short_ratio_pct: 3.1,
      credit_balance_change_pct: 0.2,
      usdkrw_change_pct: -0.1,
      is_example: true,
    };
    fixture.cross_checks_7_12 = [
      {
        code: "⑫",
        key: "dilution_shock",
        title: "희석 공시 충격",
        triggered: true,
        tone: "bear",
        detail: "전환사채 발행 확인",
      },
    ];
    fixture.disclosures = [
      {
        disclosure_id: "d1",
        symbol: "005930",
        company_name: "삼성전자",
        source: "dart",
        source_label: "금융감독원 DART",
        form_type: "주요사항",
        title: "전환사채 발행 결정",
        summary: "희석",
        published_at_utc: "2026-12-01T00:00:00+00:00",
        available_at_utc: "2026-12-01T00:00:00+00:00",
        trust_tier: "tier1_official",
        trust_tier_label: "1급 공식 확인",
        category: "dilution",
        category_label: "희석 공시 (유상증자·CB/BW)",
        direction: "bearish",
        impact_score: 84,
        is_dilution: true,
        is_insider_sell: false,
        url: "",
        is_example: true,
      },
    ];
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () => JSON.stringify(fixture),
      }),
    );

    wrap(<ExecutiveBriefPage />);
    const panel = await screen.findByTestId("phase15-kr-disclosure-panel");
    expect(panel).toHaveTextContent(/미국 밤장 → 한국 개장 전 브리핑/);
    expect(panel).toHaveTextContent(/⑫ 희석 공시 충격 · 경보/);
    expect(panel).toHaveTextContent(/금융감독원 DART/);
  });

  it("renders Phase 16 War Game & Staff Debate on ScenarioCommandPage", async () => {
    const fixture = makeSituationFixture(false);
    fixture.last_war_game = {
      scenario_prompt: "FOMC가 기준금리를 0.5%p 올리면?",
      is_simulation: true,
      isolation_notice: "가정 시뮬레이션 결과 — 실제 일일 브리핑 및 감찰관실 원장과 완전히 분리되어 있습니다.",
      baseline_posture_level: 3,
      simulated_posture_level: 2,
      simulated_posture_label: "2단계 · 경계 강화 (가정 스트레스)",
      simulated_up_pct: 22,
      simulated_flat_pct: 28,
      simulated_down_pct: 50,
      desk_impacts: ["제3본부(정책): 매파적 긴축 충격"],
      recommended_contingency: "경계 강화",
    };
    fixture.last_debate = {
      symbol: "BTCUSDT",
      generated_at_utc: "2026-12-01T00:00:00+00:00",
      mode: "rule",
      turns: [
        { round_no: 1, speaker: "강세 참모", stance: "bull", argument: "추세 지지" },
        { round_no: 1, speaker: "레드팀", stance: "redteam", argument: "선반영 경계" },
      ],
      winner_stance: "balanced",
      verdict_headline: "비서실장 판결: 조건부 관망",
      action_guideline: "지지선 확인",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () => JSON.stringify(fixture),
      }),
    );

    wrap(<ScenarioCommandPage />);
    expect(await screen.findByTestId("wargame-result")).toHaveTextContent(/가정 시뮬레이션 결과/);
    expect(screen.getByTestId("debate-transcript")).toHaveTextContent(/비서실장 판결: 조건부 관망/);
  });

  it("renders Top-Down 4-market overview cards and drills down into child KR stocks", async () => {
    const fixture = makeSituationFixture(false);
    fixture.market_overviews = [
      {
        theater: "kr_equity",
        title: "한국 증시 (코스피)",
        benchmark_symbol: "069500",
        benchmark_label: "KODEX 200",
        benchmark_price: 34200,
        benchmark_currency: "KRW",
        benchmark_change_pct: 1.2,
        tone: "bull",
        session_label: "정규장 개장",
        is_trading_active: true,
        active: true,
        summary_line: "외국인 · 기관 쌍끌이 매수",
        symbols: [
          { symbol: "069500", label: "KODEX 200", price: 34200, currency: "KRW", change_pct: 1.2, active: true },
          { symbol: "005930", label: "삼성전자", price: 58400, currency: "KRW", change_pct: 1.8, active: false },
          { symbol: "000660", label: "SK하이닉스", price: 189500, currency: "KRW", change_pct: 2.5, active: false },
        ],
      },
    ];
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, text: async () => JSON.stringify(fixture) })
      .mockResolvedValueOnce({ ok: true, text: async () => JSON.stringify(fixture) });
    vi.stubGlobal("fetch", fetchMock);

    wrap(<ExecutiveBriefPage />);
    expect(await screen.findByTestId("market-overview-grid")).toHaveTextContent(/한국 증시 \(코스피\)/);
    const drill = screen.getByTestId("market-drilldown-bar");
    expect(drill).toHaveTextContent(/삼성전자/);
    expect(drill).toHaveTextContent(/SK하이닉스/);

    fireEvent.click(screen.getByRole("button", { name: /삼성전자/ }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2);
    });
  });
});
