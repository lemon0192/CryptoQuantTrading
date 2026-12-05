import { useRef, useState } from "react";
import { Check, ChevronDown, X } from "lucide-react";
import type { SituationSymbolOption } from "../api/types";
import "../styles/market-picker.css";

type Market = SituationSymbolOption["market"];

const markets = [
  { id: "kr_equity", label: "한국 시장" },
  { id: "us_equity", label: "미국 시장" },
  { id: "crypto", label: "코인" },
  { id: "macro", label: "거시 지표" },
] as const;

function marketSections(symbols: SituationSymbolOption[], market: Market) {
  const rows = symbols.filter((symbol) => symbol.market === market);
  if (market === "crypto" || market === "macro") {
    return [{ label: market === "crypto" ? "관제 코인" : "주요 지표", rows }];
  }
  return [
    { label: "주요 지수", rows: rows.filter((row) => row.asset_class === "index") },
    { label: "개별 종목", rows: rows.filter((row) => row.asset_class === "equity") },
    { label: "ETF", rows: rows.filter((row) => row.asset_class === "etf") },
  ].filter((section) => section.rows.length > 0);
}

export function MarketPicker({ symbols, selected, busy, onSelect }: {
  symbols: SituationSymbolOption[];
  selected: string;
  busy: boolean;
  onSelect: (symbol: SituationSymbolOption) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [market, setMarket] = useState<Market>("kr_equity");
  const current = symbols.find((symbol) => symbol.value === selected);
  const sections = marketSections(symbols, market);

  return (
    <div className="market-picker">
      <button type="button" id="global-symbol-select" className="btn market-trigger" aria-haspopup="dialog"
        aria-disabled={busy || symbols.length === 0}
        onClick={() => {
          if (busy || symbols.length === 0) return;
          setMarket(current?.market ?? "kr_equity");
          dialog.current?.showModal();
        }}>
        <span>관제 종목</span>
        <strong>{current?.label ?? "불러오는 중…"}</strong>
        <ChevronDown size={16} aria-hidden="true" />
      </button>

      <dialog ref={dialog} className="market-dialog" aria-labelledby="market-dialog-title" aria-describedby="market-dialog-desc"
        onKeyDown={(event) => event.stopPropagation()}>
        <header className="market-dialog-head">
          <div>
            <h2 id="market-dialog-title">관제 종목 선택</h2>
            <p id="market-dialog-desc">시장별로 살펴보고 관제할 지수나 종목을 골라 주세요.</p>
          </div>
          <button type="button" className="btn market-dialog-close" aria-label="관제 종목 선택 닫기" onClick={() => dialog.current?.close()}>
            <X size={18} aria-hidden="true" />
          </button>
        </header>
        <div className="market-switches" role="group" aria-label="관제 시장">
          {markets.map(({ id, label }) => (
            <button key={id} type="button" className="btn" aria-pressed={id === market} onClick={() => setMarket(id)}>
              {label}
            </button>
          ))}
        </div>
        <div className="market-results">
          {sections.length === 0 || sections.every(({ rows }) => rows.length === 0) ? <p className="market-empty">선택할 대상이 없어요.</p> : null}
          {sections.map(({ label, rows }) => (
            <section key={label} aria-label={label}>
              <h3>{label}</h3>
              <ul>
                {rows.map((row) => {
                  const active = row.value === selected;
                  const name = row.label.endsWith(` (${row.value})`) ? row.label.slice(0, -(row.value.length + 3)) : row.label;
                  return (
                    <li key={row.value}>
                      <button type="button" className="market-option" aria-current={active ? "true" : undefined} onClick={() => {
                        dialog.current?.close();
                        if (!active) onSelect(row);
                      }}>
                        <span>{name}</span>
                        <span className="market-option-code" translate="no">{row.value}</span>
                        {active ? <Check size={17} aria-hidden="true" /> : null}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
        </div>
      </dialog>
    </div>
  );
}
