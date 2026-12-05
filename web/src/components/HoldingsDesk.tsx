import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BriefcaseBusiness } from "lucide-react";
import { ApiClientError, api } from "../api/client";
import type { Holding, HoldingDesk as HoldingDeskData } from "../api/deskTypes";
import { DeskDisclosure, deskNumber, deskPercent, DeskTime } from "./DeskDisclosure";

const holdingsKey = ["desk-holdings"] as const;
const currencyLabel = (currency: string) => currency === "KRW" ? "원" : currency;
const holdingNumber = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 8 });

function HoldingRow({ row, edit, remove, busy }: { row: Holding; edit: () => void; remove: () => void; busy: boolean }) {
  const [removeOpen, setRemoveOpen] = useState(false);
  return <li className="desk-holding-row">
    <div className="desk-line"><h4>{row.label} <span className="desk-note num" translate="no">{row.symbol}</span></h4>
      <span className={`pill ${row.status === "old" ? "pill-warn" : "pill-muted"}`}>
        {row.status === "missing" ? "시세 없음" : row.status === "old" ? "지난 시세" : "확정 마감 시세"}
      </span>
    </div>
    <dl className="desk-meta-grid">
      <div><dt>보유 수량</dt><dd className="num">{row.quantity}</dd></div>
      <div><dt>평가 금액</dt><dd className="num">{row.value === null ? "—" : `${holdingNumber.format(row.value)} ${currencyLabel(row.currency)}`}</dd></div>
    </dl>
    {row.quote && <p className="desk-note">가격 {deskNumber.format(Number(row.quote.price))} {currencyLabel(row.currency)} · <DeskTime value={row.quote.observed_at} /> · {row.quote.source}</p>}
    {row.context && <p>{row.context.label} 참고: <span translate="no">{row.context.symbol}</span> {deskPercent.format(row.context.change_pct)}% (<DeskTime value={row.context.scheduled_at} /> 기준). 내 종목의 수익률은 아니에요.</p>}
    {row.effect && <p className="desk-holding-effect">{row.effect}</p>}
    <div className="desk-buttons">
      <button className="btn btn-sm" type="button" onClick={edit} disabled={busy} aria-label={`${row.label} 수량 수정`}>수량 수정</button>
      {!removeOpen && <button className="btn btn-sm" type="button" onClick={() => setRemoveOpen(true)} disabled={busy} aria-label={`${row.label} 삭제`}>삭제</button>}
    </div>
    {removeOpen && <div className="desk-callout" role="group" aria-label={`${row.label} 삭제 확인`}>
      <p>{row.label} 보유 기록을 삭제할까요?</p>
      <div className="desk-buttons">
        <button type="button" className="btn btn-sm" onClick={() => setRemoveOpen(false)} disabled={busy}>취소</button>
        <button type="button" className="btn btn-sm" onClick={remove} disabled={busy}>보유 기록 삭제</button>
      </div>
    </div>}
  </li>;
}

