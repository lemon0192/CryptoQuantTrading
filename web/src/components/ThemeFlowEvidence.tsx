import type { FundWindow, ThemeFund, ThemePeriod, ThemeRow } from "../api/themeTypes";
import { flowWindow, marketMoney, monthName, quantity, signedValue, timestamp, tone, usd } from "../utils/themeFormat";
import { SourceLink } from "./ThemeOwnerTools";

function FlowMonths({ window }: { window: FundWindow }) {
  const max = Math.max(1, ...window.months.map((month) => Math.abs(month.net)));
  return <details className="theme-flow-months"><summary>월별 설정·환매와 공시 원문</summary>
    {window.base && <p className="theme-muted">시작 순자산 {usd(window.base.assets).replace(/^\+/, "")} · <SourceLink href={window.base.url}>{window.base.month} 기준 원문</SourceLink></p>}
    <ul className="theme-list">{[...window.months].reverse().map((month) => <li key={month.month}>
      <time dateTime={month.month}>{monthName(month.month)}</time>
      <div className="theme-meter" aria-hidden="true"><i className={tone(month.net)} style={{ inlineSize: `${Math.abs(month.net) / max * 47}%` }} /></div>
      <strong className={tone(month.net)}>{usd(month.net)}</strong>
      <small>설정 {usd(month.sales).replace(/^\+/, "")} · 환매 {usd(month.redemptions).replace(/^\+/, "")} · <SourceLink href={month.url}>{month.published} 공개</SourceLink></small>
    </li>)}</ul>
  </details>;
}

export function FundCards({ entries, period, scope }: { entries: { fund: ThemeFund; theme: string }[]; period: ThemePeriod; scope: string }) {
  const funds = [...new Map(entries.map((entry) => [entry.fund.series, entry])).values()];
  if (!funds.length) return <p className="theme-empty">{scope === "kr" ? "국내 ETF 설정·환매 자료는 연결되지 않았어요. 가격과 거래 자료는 순유입이 아니에요." : "이 테마에 연결된 ETF 설정·환매 자료가 없어요."}</p>;
  const comparisonEnd = funds.find((entry) => entry.fund.comparison?.net != null)?.fund.comparison?.end;
  const pairs = funds.map(({ fund, theme }) => ({ fund, theme, window: fund.comparison?.net != null ? fund.comparison : flowWindow(fund, period) }));
  const latestEnd = comparisonEnd ?? pairs.reduce((last, entry) => entry.window?.net != null && entry.window.end > last ? entry.window.end : last, "");
  const comparable = pairs.filter((entry) => entry.window?.end === latestEnd && entry.window.net != null)
    .sort((a, b) => (b.window?.net ?? 0) - (a.window?.net ?? 0));
  const other = pairs.filter((entry) => !comparable.includes(entry));
  return <div className="theme-fund-grid">
    {latestEnd && <p className="theme-muted">{monthName(latestEnd)} 기준, {comparable.length}개 펀드의 같은 기간 자료예요. 대상 월이 다르거나 누락된 자료는 순위에서 빼요.</p>}
    {!latestEnd && <p className="theme-muted">연속된 공시 월이 부족해 이 기간의 순유입 순위를 보류해요.</p>}
    <ol className="theme-list">{[...comparable, ...other].map(({ fund, theme, window }, i) => <li className="theme-fund-card" key={fund.series}>
      <div className="theme-fund-title"><div><strong translate="no">{fund.symbol}</strong><small>{theme} · 미국 상장 ETF</small></div><span className="theme-tag">{i < comparable.length ? comparable.length > 1 ? `${i + 1}위` : "확인" : "순위 제외"}</span></div>
      {window ? <><div className="theme-fund-value"><strong className={tone(window.net)}>{window.net == null ? "자료 부족" : usd(window.net)}</strong><span>{window.net == null ? `${window.count}/${window.need}개월 공시 확보` : window.ratio == null ? "시작 순자산 자료 없음" : `시작 순자산 대비 ${signedValue(window.ratio)}`}</span></div>
        <p className="theme-muted">대상 월: {monthName(window.end)}{window.need > 1 && `까지 ${window.need}개월`} · 최신 공시 공개일 {window.published}{(window.saved_copy ?? fund.saved_copy) ? " · 확인된 공시 저장본 포함" : fund.partial ? " · 일부 분기 미수신" : ""}</p><FlowMonths window={window} />
        {fund.latest && fund.latest.end > window.end && <p className="theme-muted">이 ETF의 더 최근 공개 월: <strong>{monthName(fund.latest.end)} {usd(fund.latest.net)}</strong> · <SourceLink href={fund.latest.months.at(-1)!.url}>공시 원문</SourceLink></p>}</> : <p className="theme-muted">{fund.latest ? `최근 확인 월 ${monthName(fund.latest.end)}. 선택 기간 자료 부족` : "공개된 설정·환매 자료를 아직 확보하지 못했어요."}</p>}
    </li>)}</ol>
  </div>;
}

