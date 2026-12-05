import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ExternalLink, FileSearch, Sunrise } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { KoreaDisclosure, KoreaOpeningReport } from "../api/types";
import "../styles/korea-opening.css";

const companies = [{ symbol: "005930", name: "삼성전자" }, { symbol: "000660", name: "SK하이닉스" }] as const;
const clock = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const number = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const signed = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 2, signDisplay: "exceptZero" });
const quoteLabels: Record<string, [string, string, string]> = {
  SPX: ["S&P 500", "p", "%"], IXIC: ["나스닥 종합", "p", "%"],
  USDKRW: ["원·달러 환율", "원", "%"], US10Y: ["미국 10년물 금리", "%", "bp"],
};

function Stamp({ value }: { value: string }) {
  return <time dateTime={value}>{clock.format(new Date(value))}</time>;
}

function FilingList({ items, showCompany = false }: { items: KoreaDisclosure[]; showCompany?: boolean }) {
  return (
    <ul className="ko-desk-filings">
      {items.map((item) => <li key={item.receipt}>
        <div className="ko-desk-tags">
          {showCompany && <span className="pill pill-muted">{item.company}</span>}
          <span className="pill pill-accent">{item.category}</span>
          {item.correction && <span className="pill pill-muted">정정 공시</span>}
          {item.dilution_risk && <span className="pill pill-warn">희석 가능성 확인</span>}
        </div>
        <strong>{item.title}</strong>
        <div className="ko-desk-meta"><Stamp value={item.published_at} /> <span>한국 시간</span></div>
        <a href={item.url} target="_blank" rel="noopener noreferrer" aria-label={`${item.title} DART 원문 보기 (새 창)`}>
          DART 원문 <ExternalLink size={14} aria-hidden="true" />
        </a>
      </li>)}
    </ul>
  );
}

export function KoreaDisclosures({ selected }: { selected: string }) {
  const [symbol, setSymbol] = useState(companies.find((company) => company.symbol === selected)?.symbol ?? companies[0].symbol);
  const company = companies.find((item) => item.symbol === symbol)!;
  const client = useQueryClient();
  const filingKey = ["korea-disclosures", symbol] as const;
  const query = useQuery({ queryKey: filingKey, queryFn: ({ signal }) => api.getKoreaDisclosures(symbol, false, signal), staleTime: 60_000, retry: false });
  const refresh = useMutation({
    mutationFn: (target: string) => api.getKoreaDisclosures(target, true),
    onSuccess: (data, target) => client.setQueryData(["korea-disclosures", target], data),
  });
  const data = query.data;
  const updating = refresh.isPending && refresh.variables === symbol;
  const failed = query.isError || data?.status === "error" || (refresh.isError && refresh.variables === symbol);
  return (
    <section className="panel ko-desk" aria-labelledby="korea-filings-title">
      <div className="ko-desk-toolbar">
        <div>
          <h2 id="korea-filings-title"><FileSearch size={19} aria-hidden="true" /> 국내 주요 공시</h2>
          <p>금융감독원 DART 회사별 공개 공시 중 최근 5영업일의 주요 항목을 보여줘요.</p>
        </div>
        <button type="button" className="btn btn-sm" disabled={query.isFetching || refresh.isPending} onClick={() => refresh.mutate(symbol)}>공시 새로 받기</button>
      </div>
      <div className="ko-desk-tags" role="group" aria-label="공시 종목 선택">
        {companies.map((item) => <button type="button" className="btn btn-sm" key={item.symbol} aria-pressed={item.symbol === symbol}
          onClick={() => setSymbol(item.symbol)}>{item.name} <span className="num">{item.symbol}</span></button>)}
      </div>
      <div className="ko-desk-status" role="status">
        {(query.isFetching || updating) ? <p>{company.name} 공시를 불러오고 있어요…</p>
          : failed ? <p>새 공시를 받지 못했어요. ‘공시 새로 받기’로 다시 시도해 주세요.</p>
            : data?.status === "saved" ? <p>새 공시를 받지 못해 마지막으로 확인한 자료를 보여줘요.</p>
              : data?.status === "empty" ? <p>{company.name}의 최근 공개 목록에 분류된 주요 공시가 없어요.</p> : null}
        {data?.received_at && <p className="ko-desk-meta">마지막 정상 수신 <Stamp value={data.received_at} /> 한국 시간</p>}
        {data?.status === "saved" && data.items.length === 0 && <p>마지막 수신 때 분류된 주요 공시는 없었어요.</p>}
      </div>
      {!!data?.items.length && <FilingList items={data.items} />}
      <p className="ko-desk-meta">공시 제목으로 분류해요. 희석 가능성 표시는 방향 판단이 아니에요. 세부 조건과 정정 내용은 원문에서 확인해 주세요.</p>
    </section>
  );
}

