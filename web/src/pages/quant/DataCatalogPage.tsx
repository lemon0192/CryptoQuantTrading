import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Database, Play } from "lucide-react";
import { api } from "../../api/client";
import type { RenderCandle } from "../../api/types";
import { useTaskRunner } from "../../api/ws";
import { EmptyState } from "../../components/EmptyState";
import { SnapshotCandleChart } from "../../components/FinancialCharts";
import { NextStepButton } from "../../components/NextStepButton";
import { useWorkspaceStore } from "../../store/useWorkspaceStore";
import { formatNum, formatUtcShort, timeframeLabel } from "../../utils/labels";

export function DataCatalogPage() {
  const queryClient = useQueryClient();
  const { runTask } = useTaskRunner();
  const selectedSnapshotId = useWorkspaceStore((s) => s.selectedSnapshotId);
  const setSelectedSnapshotId = useWorkspaceStore((s) => s.setSelectedSnapshotId);
  const setBanner = useWorkspaceStore((s) => s.setBanner);

  const [symbol, setSymbol] = useState("BTCUSDT");
  const [timeframe, setTimeframe] = useState("1h");
  const [startIso, setStartIso] = useState("2026-01-01T00:00:00Z");
  const [endIso, setEndIso] = useState("2026-01-08T00:00:00Z");
  const [allowGaps, setAllowGaps] = useState(false);
  const [activePresetDays, setActivePresetDays] = useState<number | null>(7);
  const [previewMode, setPreviewMode] = useState<"chart" | "table">("chart");
  const [showCustomDates, setShowCustomDates] = useState(false);

  const snapshotsQuery = useQuery({
    queryKey: ["catalog", "snapshots"],
    queryFn: api.getSnapshots,
  });

  const activeSnapId = selectedSnapshotId || snapshotsQuery.data?.selected_snapshot_id || "";

  const previewQuery = useQuery({
    queryKey: ["catalog", "preview", activeSnapId],
    queryFn: () => api.previewSnapshot(activeSnapId, 120),
    enabled: Boolean(activeSnapId),
  });

  const snapshots = snapshotsQuery.data?.snapshots ?? [];

  const applyPreset = async (days: number) => {
    setActivePresetDays(days);
    try {
      const range = await api.getPresetRange(days);
      setStartIso(range.start);
      setEndIso(range.end);
    } catch (err) {
      const e = err as { message?: string; detail?: string };
      setBanner({ kind: "error", message: e.message ?? "기간 설정 오류", detail: e.detail ?? "" });
    }
  };

  const handleSample = async () => {
    const done = await runTask(api.startSampleSnapshot);
    if (done?.status === "succeeded") {
      await queryClient.invalidateQueries({ queryKey: ["catalog"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      await queryClient.invalidateQueries({ queryKey: ["selection"] });
    }
  };

  const handleQuality = async () => {
    await runTask(() =>
      api.startQualityCheck({ symbol, timeframe, start_iso: startIso, end_iso: endIso }),
    );
    await queryClient.invalidateQueries({ queryKey: ["catalog"] });
  };

  const handleCollect = async () => {
    const done = await runTask(() =>
      api.startCollectSnapshot({
        symbol,
        timeframe,
        start_iso: startIso,
        end_iso: endIso,
        allow_gaps: allowGaps,
      }),
    );
    if (done?.status === "succeeded") {
      await queryClient.invalidateQueries({ queryKey: ["catalog"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      await queryClient.invalidateQueries({ queryKey: ["selection"] });
    }
  };

  const handleSelectRow = async (snapshotId: string) => {
    setSelectedSnapshotId(snapshotId);
    try {
      await api.putSelection({ selected_snapshot_id: snapshotId });
    } catch {
      // keep local selection
    }
  };

  const previewRows = previewQuery.data?.rows ?? [];
  const previewCandles: RenderCandle[] = previewRows.map((r) => ({
    open_ms: Number(r.open_ms),
    open: Number(r.open),
    high: Number(r.high),
    low: Number(r.low),
    close: Number(r.close),
    bullish: Number(r.close) >= Number(r.open),
  }));

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Header & Quick Start */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="step-kicker">1단계 · 분석할 과거 가격 가져오기</div>
            <h1 className="page-title">① 데이터 준비 · 과거 시세 묶음(스냅샷)</h1>
            <p className="panel-subtitle">
              먼저 테스트에 사용할 과거 가격 데이터를 준비합니다. 한 번 저장한 묶음은 바뀌지 않아 여러 매매 규칙을 공정하게 비교할 수 있어요.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-bull" onClick={() => void handleSample()}>
              <Play size={15} aria-hidden="true" />
              <span>샘플 데이터로 바로 시작</span>
            </button>
            <NextStepButton
              targetTabIndex={1}
              label="다음 단계: ② 전략 백테스트"
              snapshotId={activeSnapId}
            />
          </div>
        </div>

        {/* Collector Form */}
        <div className="panel-soft">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
            <div style={{ fontWeight: 700, fontSize: "0.92rem" }}>
              거래소에서 실제 과거 가격 불러오기 (거래소 로그인·계좌 불필요)
            </div>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setShowCustomDates((v) => !v)}
            >
              {showCustomDates ? "날짜 직접 입력 접기" : "날짜 직접 입력하기 (선택)"}
            </button>
          </div>

          <div className="grid-3">
            <div className="field">
              <label htmlFor="cat-symbol">코인 종목</label>
              <input
                id="cat-symbol"
                className="input num"
                placeholder="예: BTCUSDT, ETHUSDT"
                value={symbol}
                onChange={(e) => setSymbol(e.target.value)}
              />
              <span className="field-hint">BTCUSDT(비트코인), ETHUSDT(이더리움)처럼 입력하세요.</span>
            </div>

            <div className="field">
              <label htmlFor="cat-tf">캔들 1개 시간 단위</label>
              <select
                id="cat-tf"
                className="select"
                value={timeframe}
                onChange={(e) => setTimeframe(e.target.value)}
              >
                <option value="1m">1분봉 (아주 짧은 변동)</option>
                <option value="5m">5분봉</option>
                <option value="15m">15분봉</option>
                <option value="1h">1시간봉 (입문자 추천)</option>
                <option value="4h">4시간봉</option>
                <option value="1d">일봉 (하루 단위 긴 흐름)</option>
              </select>
              <span className="field-hint">처음에는 '1시간봉'이 보기 쉽고 적당해요.</span>
            </div>

            <div className="field">
              <label>가져올 기간 (오늘 기준)</label>
              <div className="seg-group" role="group" aria-label="기간 빠른 선택">
                {[1, 7, 30].map((d) => (
                  <button
                    key={d}
                    type="button"
                    className={`seg-btn ${activePresetDays === d ? "active" : ""}`}
                    onClick={() => void applyPreset(d)}
                  >
                    최근 {d}일
                  </button>
                ))}
              </div>
              <span className="field-hint">버튼만 누르면 기간이 자동으로 맞춰집니다.</span>
            </div>
          </div>

          {showCustomDates ? (
            <div className="grid-2" style={{ marginTop: 10 }}>
              <div className="field">
                <label htmlFor="cat-start">시작 시각 (세계 표준시 UTC)</label>
                <input
                  id="cat-start"
                  className="input num"
                  value={startIso}
                  onChange={(e) => {
                    setActivePresetDays(null);
                    setStartIso(e.target.value);
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor="cat-end">종료 시각 (세계 표준시 UTC)</label>
                <input
                  id="cat-end"
                  className="input num"
                  value={endIso}
                  onChange={(e) => {
                    setActivePresetDays(null);
                    setEndIso(e.target.value);
                  }}
                />
              </div>
            </div>
          ) : null}

          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: 10,
              marginTop: 12,
              paddingTop: 10,
              borderTop: "1px solid var(--border-subtle)",
            }}
          >
            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.84rem" }}>
              <input
                type="checkbox"
                checked={allowGaps}
                onChange={(e) => setAllowGaps(e.target.checked)}
              />
              <span>중간에 빈 시간대가 있어도 그대로 저장하기</span>
            </label>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button type="button" className="btn" onClick={() => void handleQuality()}>
                데이터 이상 먼저 검사
              </button>
              <button type="button" className="btn btn-primary" onClick={() => void handleCollect()}>
                거래소 시세 저장
              </button>
            </div>
          </div>
        </div>

        <div
          className="status-banner"
          style={{ marginTop: 12, padding: "9px 12px", fontSize: "0.85rem" }}
        >
          <div>
            <strong>현재 상태:</strong>{" "}
            <span className="secondary">
              {previewQuery.data?.quality_summary_text ??
                snapshotsQuery.data?.quality_summary_text ??
                "아직 저장된 시세가 없습니다. 처음이라면 오른쪽 위 초록색 '샘플 데이터로 바로 시작'을 눌러보세요."}
            </span>
          </div>
        </div>
      </section>

      {snapshots.length === 0 ? (
        <EmptyState
          title="저장된 스냅샷이 아직 없어요"
          description="인터넷이나 거래소 설정 없이 1초 만에 연습해 보려면 아래 버튼으로 샘플 시세(480시간분)를 만들어 보세요."
          action={
            <button type="button" className="btn btn-bull" onClick={() => void handleSample()}>
              샘플 데이터로 바로 시작
            </button>
          }
        />
      ) : (
        <div className="grid-2-asymmetric">
          {/* Left: Clean Snapshot Cards */}
          <section className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">저장된 스냅샷 목록 ({snapshots.length})</h2>
                <p className="panel-subtitle">항목을 누르면 오른쪽에 가격 차트가 열리고 다른 탭에서도 이 시세를 사용합니다.</p>
              </div>
            </div>
            <div className="stack-list">
              {snapshots.map((row) => {
                const selected = row.snapshot_id === activeSnapId;
                return (
                  <button
                    key={row.snapshot_id}
                    type="button"
                    className={`list-card ${selected ? "selected" : ""}`}
                    onClick={() => void handleSelectRow(row.snapshot_id)}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <Database size={16} style={{ color: "var(--accent)", flexShrink: 0 }} aria-hidden="true" />
                      <div>
                        <div style={{ fontWeight: 700, fontSize: "0.92rem" }}>
                          {row.symbol} · {timeframeLabel(row.timeframe)}
                        </div>
                        <div className="num muted" style={{ fontSize: "0.75rem" }}>
                          가격 봉 {row.row_count}개 · 묶음 번호 {row.snapshot_id.slice(-8)}
                        </div>
                      </div>
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <span className={`pill ${row.missing_count === 0 ? "pill-bull" : "pill-warn"}`}>
                        {row.missing_count === 0 ? "빈 구간 없음" : `빈 구간 ${row.missing_count}개`}
                      </span>
                      {selected ? (
                        <span className="pill pill-accent">
                          <Check size={12} aria-hidden="true" />
                          <span>선택됨</span>
                        </span>
                      ) : null}
                    </div>
                  </button>
                );
              })}
            </div>
          </section>

          {/* Right: Visual Candle Preview + Toggleable Price Table */}
          <section className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">시세 미리보기</h2>
                <p className="panel-subtitle">
                  {previewMode === "chart"
                    ? "초록 봉은 가격이 오른 시간, 빨강 봉은 내린 시간입니다."
                    : "각 시간대의 시작가·최고가·최저가·마감가 수치(상위 20봉)입니다."}
                </p>
              </div>
              <div className="seg-group" role="group" aria-label="미리보기 보기 방식">
                <button
                  type="button"
                  className={`seg-btn ${previewMode === "chart" ? "active" : ""}`}
                  onClick={() => setPreviewMode("chart")}
                >
                  차트로 보기
                </button>
                <button
                  type="button"
                  className={`seg-btn ${previewMode === "table" ? "active" : ""}`}
                  onClick={() => setPreviewMode("table")}
                >
                  숫자 표 (상위 20봉)
                </button>
              </div>
            </div>

            {previewRows.length > 0 ? (
              previewMode === "chart" ? (
                <SnapshotCandleChart
                  candles={previewCandles}
                  title={`캔들 미리보기 (${previewCandles.length}개 봉)`}
                  height={320}
                />
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>시각 (UTC)</th>
                        <th>시작가</th>
                        <th>최고가</th>
                        <th>최저가</th>
                        <th>마감가</th>
                        <th>거래량</th>
                      </tr>
                    </thead>
                    <tbody>
                      {previewRows.slice(0, 20).map((r, idx) => (
                        <tr key={idx}>
                          <td className="num cell-nowrap">{formatUtcShort(Number(r.open_ms))}</td>
                          <td className="num cell-nowrap">{formatNum(r.open)}</td>
                          <td className="num cell-nowrap">{formatNum(r.high)}</td>
                          <td className="num cell-nowrap">{formatNum(r.low)}</td>
                          <td className="num cell-nowrap">{formatNum(r.close)}</td>
                          <td className="num cell-nowrap">{formatNum(r.volume, 0)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            ) : (
              <p className="secondary" style={{ fontSize: "0.86rem" }}>
                왼쪽에서 시세 묶음을 누르면 가격 차트와 수치가 여기에 나타납니다.
              </p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
