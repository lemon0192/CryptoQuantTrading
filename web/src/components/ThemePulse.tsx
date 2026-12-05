import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Layers3 } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { monthName, signedValue, tone, usd } from "../utils/themeFormat";

export function ThemePulse() {
  const { data, isError, isPending } = useQuery({ queryKey: ["theme-summary"], queryFn: api.themeSummary,
    refetchInterval: (query) => query.state.data?.jobs.length ? 7000 : 120_000, retry: false });
  const lastCloses = Object.values(data?.benchmarks ?? {}).filter((item) => item.end);
  const dates = [...new Set(lastCloses.map((item) => item.end))].sort();
  return <section className="theme-pulse" aria-label="글로벌 테마 수급 요약">
    <div className="theme-pulse-head"><Link to="/themes"><Layers3 size={19} aria-hidden="true" />글로벌 테마 수급 <ArrowRight size={16} aria-hidden="true" /></Link>
      <p className="theme-muted">한미 · 1주 · {dates.length ? `마감 ${dates.join(" / ")}${lastCloses.some((item) => item.stale || item.failed) ? " · 저장본 포함" : ""}` : "마감 자료 확인"}</p></div>
    {data ? <div className="theme-pulse-grid">
      <div><h3>시장 대비 강세</h3>{data.gain.length ? data.gain.map((item) => <Link key={item.id} to={`/themes?theme=${item.id}`}><span>{item.name}</span><strong className={tone(item.relative)}>{signedValue(item.relative, "%p")}</strong></Link>) : <p className="theme-muted">강세를 확인한 테마 없음</p>}</div>
      <div><h3>시장 대비 약세</h3>{data.loss.length ? data.loss.map((item) => <Link key={item.id} to={`/themes?theme=${item.id}`}><span>{item.name}</span><strong className={tone(item.relative)}>{signedValue(item.relative, "%p")}</strong></Link>) : <p className="theme-muted">약세를 확인한 테마 없음</p>}</div>
      <div><h3>ETF 순유입 · {data.month ? monthName(data.month) : "최근 공개 월"}{data.funds.some((fund) => fund.saved_copy) ? " · 저장본 포함" : ""}</h3>{data.funds.length ? data.funds.map((fund) => <Link key={fund.symbol} to="/themes?view=funds"><span translate="no">{fund.symbol}</span><strong className="theme-positive">{usd(fund.latest.net)}</strong></Link>) : <p className="theme-muted">{data.jobs.includes("fund") ? "공시 확인 중…" : "확인된 순유입 없음"}</p>}</div>
    </div> : <p className="theme-muted" role="status">{isError ? "요약을 불러오지 못했어요. 상세 화면에서 다시 확인해 주세요." : isPending ? "마감 시세와 공시를 확인하는 중…" : "비교할 자료가 없어요."}</p>}
  </section>;
}
