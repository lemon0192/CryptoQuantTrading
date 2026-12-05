import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Search, X } from "lucide-react";
import { api } from "../api/client";
import type { CustomTheme, CustomThemeInput, ThemeInstrument, ThemeRow } from "../api/themeTypes";
import { marketName } from "../utils/themeFormat";

export function SourceLink({ href, children }: { href: string; children: ReactNode }) {
  return <a className="theme-source" href={href} target="_blank" rel="noreferrer">{children}<ExternalLink size={13} aria-hidden="true" /></a>;
}

export function InstrumentName({ instrument }: { instrument: ThemeInstrument }) {
  return <><strong>{instrument.name}</strong><small><span translate="no">{instrument.symbol.split(".")[0]}</span> · {marketName[instrument.market]}{instrument.type === "etf" ? " ETF" : ""}</small></>;
}

export function InstrumentSearch({ renderResult }: { renderResult: (instrument: ThemeInstrument) => ReactNode }) {
  const id = useId();
  const [term, setTerm] = useState("");
  const search = useQuery({ queryKey: ["theme-search", term], queryFn: ({ signal }) => api.themeSearch(term, signal), enabled: Boolean(term), retry: false });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = String(new FormData(event.currentTarget).get("q") ?? "").trim();
    if (!next) return;
    if (next === term) void search.refetch();
    setTerm(next);
  }
  return <div className="theme-search">
    <form onSubmit={submit}>
      <label htmlFor={id}>종목명 또는 종목코드</label>
      <div className="theme-search-bar"><input id={id} name="q" type="search" maxLength={50} required autoComplete="off" spellCheck={false} placeholder="삼성전자, 005930, NVDA…" />
        <button type="submit" disabled={search.isFetching}><Search size={16} aria-hidden="true" />{search.isFetching ? "검색 중…" : "검색"}</button></div>
    </form>
    {term && <p role="status" className="theme-muted">{search.isFetching ? "공식 자료에서 종목을 찾고 있어요…" : search.isError || search.data?.status === "unavailable" ? "일부 공식 자료에 연결하지 못했어요. 결과가 없으면 종목코드로 다시 검색해 주세요." : search.data?.items.length ? `${search.data.items.length}개 종목을 찾았어요.` : "확인된 종목이 없어요. 이름이나 코드를 다시 확인해 주세요."}</p>}
    {search.data?.items.length ? <ul className="theme-list theme-search-results">{search.data.items.map((instrument) => <li key={instrument.symbol}>{renderResult(instrument)}</li>)}</ul> : null}
  </div>;
}

export function InstrumentEvidence({ instrument, select }: { instrument: ThemeInstrument; select: (id: string) => void }) {
  return <div className="theme-instrument-card">
    <div className="theme-instrument-name"><InstrumentName instrument={instrument} /></div>
    {instrument.industry ? <p className="theme-muted">공식 업종: <SourceLink href={instrument.industry.url}>{instrument.industry.label}{instrument.industry.code && ` (${instrument.industry.code})`}</SourceLink> <small>확인일 {instrument.industry.date}</small></p> : <p className="theme-muted">{instrument.type === "etf" ? "기업 업종 분류 대상이 아니에요." : "공식 업종 자료를 아직 받지 못했어요."}</p>}
    {instrument.themes.length ? <ul className="theme-list theme-evidence-list">{instrument.themes.map(({ id, name, evidence }) => <li key={id}>
      <button type="button" onClick={() => select(id)}>{name} <span aria-hidden="true">→</span></button>
      <span>{evidence.reason} · <SourceLink href={evidence.url}>{evidence.source}</SourceLink> <small>{evidence.date}</small></span>
    </li>)}</ul> : <p className="theme-muted">{instrument.state === "unclassified" ? "자동 테마 미분류" : "테마 확인 필요"} · 근거 없이는 자동 편입하지 않아요.</p>}
  </div>;
}

export type EditorDraft = CustomThemeInput & { id?: string };

function useUnsaved(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = true; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
}

