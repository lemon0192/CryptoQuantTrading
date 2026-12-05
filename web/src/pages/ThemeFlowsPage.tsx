import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, Layers3, Plus, RefreshCw } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { CustomTheme, ThemeBoard, ThemeRegion, ThemeRow } from "../api/themeTypes";
import { Breadth, FundCards, MemberList, StructureEvidence } from "../components/ThemeFlowEvidence";
import { CustomEditor, InstrumentEvidence, InstrumentSearch, SourceLink, ThemeNotes } from "../components/ThemeOwnerTools";
import type { EditorDraft } from "../components/ThemeOwnerTools";
import { quantity, signedValue, themePeriods, timestamp, tone } from "../utils/themeFormat";
import "../styles/themes.css";

const regions = [{ id: "all", name: "한미 전체" }, { id: "kr", name: "한국" }, { id: "us", name: "미국" }] as const;
const views = [{ id: "rank", name: "테마 순위" }, { id: "funds", name: "ETF 순유입" }, { id: "search", name: "종목 검색" }, { id: "custom", name: "내 테마" }] as const;
const jobLabels: Record<string, string> = { price: "마감 시세", profile: "종목 분류", fund: "ETF 공시" };

function StatusLine({ data, archivedAt }: { data: ThemeBoard; archivedAt: string }) {
  const benchmarks = Object.values(data.benchmarks).sort((a, b) => a.name === "S&P 500" ? 1 : b.name === "S&P 500" ? -1 : b.name.localeCompare(a.name, "ko"));
  const missing = Object.keys(jobLabels).filter((job) => data.failed[job]).map((job) => jobLabels[job]);
  return <>
    <div className="theme-scope"><span><strong>{data.classified}</strong>/{data.universe}개 기업 자동 분류</span><span><strong>{data.observed}</strong>개 중복 제외 가격 관측</span><span>{data.price_source}</span></div>
    <div className="theme-date-strip">
      {benchmarks.map((item) => <div key={item.name}><strong>{item.name}</strong><span>{item.end ?? "자료 없음"}{item.stale || item.failed ? " · 저장본" : ""}</span><small>{item.end ? `수신 ${timestamp(item.received)}` : `기대 마감 ${item.expected || "확인 중"}`}</small></div>)}
    </div>
    <p className="theme-muted theme-job" role="status">{archivedAt ? "당시 확보한 자료예요. 이후 갱신이나 내 테마 변경은 반영하지 않아요." : data.jobs.length ? `${data.jobs.map((job) => jobLabels[job]).join(" · ")} 받는 중… 확보한 자료를 먼저 보여줘요.` : missing.length ? `${missing.join(" · ")} 일부를 받지 못했어요. 마지막 확인 자료와 누락 범위를 표시해요.` : "시장별 현지 마감일 기준이에요. 한국과 미국의 마감 시각은 달라요."}</p>
  </>;
}