function HoldingsContents() {
  const client = useQueryClient();
  const [symbol, setSymbol] = useState("");
  const [quantity, setQuantity] = useState("");
  const [editing, setEditing] = useState(false);
  const selectRef = useRef<HTMLSelectElement>(null);
  const quantityRef = useRef<HTMLInputElement>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const query = useQuery({ queryKey: holdingsKey, queryFn: ({ signal }) => api.getDeskHoldings(signal), retry: false });
  const onError = (e: unknown) => setError(e instanceof ApiClientError && e.detail ? e.detail : "요청에 실패했어요. 잠시 뒤 다시 시도해 주세요.");
  const update = (data: HoldingDeskData) => client.setQueryData(holdingsKey, data);
  const save = useMutation({ mutationFn: api.saveDeskHolding, onError, onSuccess: (data) => {
    update(data); setNotice("보유 수량을 저장했어요."); setQuantity(""); setSymbol(""); setEditing(false);
  }});
  const remove = useMutation({ mutationFn: api.removeDeskHolding, onError, onSuccess: (data) => {
    update(data); setNotice("보유 기록을 삭제했어요.");
  }});
  const refresh = useMutation({ mutationFn: api.refreshDeskHoldings, onError, onSuccess: (data) => {
    update(data);
    setNotice(data.refresh_failed?.length ? `${data.refresh_failed.length}개 종목의 시세를 받지 못했어요. 마지막 수신 자료가 있으면 그대로 남겨요.` : "보유 종목의 마감 시세를 확인했어요.");
  }});
  const busy = save.isPending || remove.isPending || refresh.isPending;
  const data = query.data;
  const unsaved = !!quantity.trim() && !save.isPending;

  useEffect(() => {
    if (!unsaved) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = true; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved]);

  function submit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault(); setNotice(""); setError("");
    if (!symbol || !/^\d{1,12}(?:\.\d{1,8})?$/.test(quantity.trim()) || Number(quantity) <= 0) {
      setError("종목을 고르고 0보다 큰 수량을 입력해 주세요. 소수점은 8자리까지 입력할 수 있어요.");
      (symbol ? quantityRef.current : selectRef.current)?.focus();
      return;
    }
    save.mutate({ symbol, quantity: quantity.trim() });
  }

  if (query.isPending) return <p role="status">보유 내역을 불러오고 있어요…</p>;
  if (!data) return <div role="alert"><p>보유 내역을 불러오지 못했어요.</p><button className="btn btn-sm" type="button" onClick={() => void query.refetch()}>다시 불러오기</button></div>;
  return <section aria-label="보유 종목과 노출">
    <p>직접 입력한 수량은 이 환경에만 저장해요. 계좌에 연결하거나 보유 내역을 AI에 보내지 않아요.</p>
    <form className="desk-form" onSubmit={submit}>
      <label>보유 종목<select ref={selectRef} className="input" name="holding" value={symbol} disabled={editing || busy} onChange={(event) => setSymbol(event.target.value)}>
        <option value="">종목 선택</option>
        {data.options.map((item) => <option value={item.symbol} key={item.symbol}>{item.label.includes(`(${item.symbol})`) ? item.label : `${item.label} (${item.symbol})`}</option>)}
      </select></label>
      <label>보유 수량<input ref={quantityRef} className="input" name="holding_quantity" inputMode="decimal" value={quantity} maxLength={21} readOnly={busy}
        autoComplete="off" onChange={(event) => setQuantity(event.target.value)} placeholder="예: 1.25…" /></label>
      <div className="desk-buttons"><button className="btn btn-primary" type="submit" disabled={busy}>{save.isPending ? "저장 중…" : "보유 수량 저장"}</button>
        {editing && <button className="btn btn-sm" type="button" disabled={busy} onClick={() => {
          setEditing(false); setSymbol(""); setQuantity(""); setError(""); setNotice("");
        }}>수정 취소</button>}</div>
    </form>
    <div role="status">{notice && <p>{notice}</p>}</div>
    {error && <p role="alert" className="status-banner error">{error}</p>}
    {data.items.length > 0 ? <>
      <div className="desk-line desk-archive-head">
        <h3>통화별 평가 합계</h3>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => { setNotice(""); setError(""); refresh.mutate(); }}>
          {refresh.isPending ? "마감 시세를 받고 있어요…" : "보유 시세 받기"}
        </button>
      </div>
      <div className="desk-tags">{data.totals.map((row) => <span className="pill pill-accent num" key={row.currency}>
        {holdingNumber.format(row.value)} {currencyLabel(row.currency)}
      </span>)}{!data.totals.length && <span className="desk-note">평가에 쓸 수 있는 마감 시세가 없어요.</span>}</div>
      <p className="desk-note">시세가 없거나 오래된 종목은 합계에서 빼고, 다른 통화는 환산해 합치지 않아요.</p>
      {data.latest_exercise && <p><b>최근 실험 참고:</b> {data.latest_exercise}</p>}
      <ul className="desk-holdings">{data.items.map((row) => <HoldingRow row={row} key={row.symbol} busy={busy}
        edit={() => { setEditing(true); setSymbol(row.symbol); setQuantity(row.quantity); setError(""); setNotice("수량을 바꾼 뒤 다시 저장해 주세요."); quantityRef.current?.focus(); }}
        remove={() => { setNotice(""); setError(""); if (editing && symbol === row.symbol) { setEditing(false); setSymbol(""); setQuantity(""); } remove.mutate(row.symbol); }} />)}</ul>
    </> : <p>등록한 보유 종목이 없어요. 위에서 종목과 수량을 입력해 주세요.</p>}
  </section>;
}

export function HoldingsDesk() {
  return <DeskDisclosure title="보유 종목 노출" description="직접 기록한 자산의 평가와 시장 영향" icon={BriefcaseBusiness}><HoldingsContents /></DeskDisclosure>;
}
