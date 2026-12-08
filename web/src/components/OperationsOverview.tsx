import { Activity, AlertCircle, ArrowLeftRight, ChevronDown, ShieldCheck } from "lucide-react";
import type { SituationLiveQuote, SituationRoomPayload } from "../api/types";
import { formatMarketPrice, postureToneClass } from "../utils/situationFormat";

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
      <ShieldCheck size={15} aria-hidden="true" />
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
  const barDate = latestBar ? new Date(latestBar.timestamp_ms) : null;
  const hasBarPrice = latestBar !== undefined && barDate !== null && Number.isFinite(barDate.getTime()) &&
    Number.isFinite(latestBar.close) && !isExample && data.data_origin !== "UNAVAILABLE";
  const hasLiveQuote = liveSyncEnabled && liveQuote?.status === "ok" && typeof liveQuote.price === "number" &&
    Number.isFinite(liveQuote.price) && liveQuote.price > 0 && data.data_origin !== "UNAVAILABLE";

  // Never present an example candle (or unrefreshed seed brief) as the analyzed market price.
  const hasPrice = hasBarPrice;
  const hasLivePrice = hasBarPrice && hasLiveQuote;
  const displayPrice = hasLivePrice ? liveQuote!.price! : (hasBarPrice ? latestBar!.close : null);
  const displayCurrency = (hasLivePrice && liveQuote?.currency) || data.instrument?.currency;

  const receivedAtRaw = hasLivePrice && liveQuote?.received_at ? liveQuote.received_at : source?.received_at_utc;
  const receivedAt = receivedAtRaw ? new Date(receivedAtRaw) : null;
  const hasReceipt = receivedAt !== null && Number.isFinite(receivedAt.getTime());

  const isMarketDaily = data.timeframe === "1d" && data.theater !== "crypto";
  const isDelayed = data.is_delayed || data.data_origin === "DELAYED" || (hasLivePrice && data.theater === "us_equity");
  const refreshFailed = source?.status === "refresh_failed";
  const marketName = data.instrument?.display_name_ko || data.symbol_label.split(" · ").at(-1) || data.symbol;
  const liveNotice = hasBarPrice && liveSyncEnabled && liveQuote?.status === "error"
    ? "실시간 시세를 잠시 받지 못했어요. 직전 시세를 유지해요."
    : hasBarPrice && liveSyncEnabled && liveQuote?.status === "unconfigured" && data.theater === "kr_equity"
      ? "장중 시세 키가 없어 기존 일간 시세를 표시해요."
      : null;
  const notice = hasPrice ? (liveNotice ?? getQuoteNotice(data, refreshFailed)) :
    refreshFailed ? "새 시세를 받지 못했어요." : isExample ? "아래 분석은 내장 예시 시세를 사용해요." : null;
  const needsCheck = !hasPrice || notice !== null;
  const posture = hasPrice ? data.brief.posture_label.trim() : "";
  const tone = postureToneClass(data.brief.posture_level);
  const directive = posture ? data.brief.vip_summary.directive.trim() : "";
  const isDefensive = Boolean(posture) && data.brief.posture_level <= 2;
  const actionInstruction = !hasPrice
    ? "실제 시세를 받은 뒤 경계 태세와 대응 지침을 확인해 주세요."
    : needsCheck
      ? "새 자료를 받은 뒤 대응을 결정해 주세요."
      : directive || "판단 근거를 확인해 주세요.";

  const liveChange = hasLivePrice && typeof liveQuote?.change_pct === "number" && Number.isFinite(liveQuote.change_pct)
    ? liveQuote.change_pct / 100
    : null;
  const barChange = hasPrice && displayPrice !== null && previousBar && Number.isFinite(previousBar.close) && previousBar.close !== 0
    ? (displayPrice - previousBar.close) / Math.abs(previousBar.close)
    : null;
  const change = liveChange ?? barChange;
  const trendTone = change === null || change === 0 ? "neutral" : change > 0 ? "up" : "down";
  const comparisonLabel = hasLivePrice && liveChange !== null
    ? (data.theater === "crypto" ? "24시간 대비" : "전 거래일 대비")
    : (data.theater === "kr_equity" || data.theater === "us_equity" ? "전 거래일 대비" :
      isMarketDaily ? "직전 일간 값 대비" : "직전 봉 대비");

  const intervalSec = typeof liveIntervalMs === "number" ? Math.round(liveIntervalMs / 1000) : null;
  const liveStatusText = !liveSyncEnabled
    ? "자동 갱신 일시정지"
    : hasLiveQuote
      ? `${data.theater === "us_equity" ? "지연 자동 갱신" : "실시간 연결"} · ${intervalSec ? `${intervalSec}초` : "자동"}${liveQuote?.received_at ? ` (${kstTimeOnly.format(new Date(liveQuote.received_at))})` : ""}`
      : liveFetching
        ? "시세 확인 중"
        : liveQuote?.status === "unconfigured"
          ? "일간 시세 · 장중 키 미설정"
          : liveQuote?.status === "unsupported" || liveIntervalMs === false
            ? "일간·정기 기준"
            : "시세 대기";

  return (
    <section className={`ops-hero ${needsCheck ? "ops-check" : ""}`} aria-labelledby="operations-title">
      <header className="ops-hero-top">
        <div className="ops-hero-title-group">
          <h1 id="operations-title">지금 상황</h1>
          <span
            className={`ops-live-status ${hasLiveQuote ? "live" : !liveSyncEnabled ? "paused" : "standby"}`}
            data-testid="ops-live-status"
          >
            <i aria-hidden="true" />
            <span className="num">{liveStatusText}</span>
          </span>
        </div>
        <TradingBoundary />
      </header>

      <div className="ops-hero-body">
        <div className="ops-reading">
          <div className="ops-instrument-row">
            <h2 className="ops-instrument">{marketName}</h2>
            {data.theater_label ? <span className="ops-theater-label">{data.theater_label}</span> : null}
          </div>
          <div className="ops-quote" role="status">
            {hasPrice && displayPrice !== null ? (
              <div className="ops-quote-line">
                <span className="ops-price num" data-testid="ops-live-price">{formatMarketPrice(displayPrice, displayCurrency)}</span>
                {isDelayed ? <span className="ops-delay">(지연)</span> : null}
                {change !== null && Number.isFinite(change) ? (
                  <span className={`ops-change num ${trendTone}`}>
                    {comparisonLabel} <strong>{signedPercent.format(change)}</strong>
                  </span>
                ) : null}
              </div>
            ) : (
              <>
                <p className="ops-price-empty">아직 실제 시세가 없어요.</p>
                {hasLiveQuote && liveQuote?.price ? (
                  <p className="ops-seed-live num">
                    참고 실시간 호가 {formatMarketPrice(liveQuote.price, liveQuote.currency || data.instrument?.currency)} · 새 자료 받기로 차트와 분석을 채우세요.
                  </p>
                ) : null}
              </>
            )}
            {notice ? <p className="ops-signal"><AlertCircle size={15} aria-hidden="true" />{notice}</p> : null}
          </div>
        </div>

        <dl className="ops-facts">
          <div><dt>주기</dt><dd>{data.timeframe_label}</dd></div>
          {data.session_status ? (
            <div>
              <dt>장</dt>
              <dd className="ops-session-val">
                <span className={`ops-session-dot ${data.session_status.is_trading_active ? "open" : "closed"}`} aria-hidden="true" />
                {data.session_status.state_label}
              </dd>
            </div>
          ) : null}
        </dl>
      </div>

      <div className="ops-next">
        <div className="ops-briefing" role="status">
          <div className="ops-posture-row">
            <div>
              <h2 className="ops-brief-label">시장 경계 태세</h2>
              <p className={`ops-posture${isDefensive ? " ops-posture-defensive" : ""}`}>{posture || "판단 보류"}</p>
            </div>
            {hasPrice ? (
              <div className="ops-posture-meter-wrap" aria-label={`시장 경계 태세 ${data.brief.posture_level}단계, 5단계 중`}>
                <div className={`ops-posture-meter ${tone}`} role="img" aria-label={`경계 태세 ${data.brief.posture_level}단계`}>
                  {[1, 2, 3, 4, 5].map((level) => (
                    <i key={level} className={level <= data.brief.posture_level ? "active" : ""} />
                  ))}
                </div>
                <span className="ops-posture-count num">{data.brief.posture_level} / 5</span>
              </div>
            ) : null}
          </div>

          {hasPrice ? (
            <ul className="ops-reason-line" aria-label="판단 근거">
              <li className="ops-reason-chip"><Activity size={14} aria-hidden="true" /><span>차트</span><strong>{data.brief.desk1_technical.trend_label}</strong></li>
              <li className="ops-reason-chip"><ArrowLeftRight size={14} aria-hidden="true" /><span>수급</span><strong>{data.brief.desk2_anomaly.flow_bias_label}</strong></li>
              <li className="ops-reason-chip"><ShieldCheck size={14} aria-hidden="true" /><span>검증</span><strong>{data.brief.desk5_verification.alignment_status}</strong></li>
            </ul>
          ) : null}

          <h3 className="ops-brief-label ops-response-label">내가 할 일</h3>
          <p>{actionInstruction}</p>
        </div>

        <details className="ops-source">
          <summary>기준 시각 · 출처 보기 <ChevronDown size={15} aria-hidden="true" /></summary>
          <div className="ops-source-content">
            <dl className="ops-source-facts">
              <div><dt>분석 단위</dt><dd>{data.timeframe_label}</dd></div>
              {hasPrice && barDate ? (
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
              ) : null}
            </dl>
            <p><strong>출처</strong> {hasLivePrice && liveQuote?.source ? liveQuote.source : (source?.name || data.data_origin_label || "확인하지 못했어요.")}</p>
            {source?.message ? <p>{source.message}</p> : null}
            {isDelayed && <p>{isMarketDaily ? "장중 움직임은 일간 시세에 바로 반영되지 않아요." : "가격이 거래 시각보다 늦게 반영될 수 있어요."}</p>}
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
