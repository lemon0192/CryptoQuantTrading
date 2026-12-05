import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock } from "lucide-react";
import { api } from "../api/client";
import type { AnalysisMode, ReportsDesk, ScheduledReport } from "../api/deskTypes";
import { DeskDisclosure, deskNumber, deskPercent, DeskTime } from "./DeskDisclosure";

const reportKey = ["desk-reports"] as const;
const symbolLabel: Record<string, string> = { KOSPI: "코스피", SPX: "S&P 500", IXIC: "나스닥 종합", BTCUSDT: "비트코인", ETHUSDT: "이더리움" };

export function AnalysisSource({ mode }: { mode: AnalysisMode }) {
  const text = mode === "baze_ai" ? "AI 해설" : mode === "budget_fallback" ? "일일 한도 도달 · 규칙 기반"
    : mode === "offline_fallback" ? "AI 응답 없음 · 규칙 기반" : "규칙 기반";
  return <span className="pill pill-muted">{text}</span>;
}

function status(report: ScheduledReport) {
  if (report.status === "unavailable") return "자료 없음";
  if (report.missed) return report.status === "partial" ? "부재중 보고 · 일부 자료" : "부재중 보고";
  return report.status === "partial" ? "일부 자료" : "시간에 맞춰 작성";
}

function ReportContents({ report }: { report: ScheduledReport }) {
  const client = useQueryClient();
  const explain = useMutation({
    mutationFn: () => api.analyzeDeskReport(report.id),
    onSuccess: (analysis) => client.setQueryData<ReportsDesk>(reportKey, (data) => data && ({
      ...data, reports: data.reports.map((row) => row.id === report.id ? { ...row, analysis } : row),
    })),
  });
  const fetchedAnalysis = explain.data ?? report.analysis;
  return <article className="desk-report-sheet" aria-label="선택한 정기 보고">
    <header className="desk-line">
      <h3>{report.label}</h3>
      <span className={`pill ${report.missed ? "pill-warn" : "pill-muted"}`}>{status(report)}</span>
    </header>
    <dl className="desk-meta-grid">
      <div><dt>보고 기준</dt><dd><DeskTime value={report.scheduled_at} /></dd></div>
      <div><dt>{report.status === "unavailable" ? "자료 확인" : report.missed ? "복원" : "작성"}</dt><dd><DeskTime value={report.created_at} /></dd></div>
    </dl>
    {report.status === "unavailable" ? <p>이 일정에 해당하는 확정 자료를 받지 못했어요. 다른 날 가격으로 대신하지 않아요.</p> : <>
      {report.missed && <p className="desk-note">지난 일정의 확정 마감 자료를 나중에 받아 정리했어요.</p>}
      {report.status === "partial" && <p className="desk-note">받지 못한 항목은 비교에서 뺐어요.</p>}
      <ul className="desk-report-bars">{report.observations.map((row) => <li key={row.symbol}>
        <div className="desk-line"><b>{symbolLabel[row.symbol] ?? row.symbol}</b>
          {row.close !== null && <span className="num">{deskNumber.format(row.close)} {row.symbol.endsWith("USDT") ? "USDT" : "p"}</span>}
        </div>
        {row.close === null ? <p>정해진 마감 자료 없음</p> : <>
          <p>{row.change_pct === null ? "직전 값이 없어 비교할 수 없어요." : <>직전 마감 대비 <span className="num">{deskPercent.format(row.change_pct)}%</span></>}</p>
          <p className="desk-note"><DeskTime value={row.observed_at} /> · {row.source}</p>
        </>}
      </li>)}</ul>
      {!!report.headlines?.length && <details className="desk-subdetails"><summary>참고 뉴스 · 비슷한 기사 묶음</summary>
        <ul className="desk-report-bars">{report.headlines.map((item) => <li key={item.title}>
          <b>{item.title}</b><p className="desk-note">{item.source} · <DeskTime value={item.published_at} /></p>
        </li>)}</ul>
      </details>}
      {fetchedAnalysis && <section className="desk-callout" aria-label="정기 보고 해설">
        <AnalysisSource mode={fetchedAnalysis.mode} /><p>{fetchedAnalysis.summary}</p><p>{fetchedAnalysis.watch}</p>
      </section>}
      {fetchedAnalysis?.mode !== "baze_ai" && <button className="btn btn-sm" type="button" disabled={explain.isPending} onClick={() => explain.mutate()}>
        {explain.isPending ? "해설을 정리하고 있어요…" : fetchedAnalysis ? "AI 해설 다시 요청" : "AI 심층 해설 요청"}
      </button>}
      {explain.isError && <p role="alert">해설을 받지 못했어요. 마감 자료는 그대로 볼 수 있어요.</p>}
    </>}
  </article>;
}

function ReportsContents() {
  const [selection, select] = useState<string | null>(null);
  const query = useQuery({ queryKey: reportKey, queryFn: ({ signal }) => api.getDeskReports(signal),
    refetchInterval: (data) => data.state.data?.collecting ? 3000 : 30_000, retry: false });
  if (query.isPending) return <p role="status">정기 보고를 확인하고 있어요…</p>;
  if (!query.data) return <div role="alert"><p>정기 보고를 불러오지 못했어요.</p><button className="btn btn-sm" type="button" onClick={() => void query.refetch()}>다시 불러오기</button></div>;
  const { reports, next_at, next_label, collecting } = query.data;
  const current = reports.find((row) => row.id === selection) ?? reports[0];
  return <section aria-label="정기 보고 목록">
    <div className="desk-line desk-archive-head">
      <span className="desk-note">모든 시각은 한국 시간이에요.</span>
      {next_at && <span>다음 보고 <b>{next_label}</b> · <DeskTime value={next_at} /></span>}
    </div>
    {collecting && <p role="status">놓친 일정의 마감 자료를 확인하고 있어요…</p>}
    {current ? <div className="desk-report-layout">
      <div className="desk-list" role="group" aria-label="최근 7일 보고">
        {reports.map((row) => <button type="button" aria-pressed={row.id === current.id} key={row.id} onClick={() => select(row.id)}>
          <b>{row.label}</b><span><DeskTime value={row.scheduled_at} /> · {status(row)}</span>
        </button>)}
      </div>
      <ReportContents key={current.id} report={current} />
    </div> : <p>최근 7일에 저장된 보고가 없어요. 앱이 켜져 있으면 다음 일정부터 자동으로 기록해요.</p>}
  </section>;
}

export function ScheduledReportsDesk() {
  return <DeskDisclosure title="정기 보고" description="한미 시장과 주말 코인 · 부재중 보고" icon={CalendarClock}><ReportsContents /></DeskDisclosure>;
}
