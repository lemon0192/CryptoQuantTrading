import { AlertCircle, ChevronDown, Radio, ShieldCheck } from "lucide-react";
import type { SituationLiveQuote, SituationRoomPayload } from "../api/types";
import { alertSeverityPillClass, formatMarketPrice, postureToneClass } from "../utils/situationFormat";

const kst = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  month: "long",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
const kstTimeOnly = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});
const dayLabel = new Intl.DateTimeFormat("ko-KR", { timeZone: "UTC", year: "numeric", month: "long", day: "numeric" });
const signedPercent = new Intl.NumberFormat("ko-KR", {
  style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero",
});

const POSTURE_STEPS = [
  { level: 1, label: "방어" },
  { level: 2, label: "경계" },
  { level: 3, label: "관망" },
  { level: 4, label: "우호" },
  { level: 5, label: "순항" },
] as const;

function getQuoteNotice(data: SituationRoomPayload, refreshFailed: boolean): string | null {
  const level = data.brief.freshness?.level;
  if (refreshFailed) return "새 시세를 받지 못했어요. 이전 시세를 표시해요.";
  if (level === "stale" || level === "aging") return "마지막으로 확인한 시세가 오래됐어요.";
  if (data.data_origin === "SNAPSHOT") return "저장된 시세를 표시해요.";
  return null;
}

function TradingBoundary() {
  return (
    <div className="ops-boundary">
      <ShieldCheck size={17} aria-hidden="true" />
      <span><strong>자동매매 미연결</strong><span className="ops-boundary-note">실거래 차단</span></span>
    </div>
  );
}

interface OperationsOverviewProps {
  data: SituationRoomPayload;
  liveQuote?: SituationLiveQuote;
  liveSyncEnabled?: boolean;
  liveFetching?: boolean;
  liveIntervalMs?: number | false;
}