function ThemeRanking({ rows, active, pick }: { rows: ThemeRow[]; active: string; pick: (id: string) => void }) {
  const ranked = rows.filter((row) => row.metrics.ranked);
  const high = ranked.find((row) => !row.parent && !row.custom && (row.metrics.relative ?? 0) > 0);
  const low = [...ranked].reverse().find((row) => !row.parent && !row.custom && (row.metrics.relative ?? 0) < 0);
  return <section className="theme-section" aria-labelledby="theme-ranking-heading">
    <div className="theme-section-header"><div><h2 id="theme-ranking-heading">시장을 주도한 테마</h2><p>같은 기간 시장 지수 대비 성과가 높은 순서예요.</p></div><span className="theme-tag">{ranked.length}/{rows.length}개 비교</span></div>
    <div className="theme-leaders">
      <button type="button" onClick={() => high && pick(high.id)} disabled={!high}><ArrowUpRight size={19} aria-hidden="true" /><span><small>시장 대비 강세</small><strong>{high?.name ?? "비교할 자료 없음"}</strong></span><b className={tone(high?.metrics.relative ?? null)}>{signedValue(high?.metrics.relative ?? null, "%p")}</b></button>
      <button type="button" onClick={() => low && pick(low.id)} disabled={!low}><ArrowDownRight size={19} aria-hidden="true" /><span><small>시장 대비 약세</small><strong>{low?.name ?? "비교할 자료 없음"}</strong></span><b className={tone(low?.metrics.relative ?? null)}>{signedValue(low?.metrics.relative ?? null, "%p")}</b></button>
    </div>
    <div className="theme-rank-head" aria-hidden="true"><span>테마</span><span>시장 대비</span><span>수익률</span><span>상승 종목</span><span>마감 거래 추정</span><span>관측</span></div>
    <ol className="theme-list theme-ranking">{rows.map((row, index) => <li key={row.id}>
      <button className="theme-rank-row" type="button" aria-pressed={row.id === active} onClick={() => pick(row.id)}>
        <span className="theme-rank-name"><small aria-hidden="true">{row.metrics.ranked ? String(index + 1).padStart(2, "0") : "—"}</small><strong>{row.name}{row.parent && <span className="theme-rank-sub">세부</span>}{row.custom && <span className="theme-rank-sub">내 테마</span>}</strong></span>
        <span className={tone(row.metrics.relative)}><span className="theme-metric-label">시장 대비</span>{signedValue(row.metrics.relative, "%p")}</span>
        <span className={tone(row.metrics.change)}><span className="theme-metric-label">수익률</span>{signedValue(row.metrics.change)}</span>
        <span><span className="theme-metric-label">상승 종목</span><Breadth value={row.metrics.breadth} /></span>
        <span><span className="theme-metric-label">거래 추정</span>{row.metrics.turnover_ratio == null ? "—" : `${quantity(row.metrics.turnover_ratio)}배`}</span>
        <span><span className="theme-metric-label">관측</span>{row.metrics.count}/{row.metrics.total}{!row.metrics.ranked && <small className="theme-row-insufficient"> · 보류</small>}</span>
      </button>
    </li>)}</ol>
    <details className="theme-method"><summary>계산 방법과 관측 한계</summary><p>표본 2개 이상, 편입 종목 절반 이상의 동기간 자료가 있을 때 순위를 매겨요. 각 종목을 같은 비중으로 계산하고, 코스피·코스닥·S&P 500 중 해당 시장의 지수와 비교해요. 종목은 배당·분할을 반영한 수정 종가, 지수는 가격 지수를 써요.</p><p>거래대금 추정은 마감 종가 × 거래량을 직전 20거래일 중앙값과 비교한 값이에요. 실제 체결대금이나 순유입이 아니에요. 테마는 서로 겹칠 수 있고, 전체 종목 수에는 한 번만 세요.</p><p>현재 분류로 본 과거 성과예요. 3년·5년은 충분한 시세가 있을 때만 표시해요. 당시 확보한 분류·시세·공시는 별도 보관 기록에서 확인해요.</p></details>
  </section>;
}