export function StructureEvidence({ row }: { row: ThemeRow }) {
  return <section className="theme-structure" aria-label="장기 수요 근거">
    <h3>장기 수요 근거</h3>
    <p className="theme-muted">전망·확정·집행은 서로 다른 단계예요. 정책이나 국제 정세가 시세를 움직였다고 단정하지 않아요.</p>
    {row.structure.length ? <ol className="theme-list theme-structure-list">{row.structure.map((item) => <li key={`${item.published}-${item.source}`}>
      <div><time dateTime={item.published}>{item.published}</time><span className="theme-tag">{item.stage}</span></div>
      <p>{item.text}</p><small>{item.region} · {item.period} · <SourceLink href={item.url}>{item.source} 원문</SourceLink></small>
    </li>)}</ol> : <p className="theme-empty">구조 지표 미연결 · 확인된 예산·투자·계약 자료가 아직 없어요.</p>}
    <p className="theme-recheck"><strong>판단을 다시 볼 조건</strong> {row.review ?? "동일 조건에서 강세가 이어지는지, 상승 종목 비율과 공식 사업 근거가 함께 개선되는지 확인해요."}</p>
  </section>;
}

export function MemberList({ row }: { row: ThemeRow }) {
  if (!row.members.length) return <p className="theme-empty">선택한 지역에 확인된 편입 종목이 없어요.</p>;
  const movers = row.members.filter((member) => member.price);
  const up = movers[0], down = movers.at(-1);
  return <>
    <div className="theme-drivers">
      <div><span>상승 기여 상위</span><strong className={up?.price && up.price.change > 0 ? "theme-positive" : ""}>{up?.price && up.price.change > 0 ? `${up.name} ${signedValue(up.price.change)}` : "해당 종목 없음"}</strong></div>
      <div><span>하락 기여 상위</span><strong className={down?.price && down.price.change < 0 ? "theme-negative" : ""}>{down?.price && down.price.change < 0 ? `${down.name} ${signedValue(down.price.change)}` : "해당 종목 없음"}</strong></div>
    </div>
    <ul className="theme-list theme-members">{row.members.map((member) => {
      const proof = member.themes.find((match) => match.id === row.id)?.evidence;
      const price = member.price;
      const currency = member.market === "US" ? "USD" : "KRW";
      return <li key={member.symbol}><div className="theme-member-top"><div><strong>{member.name}</strong> <small translate="no">{member.symbol}</small></div><strong className={tone(member.price?.change ?? null)}>{member.price ? signedValue(member.price.change) : "자료 부족"}</strong></div>
        {proof ? <p className="theme-muted">{proof.reason} · <SourceLink href={proof.url}>{proof.source}</SourceLink> · {proof.date}</p> : <p className="theme-muted">직접 편입 · 자동 분류와 별개예요.</p>}
        {price && (price.close != null || price.turnover != null) && <p className="theme-price-meta">{price.close != null && <>마감가 {marketMoney(price.close, currency)}　</>}{price.turnover != null && <>마감 거래 추정 {marketMoney(price.turnover, currency)}{price.turnover_ratio != null && ` · 평소의 ${quantity(price.turnover_ratio)}배`}</>}</p>}
        {member.price && <small className="theme-price-meta">{member.stale ? "저장 시세 · " : "지연 일봉 · "}{member.price.start} ~ {member.price.end} · <span>시장 대비 {signedValue(member.price.relative, "%p")}</span> · <span>수신 {timestamp(member.received)}</span>{member.price_url && <> · <SourceLink href={member.price_url}>시세 출처</SourceLink></>}</small>}
      </li>;
    })}</ul>
  </>;
}

export function Breadth({ value }: { value: number | null }) {
  return <span className="theme-breadth">{value == null ? "—" : `${quantity(value)}%`}{value != null && <i aria-hidden="true"><b style={{ inlineSize: `${value}%` }} /></i>}</span>;
}