export function OperationsOverview({
  data,
  liveQuote,
  liveSyncEnabled = true,
  liveFetching = false,
  liveIntervalMs = false,
}: OperationsOverviewProps) {
  const latestBar = data.chart_series.candles.at(-1);
  const previousBar = data.chart_series.candles.at(-2);
  const source = data.source_statuses?.find(({ kind }) => kind === "market");
  const isExample = data.data_origin === "SEED" || data.brief.freshness?.level === "seed";
  const hasLivePrice = liveSyncEnabled && liveQuote?.status === "ok" && typeof liveQuote.price === "number" &&
    Number.isFinite(liveQuote.price) && liveQuote.price > 0 && data.data_origin !== "UNAVAILABLE";
  const barDate = latestBar ? new Date(latestBar.timestamp_ms) : null;
  const hasBarPrice = latestBar !== undefined && barDate !== null && Number.isFinite(barDate.getTime()) &&
    Number.isFinite(latestBar.close) && !isExample && data.data_origin !== "UNAVAILABLE";
  const hasPrice = hasLivePrice || hasBarPrice;
  const hasAnalysisPrice = hasBarPrice;
  const displayPrice = hasLivePrice ? liveQuote!.price! : (hasBarPrice ? latestBar!.close : null);
  const displayCurrency = (hasLivePrice && liveQuote?.currency) || data.instrument?.currency;

  const receivedAtRaw = hasLivePrice && liveQuote?.received_at ? liveQuote.received_at : source?.received_at_utc;
  const receivedAt = receivedAtRaw ? new Date(receivedAtRaw) : null;
  const hasReceipt = receivedAt !== null && Number.isFinite(receivedAt.getTime());

  const isMarketDaily = data.timeframe === "1d" && data.theater !== "crypto";
  const isDelayed = data.is_delayed || data.data_origin === "DELAYED" || data.theater === "us_equity";
  const refreshFailed = source?.status === "refresh_failed";
  const marketName = data.instrument?.display_name_ko || data.symbol_label.split(" · ").at(-1) || data.symbol;
  const liveNotice = liveSyncEnabled && liveQuote?.status === "error"
    ? "실시간 시세를 잠시 받지 못했어요. 이전 시세를 유지해요."
    : liveSyncEnabled && liveQuote?.status === "unconfigured" && data.theater === "kr_equity"
      ? "장중 시세 키가 없어 기존 일간 시세를 표시해요."
      : null;
  const notice = hasAnalysisPrice ? (liveNotice ?? getQuoteNotice(data, refreshFailed)) :
    refreshFailed ? "새 시세를 받지 못했어요." : isExample ? "실시간 현재가만 표시하며, 아래 보고서 분석은 내장 예시 시세 기준이에요." : liveNotice;
  const needsCheck = !hasAnalysisPrice || notice !== null;
  const posture = hasAnalysisPrice ? data.brief.posture_label.trim() : "";
  const tone = postureToneClass(data.brief.posture_level);
  const directive = posture ? data.brief.vip_summary.directive.trim() : "";
  const isDefensive = Boolean(posture) && data.brief.posture_level <= 2;

  const liveChange = hasLivePrice && typeof liveQuote?.change_pct === "number" && Number.isFinite(liveQuote.change_pct)
    ? liveQuote.change_pct / 100
    : null;
  const barChange = hasAnalysisPrice && displayPrice !== null && previousBar && Number.isFinite(previousBar.close) && previousBar.close !== 0
    ? (displayPrice - previousBar.close) / Math.abs(previousBar.close)
    : null;
  const change = liveChange ?? barChange;

  const trendBars = hasAnalysisPrice
    ? data.chart_series.candles.filter((bar) => Number.isFinite(bar.close)).slice(-24)
    : [];
  const trendValues = trendBars.map((bar, idx) => (
    idx === trendBars.length - 1 && hasLivePrice && displayPrice !== null ? displayPrice : bar.close
  ));
  const trendMin = trendValues.length ? Math.min(...trendValues) : 0;
  const trendMax = trendValues.length ? Math.max(...trendValues) : 0;
  const trendRange = trendMax - trendMin || Math.max(Math.abs(trendMax) * 0.002, 1);
  const trendPoints = trendValues.map((value, index) => {
    const x = trendValues.length < 2 ? 50 : (index / (trendValues.length - 1)) * 100;
    const y = 27 - ((value - trendMin) / trendRange) * 22;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  const rangePositionPct = hasPrice && displayPrice !== null && trendMax > trendMin
    ? Math.max(0, Math.min(100, ((displayPrice - trendMin) / (trendMax - trendMin)) * 100))
    : null;
  const trendTone = change === null || change === 0 ? "neutral" : change > 0 ? "up" : "down";
  const comparisonLabel = hasLivePrice && liveChange !== null
    ? (data.theater === "crypto" ? "24시간 대비" : "전 거래일 대비")
    : (data.theater === "kr_equity" || data.theater === "us_equity" ? "전 거래일 대비" :
      isMarketDaily ? "직전 일간 값 대비" : "직전 봉 대비");

  const intervalSec = typeof liveIntervalMs === "number" ? Math.round(liveIntervalMs / 1000) : null;
  const liveStatusText = !liveSyncEnabled
    ? "실시간 일시정지"
    : hasLivePrice
      ? `${isDelayed ? "지연 자동 갱신" : "실시간 연결"} · ${intervalSec ? `${intervalSec}초` : "자동"}${hasReceipt ? ` (${kstTimeOnly.format(receivedAt!)})` : ""}`
      : liveFetching
        ? "현재 시세 확인 중…"
        : liveQuote?.status === "unconfigured"
          ? "일간 시세 기준 · 장중 키 미설정"
          : liveQuote?.status === "unsupported" || liveIntervalMs === false
            ? "일간·정기 갱신 기준"
            : "시세 재연결 대기";

  const consensus = data.timeframe_consensus;
  const d2 = data.brief.desk2_anomaly;

  return (
    <section className={`ops-hero ${needsCheck ? "ops-check" : ""}`} aria-labelledby="operations-title">
      <header className="ops-hero-top">
        <div className="ops-hero-title-group">
          <h1 id="operations-title">지금 상황</h1>
          <span
            className={`ops-live-pill ${hasLivePrice ? "live" : !liveSyncEnabled ? "paused" : "standby"}`}
            data-testid="ops-live-status"
          >
            <Radio size={13} aria-hidden="true" />
            <span>{liveStatusText}</span>
          </span>
        </div>
        <TradingBoundary />
      </header>
      <div className="ops-hero-body">
        <div className="ops-reading">
          <div className="ops-instrument-row">
            <h2 className="ops-instrument">{marketName}</h2>
            {data.theater_label ? <span className="ops-theater-tag">{data.theater_label}</span> : null}
          </div>
          <div className="ops-quote" role="status">
            {hasPrice && displayPrice !== null ? (
              <div className="ops-quote-line">
                <span className="ops-price" data-testid="ops-live-price">{formatMarketPrice(displayPrice, displayCurrency)}</span>
                {isDelayed ? <span className="ops-delay">(지연)</span> : null}
              </div>
            ) : <p className="ops-price-empty">아직 실제 시세가 없어요.</p>}
            {change !== null && Number.isFinite(change) ? (
              <p className={`ops-change ${trendTone}`}>
                {comparisonLabel} <strong>{signedPercent.format(change)}</strong>
              </p>
            ) : null}
            {trendValues.length > 1 ? (
              <div className="ops-trend-visuals">
                <div className={`ops-mini-trend ${trendTone}`}>
                  <svg viewBox="0 0 100 32" role="img" aria-label={`${marketName} 최근 ${trendValues.length}개 봉 가격 흐름`}>
                    <polyline points={trendPoints} />
                    <circle cx={trendPoints.split(" ").at(-1)?.split(",")[0]} cy={trendPoints.split(" ").at(-1)?.split(",")[1]} r="2.5" />
                  </svg>
                  <span>최근 {trendValues.length}개 봉</span>
                </div>
                {rangePositionPct !== null ? (
                  <div className="ops-range-gauge" data-testid="ops-range-gauge">
                    <div className="ops-range-head">
                      <span>구간 저점 <strong className="num">{formatMarketPrice(trendMin, displayCurrency)}</strong></span>
                      <span>현재 위치 <strong className="num">{Math.round(rangePositionPct)}%</strong></span>
                      <span>고점 <strong className="num">{formatMarketPrice(trendMax, displayCurrency)}</strong></span>
                    </div>
                    <div className="ops-range-track" aria-hidden="true">
                      <div className={`ops-range-fill ${trendTone}`} style={{ width: `${rangePositionPct}%` }} />
                      <span className="ops-range-thumb" style={{ left: `${rangePositionPct}%` }} />
                    </div>
                  </div>
                ) : null}
              </div>
            ) : null}
            {notice ? <p className="ops-signal"><AlertCircle size={16} aria-hidden="true" />{notice}</p> : null}
          </div>
        </div>
        <dl className="ops-facts">
          <div><dt>시간 단위</dt><dd>{data.timeframe_label}</dd></div>
          {hasPrice && barDate && (
            <>
              <div>
                <dt>{isMarketDaily ? "마지막 일간 시세" : "마지막 봉 시작"}</dt>
                <dd><time dateTime={barDate.toISOString()}>{isMarketDaily ? dayLabel.format(barDate) : `${kst.format(barDate)} 한국 시간`}</time></dd>
              </div>
              <div>
                <dt>마지막 시세 수신</dt>
                <dd>{hasReceipt ? <time dateTime={receivedAt!.toISOString()}>{kst.format(receivedAt!)} 한국 시간</time> : "확인할 수 없어요."}</dd>
              </div>
            </>
          )}
          {data.session_status ? (
            <div>
              <dt>장 상태</dt>
              <dd className="ops-session-val">
                <span className={`ops-session-dot ${data.session_status.is_trading_active ? "open" : "closed"}`} aria-hidden="true" />
                {data.session_status.state_label}
              </dd>
            </div>
          ) : null}
        </dl>
      </div>

      {/* One-line Visual Summary Strip */}
      {hasAnalysisPrice ? (
        <div className="ops-pulse-strip" data-testid="ops-pulse-strip" aria-label="한눈에 보는 핵심 지표">
          <div className="ops-pulse-prob">
            <span className="ops-pulse-label">시나리오 확률</span>
            <div className="ops-prob-bar" role="img" aria-label={`상승 ${data.brief.up_prob_pct}%, 횡보 ${data.brief.flat_prob_pct}%, 하락 ${data.brief.down_prob_pct}%`}>
              <span className="seg-bull" style={{ width: `${Math.max(0, data.brief.up_prob_pct)}%` }} />
              <span className="seg-warn" style={{ width: `${Math.max(0, data.brief.flat_prob_pct)}%` }} />
              <span className="seg-bear" style={{ width: `${Math.max(0, data.brief.down_prob_pct)}%` }} />
            </div>
            <div className="ops-prob-legend num">
              <span className="bull">상승 {data.brief.up_prob_pct}%</span>
              <span className="warn">횡보 {data.brief.flat_prob_pct}%</span>
              <span className="bear">하락 {data.brief.down_prob_pct}%</span>
            </div>
          </div>
          <div className="ops-pulse-badges">
            {consensus && consensus.votes.length > 0 ? (
              <div className="ops-pulse-item">
                <span className="ops-pulse-label">시간대 합의</span>
                <strong>{consensus.summary_line}</strong>
              </div>
            ) : null}
            <div className="ops-pulse-item">
              <span className="ops-pulse-label">이상 매매</span>
              <span className={alertSeverityPillClass(d2.alert_level)}>{d2.alert_level} · {d2.recent_anomaly_count}건</span>
            </div>
          </div>
        </div>
      ) : null}

      <div className="ops-next">
        <div className="ops-briefing" role="status">
          <div className="ops-posture-head">
            <div>
              <h2 className="ops-brief-label">시장 경계 태세</h2>
              <p className={`ops-posture${isDefensive ? " ops-posture-defensive" : ""}`}>{posture || "판단 보류"}</p>
            </div>
            {hasAnalysisPrice ? (
              <span className={`pill ${tone === "bull" ? "pill-bull" : tone === "warn" ? "pill-warn" : "pill-bear"} num`}>
                {data.brief.posture_level} / 5단계
              </span>
            ) : null}
          </div>
          {hasAnalysisPrice ? (
            <div
              className={`ops-posture-gauge ${tone}`}
              role="img"
              aria-label={`시장 경계 태세 ${data.brief.posture_level}단계, 5단계 중`}
              data-testid="ops-posture-gauge"
            >
              {POSTURE_STEPS.map(({ level, label }) => {
                const active = level <= data.brief.posture_level;
                const current = level === data.brief.posture_level;
                return (
                  <div key={level} className={`ops-gauge-step ${active ? "active" : ""} ${current ? "current" : ""}`}>
                    <span className="ops-gauge-bar" />
                    <span className="ops-gauge-label">{level} {label}</span>
                  </div>
                );
              })}
            </div>
          ) : null}
          {hasAnalysisPrice ? (
            <div className="ops-reasons" aria-label="핵심 판단 이유">
              <div><span>차트</span><strong>{data.brief.desk1_technical.trend_label}</strong></div>
              <div><span>수급</span><strong>{data.brief.desk2_anomaly.flow_bias_label}</strong></div>
              <div><span>교차검증</span><strong>{data.brief.desk5_verification.alignment_status}</strong></div>
            </div>
          ) : null}
          <h3 className="ops-brief-label ops-response-label">내가 할 일</h3>
          {posture && needsCheck && <p>이전 시세 기준이에요. 판단하기 전에 새 자료를 받아 주세요.</p>}
          <p>{directive || (hasAnalysisPrice ? "판단 근거를 확인해 주세요." : "실제 시세를 받은 뒤 경계 태세와 대응 지침을 확인해 주세요.")}</p>
        </div>
        <details className="ops-source">
          <summary>시세 상태 보기 <ChevronDown size={16} aria-hidden="true" /></summary>
          <div className="ops-source-content">
            <p><strong>출처</strong> {hasLivePrice && liveQuote?.source ? liveQuote.source : (source?.name || data.data_origin_label || "확인하지 못했어요.")}</p>
            {source?.message ? <p>{source.message}</p> : null}
            {isDelayed && <p>{isMarketDaily ? "장중 움직임은 지연 시세로 반영되며 공식 판단은 확정 일간 봉을 기준으로 유지돼요." : "가격이 거래 시각보다 늦게 반영될 수 있어요."}</p>}
          </div>
        </details>
      </div>
    </section>
  );
}

export function OperationsUnavailable({ loading, retry }: { loading: boolean; retry: () => void }) {
  return (
    <section className={`ops-hero ${loading ? "" : "ops-check"}`} aria-labelledby="operations-title">
      <header className="ops-hero-top">
        <h1 id="operations-title">지금 상황</h1>
        <TradingBoundary />
      </header>
      <div className="ops-hero-body">
        <div className="ops-reading" role="status">
          <h2>{loading ? "관제 자료를 불러오고 있어요." : "관제 자료를 불러오지 못했어요."}</h2>
          <p>{loading ? "시세 상태를 확인하는 중이에요…" : "지금은 시세와 분석 상태를 확인할 수 없어요."}</p>
        </div>
      </div>
      {!loading && (
        <div className="ops-next">
          <div className="ops-next-label">내가 할 일</div>
          <p>자료를 다시 불러와 주세요.</p>
          <button className="ops-retry" type="button" onClick={retry}>다시 불러오기</button>
        </div>
      )}
    </section>
  );
}