export function ThemeFlowsPage() {
  const [params, setParams] = useSearchParams();
  const [editor, setEditor] = useState<EditorDraft | null>(null);
  const [message, setMessage] = useState("");
  const cache = useQueryClient();
  const region = (regions.find((item) => item.id === params.get("region"))?.id ?? "all") as ThemeRegion;
  const period = themePeriods.find((item) => item.id === params.get("period"))?.id ?? "1w";
  const activeView = views.find((item) => item.id === params.get("view"))?.id ?? "rank";
  const archive = params.get("archive") ?? "";
  const board = useQuery({ queryKey: ["theme-board", region, period], queryFn: ({ signal }) => api.themeBoard(region, period, signal),
    refetchInterval: (query) => query.state.data?.jobs.length ? 4500 : 90_000, retry: false });
  const past = useQuery({ queryKey: ["theme-archive", archive], queryFn: ({ signal }) => api.themeArchive(archive, signal), enabled: Boolean(archive), staleTime: Infinity, retry: false });
  const data = archive ? past.data : board.data;
  const selected = data?.rows.find((row) => row.id === params.get("theme")) ?? data?.rows.find((row) => row.metrics.ranked) ?? data?.rows[0];
  const refresh = useMutation({ mutationFn: api.themeRefresh, onSuccess: (result) => { setMessage(result.started ? "새 자료 받기를 요청했어요." : "이 환경은 저장 자료만 사용해요."); void board.refetch(); } });
  const sync = (next: Record<string, string>) => setParams((current) => {
    const copy = new URLSearchParams(current);
    for (const [key, value] of Object.entries(next)) value ? copy.set(key, value) : copy.delete(key);
    return copy;
  }, { preventScrollReset: true });
  const pick = (id: string, fromSearch = false) => {
    sync({ theme: id, view: "rank", ...(fromSearch ? { region: "all", archive: "" } : {}) });
    window.requestAnimationFrame(() => {
      const panel = document.getElementById("theme-detail"); panel?.focus({ preventScroll: true }); panel?.scrollIntoView({ block: "start" });
    });
  };
  function saved(result: CustomTheme) {
    setEditor(null);
    setMessage(result.hidden ? "내 테마를 숨겼어요." : "내 테마를 저장했어요.");
    void cache.invalidateQueries({ queryKey: ["theme-board"] });
  }
  const toggle = useMutation({ mutationFn: (theme: CustomTheme) => api.saveTheme({ name: theme.name, symbols: theme.symbols, hidden: !theme.hidden }, theme.id), onSuccess: saved });
  const copying = useMutation({ mutationFn: async (row: ThemeRow) => {
    const full = region === "all" ? board.data : await api.themeBoard("all", period);
    const all = full?.rows.find((item) => item.id === row.id)?.members ?? row.members;
    return { name: `${row.name} 관찰`, symbols: all.slice(0, 18).map((member) => member.symbol), hidden: false };
  }, onSuccess: setEditor });
  const currentError = archive ? past.isError : board.isError;
  const fundEntries = (data?.funds ?? []).map((fund) => ({ fund, theme: data?.rows.find((row) => !row.custom && row.funds.some((item) => item.series === fund.series))?.name ?? "테마 ETF" }));

  return <div className="theme-desk">
    <header className="theme-mast">
      <Link to="/">← 지금 상황</Link>
      <div className="theme-mast-main"><div><h1><Layers3 aria-hidden="true" /> 글로벌 테마 수급</h1><p>무엇이 올랐는지, 실제로 어떤 ETF에 돈이 들어왔는지, 장기 수요 근거가 있는지를 나눠 봐요.</p></div>
        <button type="button" onClick={() => { setMessage(""); refresh.mutate(); }} disabled={refresh.isPending || Boolean(board.data?.jobs.length)}><RefreshCw size={16} aria-hidden="true" />{board.data?.jobs.length ? "자료 받는 중…" : "테마 자료 갱신"}</button></div>
    </header>

    <nav className="theme-views" aria-label="테마 관제 보기">{views.map((view) => <Link key={view.id} to={`?${new URLSearchParams({ ...Object.fromEntries(params), view: view.id, ...(view.id === "custom" || view.id === "search" ? { archive: "" } : {}) })}`} aria-current={activeView === view.id ? "page" : undefined} preventScrollReset>{view.name}</Link>)}</nav>
    {activeView !== "search" && activeView !== "custom" && <div className="theme-controls">
      <div className="theme-control-row"><div role="group" aria-label="관측 지역" className="theme-choice">{regions.map((item) => <button key={item.id} type="button" disabled={Boolean(archive)} aria-pressed={(archive ? "all" : region) === item.id} onClick={() => sync({ region: item.id })}>{item.name}</button>)}</div>
        {Boolean(board.data?.archives.length) && <label className="theme-archives">보관 기록<select name="theme-archive" value={archive} onChange={(event) => sync({ archive: event.target.value })}><option value="">현재 구성</option>{board.data?.archives.map((item) => <option value={item} key={item}>{timestamp(item)}</option>)}</select></label>}
      </div>
      {!archive ? <div className="theme-control-row theme-periods">{[["단기", 0, 3], ["중장기", 3, 8]].map(([label, start, end]) => <div key={label} className="theme-choice" role="group" aria-label={`${label} 기간`}><span>{label}</span>{themePeriods.slice(Number(start), Number(end)).map((item) => <button type="button" aria-pressed={period === item.id} key={item.id} onClick={() => sync({ period: item.id })}>{item.name}</button>)}</div>)}</div> : <p className="theme-tag">당시 관측 · 한미 전체 · 1주 · {timestamp(archive)}</p>}
      {data && <StatusLine data={data} archivedAt={archive} />}
    </div>}

    {(message || refresh.isError || toggle.isError || copying.isError) && <p className="theme-feedback" role="status">{refresh.error?.message || toggle.error?.message || copying.error?.message || message}</p>}
    {currentError && activeView !== "search" && <section className="theme-section"><h2>자료를 열지 못했어요.</h2><button type="button" onClick={() => void (archive ? past : board).refetch()}>다시 불러오기</button></section>}
    {!data && !currentError && activeView !== "search" && <p className="theme-empty" role="status">테마 관측 자료 여는 중…</p>}

    {data && selected && activeView === "rank" && <div className="theme-board-layout">
      <ThemeRanking rows={data.rows.filter((row) => !row.custom)} active={selected.id} pick={pick} />
      <article className="theme-section theme-detail" id="theme-detail" tabIndex={-1} aria-labelledby="theme-detail-heading">
        <div className="theme-section-header"><div><span className="theme-tag">{selected.custom ? "직접 구성" : selected.parent ? "세부 테마" : "자동 분류"}</span><h2 id="theme-detail-heading">{selected.name}</h2><p>{selected.metrics.count}/{selected.metrics.total}개 가격 관측 · {themePeriods.find((item) => item.id === data.period)?.name}</p></div>
          {!archive && !selected.custom && <button type="button" disabled={!selected.members.length || copying.isPending} onClick={() => copying.mutate(selected)}>내 테마로 복제</button>}
        </div>
        {selected.parent && <button className="theme-parent" type="button" onClick={() => selected.parent && pick(selected.parent)}>상위 테마 · {data.rows.find((row) => row.id === selected.parent)?.name}</button>}
        {!selected.metrics.ranked && <p className="theme-empty">표본이나 기간 자료가 부족해 순위를 보류해요.</p>}
        <h3>구성과 주도 종목</h3><MemberList row={selected} />
        <section className="theme-detail-funds"><h3>확인된 ETF 순유입</h3><p className="theme-muted">{data.period === "1d" || data.period === "1w" ? "일·주 단위 유입 자료가 없어 가장 최근 공개 월을 보여줘요." : "종목 수익률과 달리 공개된 월간 설정액에서 환매액을 뺀 값이에요."}</p><FundCards entries={selected.funds.map((fund) => ({ fund, theme: selected.name }))} period={data.period} scope={data.region} /></section>
        <StructureEvidence row={selected} />
        {!archive && <ThemeNotes key={selected.id} row={selected} />}
      </article>
    </div>}

    {data && activeView === "funds" && <section className="theme-section" aria-labelledby="theme-funds-heading"><div className="theme-section-header"><div><h2 id="theme-funds-heading">확인된 ETF 순유입·순유출</h2><p>미국에 상장된 표본 ETF의 월간 설정액 − 환매액이에요. 상장 지역과 펀드의 실제 투자 지역은 다를 수 있어요.</p></div></div>
      {data.period === "1d" || data.period === "1w" ? <p className="theme-empty">일별·주별 순유입은 확인되지 않았어요. 아래는 최근 공개 월 자료예요.</p> : null}
      <FundCards entries={fundEntries} period={data.period} scope={data.region} />
      <p className="theme-muted">주가 상승·거래량·순자산 증가로 순유입을 추정하지 않아요. 배당 재투자는 설정액에서 제외하고, 동일 펀드는 한 번만 세요. <SourceLink href={data.fund_source_url}>SEC N-PORT 안내</SourceLink></p>
    </section>}

    {activeView === "search" && <section className="theme-section" aria-labelledby="theme-search-heading"><div className="theme-section-header"><div><h2 id="theme-search-heading">어떤 테마에 속하나요?</h2><p>공식 업종과 실제 사업 분류를 따로 확인해요. 검색 가능한 범위와 순위에 쓰는 관측 종목은 다를 수 있어요.</p></div></div><InstrumentSearch renderResult={(instrument) => <InstrumentEvidence instrument={instrument} select={(id) => pick(id, true)} />} /></section>}

    {data && activeView === "custom" && <section className="theme-section" aria-labelledby="theme-custom-heading"><div className="theme-section-header"><div><h2 id="theme-custom-heading">내 테마</h2><p>직접 고른 종목을 비교해요. 공식 분류나 이전 관측 기록은 바뀌지 않아요.</p></div><button type="button" className="theme-primary" onClick={() => setEditor({ name: "", symbols: [], hidden: false })}><Plus size={16} aria-hidden="true" />테마 추가</button></div>
      {data.customs.length ? <ul className="theme-list theme-custom-list">{data.customs.map((theme) => <li key={theme.id}><div><strong>{theme.name}</strong><small>{theme.symbols.length}개 · {theme.hidden ? "숨김" : "표시 중"}</small></div><div>{!theme.hidden && <button type="button" onClick={() => pick(theme.id)}>비교 보기</button>}<button type="button" onClick={() => setEditor(theme)}>편집</button><button type="button" onClick={() => toggle.mutate(theme)} disabled={toggle.isPending}>{theme.hidden ? "다시 표시" : "숨기기"}</button></div></li>)}</ul> : <p className="theme-empty">저장한 테마가 없어요. 여기서 추가하거나 순위 화면에서 기본 테마를 복제해 보세요.</p>}
    </section>}
    {editor && <CustomEditor initial={editor} dismiss={() => setEditor(null)} saved={saved} />}
  </div>;
}