export function CustomEditor({ initial, dismiss, saved }: { initial: EditorDraft; dismiss: () => void; saved: (theme: CustomTheme) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const nameId = useId();
  const [name, setName] = useState(initial.name);
  const [symbols, setSymbols] = useState(initial.symbols);
  const [message, setMessage] = useState("");
  useUnsaved(name !== initial.name || symbols.join("/") !== initial.symbols.join("/"));
  useEffect(() => { const element = dialog.current; if (element && !element.open) element.showModal(); }, []);
  const mutation = useMutation({ mutationFn: () => api.saveTheme({ name: name.trim(), symbols, hidden: initial.hidden }, initial.id), onSuccess: saved });
  return <dialog className="theme-edit-dialog" ref={dialog} aria-labelledby={`${nameId}-heading`} onCancel={(event) => { event.preventDefault(); if (!mutation.isPending) dismiss(); }}>
    <header><h2 id={`${nameId}-heading`}>{initial.id ? "내 테마 편집" : "내 테마 추가"}</h2><button type="button" onClick={dismiss} disabled={mutation.isPending} aria-label="편집 닫기"><X aria-hidden="true" size={18} /></button></header>
    <p className="theme-muted">직접 선택한 구성은 공식 자동 분류와 별도로 기록해요. 편입은 최대 18개예요.</p>
    <label htmlFor={nameId}>테마 이름 *</label><input id={nameId} name="theme-name" autoComplete="off" maxLength={40} value={name} onChange={(event) => setName(event.target.value)} />
    <fieldset><legend>편입할 종목 *</legend>
      {symbols.length ? <ul className="theme-list theme-chips">{symbols.map((symbol) => <li key={symbol}><button type="button" onClick={() => setSymbols(symbols.filter((item) => item !== symbol))} aria-label={`${symbol} 편입 제외`}><span translate="no">{symbol}</span> <X size={13} aria-hidden="true" /></button></li>)}</ul> : <p className="theme-muted">검색 결과에서 종목을 담아 주세요.</p>}
      <InstrumentSearch renderResult={(instrument) => <div className="theme-choose"><div className="theme-instrument-name"><InstrumentName instrument={instrument} /></div><button type="button" disabled={symbols.includes(instrument.symbol) || symbols.length >= 18} onClick={() => { setSymbols([...symbols, instrument.symbol]); setMessage(""); }}>{symbols.includes(instrument.symbol) ? "담았어요" : "담기"}</button></div>} />
    </fieldset>
    <p role="status" className="theme-error">{message || (mutation.isError ? mutation.error.message : "")}</p>
    <footer><button type="button" disabled={mutation.isPending} onClick={dismiss}>취소</button><button type="button" className="theme-primary" disabled={mutation.isPending} onClick={() => {
      if (!name.trim() || !symbols.length) { setMessage("테마 이름을 입력하고 종목을 한 개 이상 담아 주세요."); if (!name.trim()) document.getElementById(nameId)?.focus(); return; }
      setMessage(""); mutation.mutate();
    }}>{mutation.isPending ? "저장 중…" : "테마 저장"}</button></footer>
  </dialog>;
}

export function ThemeNotes({ row }: { row: ThemeRow }) {
  const cache = useQueryClient();
  const key = ["theme-notes", row.id];
  const id = useId();
  const [draft, setDraft] = useState(false);
  const [saved, setSaved] = useState(false);
  useUnsaved(draft);
  const items = useQuery({ queryKey: key, queryFn: ({ signal }) => api.themeNotes(row.id, signal) });
  const mutation = useMutation({ mutationFn: (form: FormData) => api.saveThemeNote(row.id, {
    text: String(form.get("note")), date: String(form.get("date")), url: String(form.get("url")),
  }), onSuccess: () => { setDraft(false); setSaved(true); void cache.invalidateQueries({ queryKey: key }); } });
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });

  return <section className="theme-notes" aria-labelledby={`${id}-heading`}>
    <h3 id={`${id}-heading`}>내 관찰 메모</h3><p className="theme-muted">이 환경에만 저장해요. 공식 자료나 자동 판단에 반영하지 않아요.</p>
    {items.isError && <p role="status" className="theme-error">메모를 불러오지 못했어요. <button type="button" onClick={() => void items.refetch()}>다시 불러오기</button></p>}
    {items.data?.items.length ? <ul className="theme-list theme-evidence-list">{items.data.items.map((item) => <li className="theme-note" key={item.id}><time dateTime={item.date}>{item.date}</time><p>{item.text}</p>{item.url && <SourceLink href={item.url}>내가 남긴 원문</SourceLink>}</li>)}</ul> : null}
    <form className="theme-note-form" onChange={() => { setDraft(true); setSaved(false); }} onSubmit={(event) => {
      event.preventDefault();
      const form = event.currentTarget;
      mutation.mutate(new FormData(form), { onSuccess: () => form.reset() });
    }}>
      <div><label htmlFor={`${id}-date`}>관찰 날짜 *</label><input id={`${id}-date`} name="date" type="date" defaultValue={today} required /></div>
      <div><label htmlFor={`${id}-url`}>원문 주소 (선택)</label><input id={`${id}-url`} name="url" type="url" maxLength={500} autoComplete="off" spellCheck={false} placeholder="https://…" /></div>
      <div className="theme-note-body"><label htmlFor={`${id}-note`}>관찰 내용 *</label><textarea id={`${id}-note`} name="note" rows={3} maxLength={800} required /></div>
      <button className="theme-primary" type="submit" disabled={mutation.isPending}>{mutation.isPending ? "저장 중…" : "관찰 메모 저장"}</button>
      <p role="status" className={mutation.isError ? "theme-error" : "theme-muted"}>{mutation.isError ? mutation.error.message : saved ? "관찰 메모를 저장했어요." : ""}</p>
    </form>
  </section>;
}
