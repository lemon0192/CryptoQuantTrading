import { AlertCircle, ChevronDown, ShieldCheck } from "lucide-react";
import type { SituationRoomPayload } from "../api/types";
import { formatMarketPrice, postureToneClass } from "../utils/situationFormat";

const kst = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  month: "long",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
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
      <ShieldCheck size={17} aria-hidden="true" />
      <span><strong>자동매매 미연결</strong><span className="ops-boundary-note">실거래 차단</span></span>
    </div>
  );
}

export function OperationsOverview({ data }: { data: SituationRoomPayload }) {
  const latestBar = data.chart_series.candles.at(-1);
  const previousBar = data.chart_series.candles.at(-2);
  const source = data.source_statuses?.find(({ kind }) => kind === "market");
  const receivedAt = source?.received_at_utc ? new Date(source.received_at_utc) : null;
  const hasReceipt = receivedAt !== null && Number.isFinite(receivedAt.getTime());
  const barDate = latestBar ? new Date(latestBar.timestamp_ms) : null;
  const isExample = data.data_origin === "SEED" || data.brief.freshness?.level === "seed";
  const hasPrice = latestBar !== undefined && barDate !== null && Number.isFinite(barDate.getTime()) &&
    Number.isFinite(latestBar.close) && !isExample && data.data_origin !== "UNAVAILABLE";
  const isMarketDaily = data.timeframe === "1d" && data.theater !== "crypto";
  const isDelayed = data.is_delayed || data.data_origin === "DELAYED";
  const refreshFailed = source?.status === "refresh_failed";
  const marketName = data.instrument?.display_name_ko || data.symbol_label.split(" · ").at(-1) || data.symbol;
  const notice = hasPrice ? getQuoteNotice(data, refreshFailed) :
    refreshFailed ? "새 시세를 받지 못했어요." : isExample ? "아래 분석은 내장 예시 시세를 사용해요." : null;
  const needsCheck = !hasPrice || notice !== null;
  const posture = hasPrice ? data.brief.posture_label.trim() : "";
  const tone = postureToneClass(data.brief.posture_level);
  const directive = posture ? data.brief.vip_summary.directive.trim() : "";
  const isDefensive = Boolean(posture) && data.brief.posture_level <= 2;
  const change = hasPrice && previousBar && Number.isFinite(previousBar.close) && previousBar.close !== 0
    ? (latestBar.close - previousBar.close) / Math.abs(previousBar.close) : null;
  const trendBars = hasPrice
    ? data.chart_series.candles.filter((bar) => Number.isFinite(bar.close)).slice(-24)
    : [];
  const trendValues = trendBars.map((bar) => bar.close);
  const trendMin = trendValues.length ? Math.min(...trendValues) : 0;
  const trendMax = trendValues.length ? Math.max(...trendValues) : 0;
  const trendRange = trendMax - trendMin || Math.max(Math.abs(trendMax) * 0.002, 1);
  const trendPoints = trendValues.map((value, index) => {
    const x = trendValues.length < 2 ? 50 : (index / (trendValues.length - 1)) * 100;
    const y = 27 - ((value - trendMin) / trendRange) * 22;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  const trendTone = change === null || change === 0 ? "neutral" : change > 0 ? "up" : "down";
  const comparisonLabel = data.theater === "kr_equity" || data.theater === "us_equity" ? "전 거래일 대비" :
    isMarketDaily ? "직전 일간 값 대비" : "직전 봉 대비";

  return (
    <section className={`ops-hero ${needsCheck ? "ops-check" : ""}`} aria-labelledby="operations-title">
      <header className="ops-hero-top">
        <h1 id="operations-title">지금 상황</h1>
        <TradingBoundary />
      </header>
      <div className="ops-hero-body">
        <div className="ops-reading">
          <h2 className="ops-instrument">{marketName}</h2>
          <div className="ops-quote" role="status">
            {hasPrice ? (
              <div className="ops-quote-line">
                <span className="ops-price">{formatMarketPrice(latestBar.close, data.instrument?.currency)}</span>
                {isDelayed ? <span className="ops-delay">(지연)</span> : null}
              </div>
            ) : <p className="ops-price-empty">아직 실제 시세가 없어요.</p>}
            {change !== null && Number.isFinite(change) ? (
              <p className="ops-change">{comparisonLabel} <strong>{signedPercent.format(change)}</strong></p>
            ) : null}
            {trendValues.length > 1 ? (
              <div className={`ops-mini-trend ${trendTone}`}>
                <svg viewBox="0 0 100 32" role="img" aria-label={`${marketName} 최근 ${trendValues.length}개 봉 가격 흐름`}>
                  <polyline points={trendPoints} />
                  <circle cx={trendPoints.split(" ").at(-1)?.split(",")[0]} cy={trendPoints.split(" ").at(-1)?.split(",")[1]} r="2.3" />
                </svg>
                <span>최근 {trendValues.length}개 봉</span>
              </div>
            ) : null}
            {notice ? <p className="ops-signal"><AlertCircle size={16} aria-hidden="true" />{notice}</p> : null}
          </div>
        </div>
        <dl className="ops-facts">
          <div><dt>시간 단위</dt><dd>{data.timeframe_label}</dd></div>
          {hasPrice && (
            <>
              <div>
                <dt>{isMarketDaily ? "마지막 일간 시세" : "마지막 봉 시작"}</dt>
                <dd><time dateTime={barDate.toISOString()}>{isMarketDaily ? dayLabel.format(barDate) : `${kst.format(barDate)} 한국 시간`}</time></dd>
              </div>
              <div>
                <dt>마지막 시세 수신</dt>
                <dd>{hasReceipt ? <time dateTime={receivedAt.toISOString()}>{kst.format(receivedAt)} 한국 시간</time> : "확인할 수 없어요."}</dd>
              </div>
            </>
          )}
          {isMarketDaily && data.session_status ? <div><dt>장 상태</dt><dd>{data.session_status.state_label}</dd></div> : null}
        </dl>
      </div>
      <div className="ops-next">
        <div className="ops-briefing" role="status">
          <h2 className="ops-brief-label">시장 경계 태세</h2>
          <p className={`ops-posture${isDefensive ? " ops-posture-defensive" : ""}`}>{posture || "판단 보류"}</p>
          {hasPrice ? (
            <>
              <div className={`ops-posture-meter ${tone}`} role="img" aria-label={`시장 경계 태세 ${data.brief.posture_level}단계, 5단계 중`}>
                {[1, 2, 3, 4, 5].map((level) => (
                  <i key={level} className={level <= data.brief.posture_level ? "active" : ""} />
                ))}
              </div>
              <div className="ops-posture-scale-labels" aria-hidden="true"><span>방어</span><span>{data.brief.posture_level} / 5</span><span>순항</span></div>
            </>
          ) : null}
          {hasPrice ? (
            <div className="ops-reasons" aria-label="핵심 판단 이유">
              <div><span>차트</span><strong>{data.brief.desk1_technical.trend_label}</strong></div>
              <div><span>수급</span><strong>{data.brief.desk2_anomaly.flow_bias_label}</strong></div>
            </div>
          ) : null}
          <h3 className="ops-brief-label ops-response-label">내가 할 일</h3>
          {posture && needsCheck && <p>이전 시세 기준이에요. 판단하기 전에 새 자료를 받아 주세요.</p>}
          <p>{directive || (hasPrice ? "판단 근거를 확인해 주세요." : "실제 시세를 받은 뒤 경계 태세와 대응 지침을 확인해 주세요.")}</p>
        </div>
        <details className="ops-source">
          <summary>시세 상태 보기 <ChevronDown size={16} aria-hidden="true" /></summary>
          <div className="ops-source-content">
            <p><strong>출처</strong> {source?.name || data.data_origin_label || "확인하지 못했어요."}</p>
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