function OpeningReport({ report }: { report: KoreaOpeningReport }) {
  return <>
    <div className="ko-desk-market">
      {report.quotes.map((quote) => {
        const [label, unit, changeUnit] = quoteLabels[quote.symbol] ?? [quote.symbol, "", ""];
        return <div className="ko-desk-quote" key={quote.symbol}>
          <div className="ko-desk-quote-head"><strong>{label}</strong><span className={`pill ${quote.status === "missing" ? "pill-muted" : "pill-warn"}`}>
            {quote.status === "missing" ? "자료 없음" : quote.status === "saved" ? "저장 자료" : "지연"}
          </span></div>
          {quote.status === "missing" ? <p className="ko-desk-meta">브리핑 판단에서 제외했어요.</p> : <>
            <div className="ko-desk-value num">{number.format(quote.value)}{unit} {quote.change !== null && <small>{signed.format(quote.change)}{changeUnit}</small>}</div>
            <p className="ko-desk-meta">관측 <time dateTime={quote.observation_date}>{quote.observation_date}</time> · <span translate="no">{quote.source}</span></p>
            <p className="ko-desk-meta">수신 <Stamp value={quote.received_at} /></p>
          </>}
        </div>;
      })}
    </div>
    <p className="ko-desk-meta">환율·금리는 발표가 늦을 수 있어요. 개장 당시 받은 자료의 기록이 아니라, 이후 수신한 값으로도 기준 시각에 해당하는 관측치를 보여줘요.</p>
    {report.checks.length > 0 && <div className="ko-desk-checks">
      <h4>확인할 점</h4><ul>{report.checks.map((item) => <li key={item}>{item}</li>)}</ul>
    </div>}
    <div className="ko-desk-checks">
      <h4>국내 주요 공시</h4>
      {report.filing_statuses.map((item) => <p key={item.company} className="ko-desk-meta">
        {item.company} · {item.status === "error" ? "수신 실패" : item.status === "saved" ? "마지막 수신 자료" : "공개 목록 확인"}
        {item.received_at && <> · <Stamp value={item.received_at} /></>}
      </p>)}
      {report.disclosures.length > 0 ? <FilingList items={report.disclosures} showCompany />
        : <p>{report.filing_statuses.every((item) => item.status === "ready" || item.status === "empty")
          ? "수신한 목록에서 기준 시각에 해당하는 주요 공시가 없어요." : "기준 시각에 넣을 수 있는 주요 공시를 확인하지 못했어요."}</p>}
      <Link to="/intelligence">종목별 공시 더 보기</Link>
    </div>
  </>;
}

export function KoreaOpeningDesk() {
  const [opened, setOpened] = useState(false);
  const client = useQueryClient();
  const key = ["korea-opening"] as const;
  const query = useQuery({ queryKey: key, queryFn: ({ signal }) => api.getKoreaOpening(false, signal), enabled: opened, staleTime: 60_000, retry: false });
  const refresh = useMutation({ mutationFn: () => api.getKoreaOpening(true), onSuccess: (data) => client.setQueryData(key, data) });
  const data = query.data;
  return (
    <details className="ops-resource" onToggle={(event) => setOpened(event.currentTarget.open)}>
      <summary>
        <Sunrise size={20} aria-hidden="true" />
        <span><strong>한국장 개장 전 브리핑</strong><small>미국장 마감, 환율·금리, 국내 공시</small></span>
        <ChevronDown size={18} className="ops-disclosure-icon" aria-hidden="true" />
      </summary>
      {opened && <section className="ops-resource-body ko-desk ko-desk-opening" aria-label="개장 전 브리핑 상세">
        <div className="ko-desk-toolbar">
          <div>
            <h3>{data?.market === "closed" ? "오늘은 한국장 휴장" : data?.market === "reference" ? "오늘 개장 전 기준으로 다시 보기" : data ? "한국장 개장 전 점검" : "개장 전 자료 확인"}</h3>
            {data && <p>자료 기준 <Stamp value={data.cutoff} /> 한국 시간</p>}
            {data?.received_at && <p className="ko-desk-meta">마지막 정상 수신 <Stamp value={data.received_at} /> 한국 시간</p>}
          </div>
          <button type="button" className="btn btn-sm" disabled={query.isFetching || refresh.isPending} onClick={() => refresh.mutate()}>브리핑 새로 받기</button>
        </div>
        <div role="status">
          {(query.isFetching || refresh.isPending) && <p>미국장 마감과 국내 주요 공시를 확인하고 있어요…</p>}
          {(query.isError || refresh.isError || data?.status === "error") && <p>브리핑 자료를 받지 못했어요. 잠시 뒤 다시 받아 주세요.</p>}
          {data?.status === "saved" && <p>새 자료를 받지 못했어요. 아래에서 마지막으로 저장한 브리핑을 열어 보세요.</p>}
          {data?.status === "ready" && data.saved_report && <p>일부 자료를 받지 못했어요. 아래에서 이전 자료도 확인할 수 있어요.</p>}
        </div>
        {data?.status === "ready" && <OpeningReport report={data} />}
        {data?.saved_report && <details className="ko-desk-archive">
          <summary>{data.saved_report.date} 저장된 브리핑 보기</summary>
          <p className="ko-desk-meta">이전 수신 자료예요. 현재 브리핑에는 반영하지 않아요.</p>
          <p className="ko-desk-meta">자료 기준 <Stamp value={data.saved_report.cutoff} /> 한국 시간</p>
          {data.saved_report.received_at && <p className="ko-desk-meta">마지막 정상 수신 <Stamp value={data.saved_report.received_at} /> 한국 시간</p>}
          <OpeningReport report={data.saved_report} />
        </details>}
      </section>}
    </details>
  );
}
