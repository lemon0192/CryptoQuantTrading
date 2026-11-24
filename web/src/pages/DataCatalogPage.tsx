import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useTaskRunner } from "../api/ws";
import { EmptyState } from "../components/EmptyState";
import { NextStepButton } from "../components/NextStepButton";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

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

  const snapshotsQuery = useQuery({
    queryKey: ["catalog", "snapshots"],
    queryFn: api.getSnapshots,
  });

  const activeSnapId = selectedSnapshotId || snapshotsQuery.data?.selected_snapshot_id || "";

  const previewQuery = useQuery({
    queryKey: ["catalog", "preview", activeSnapId],
    queryFn: () => api.previewSnapshot(activeSnapId, 20),
    enabled: Boolean(activeSnapId),
  });

  const snapshots = snapshotsQuery.data?.snapshots ?? [];

  const applyPreset = async (days: number) => {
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

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <h1 className="panel-title">① 데이터 카탈로그 · 시세 스냅샷</h1>
            <p className="panel-subtitle">
              거래소 공개 현물 시세를 조회하고 결측 여부를 점검해 불변 스냅샷으로 저장합니다.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-bull" onClick={() => void handleSample()}>
              샘플 데이터로 바로 시작
            </button>
            <NextStepButton
              targetTabIndex={1}
              label="다음 단계: ② 전략 백테스트"
              snapshotId={activeSnapId}
            />
          </div>
        </div>

        <div className="grid-3">
          <div className="field">
            <label htmlFor="cat-symbol">종목 심볼</label>
            <input
              id="cat-symbol"
              className="input num"
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="cat-tf">시간봉</label>
            <select
              id="cat-tf"
              className="select"
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
            >
              <option value="1m">1분봉 (1m)</option>
              <option value="5m">5분봉 (5m)</option>
              <option value="15m">15분봉 (15m)</option>
              <option value="1h">1시간봉 (1h)</option>
              <option value="4h">4시간봉 (4h)</option>
              <option value="1d">일봉 (1d)</option>
            </select>
          </div>
          <div className="field">
            <label>빠른 기간 선택 (UTC)</label>
            <div style={{ display: "flex", gap: 6 }}>
              {[1, 7, 30].map((d) => (
                <button
                  key={d}
                  type="button"
                  className="btn"
                  onClick={() => void applyPreset(d)}
                >
                  최근 {d}일
                </button>
              ))}
            </div>
          </div>
          <div className="field">
            <label htmlFor="cat-start">시작 시각 (UTC)</label>
            <input
              id="cat-start"
              className="input num"
              value={startIso}
              onChange={(e) => setStartIso(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="cat-end">종료 시각 (UTC)</label>
            <input
              id="cat-end"
              className="input num"
              value={endIso}
              onChange={(e) => setEndIso(e.target.value)}
            />
          </div>
          <div className="field" style={{ justifyContent: "flex-end" }}>
            <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <input
                type="checkbox"
                checked={allowGaps}
                onChange={(e) => setAllowGaps(e.target.checked)}
              />
              <span>결측 봉이 있어도 스냅샷 생성 허용</span>
            </label>
            <div style={{ display: "flex", gap: 8, marginTop: 4 }}>
              <button type="button" className="btn" onClick={() => void handleQuality()}>
                시세 품질 점검
              </button>
              <button type="button" className="btn btn-primary" onClick={() => void handleCollect()}>
                거래소 시세 조회 · 스냅샷 생성
              </button>
            </div>
          </div>
        </div>

        <div
          style={{
            marginTop: 12,
            padding: "8px 12px",
            background: "var(--bg-surface)",
            border: "1px solid var(--border-subtle)",
            borderRadius: "var(--radius-sm)",
            fontSize: "0.86rem",
          }}
        >
          <strong>품질 요약:</strong>{" "}
          <span>
            {previewQuery.data?.quality_summary_text ??
              snapshotsQuery.data?.quality_summary_text ??
              "아직 조회된 스냅샷이 없습니다."}
          </span>
        </div>
      </section>

      {snapshots.length === 0 ? (
        <EmptyState
          title="저장된 스냅샷이 아직 없어요"
          description="네트워크 없이 즉시 테스트해 보려면 아래 버튼으로 오프라인 샘플 시세(SAMPLEUSDT · 480봉)를 만들어 보세요."
          action={
            <button type="button" className="btn btn-bull" onClick={() => void handleSample()}>
              샘플 데이터로 바로 시작
            </button>
          }
        />
      ) : (
        <div className="grid-2">
          <section className="panel">
            <div className="panel-header">
              <h2 className="panel-title">저장된 스냅샷 목록 ({snapshots.length})</h2>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>스냅샷 ID</th>
                    <th>종목</th>
                    <th>봉</th>
                    <th>봉 수</th>
                    <th>결측</th>
                    <th>해시</th>
                  </tr>
                </thead>
                <tbody>
                  {snapshots.map((row) => {
                    const selected = row.snapshot_id === activeSnapId;
                    return (
                      <tr
                        key={row.snapshot_id}
                        style={selected ? { background: "var(--accent-bg)" } : undefined}
                        onClick={() => void handleSelectRow(row.snapshot_id)}
                      >
                        <td className="num">
                          <button
                            type="button"
                            className="btn"
                            style={{ padding: "2px 8px", fontSize: "0.8rem" }}
                            onClick={() => void handleSelectRow(row.snapshot_id)}
                          >
                            {selected ? "선택됨 · " : ""}
                            {row.snapshot_id}
                          </button>
                        </td>
                        <td className="num">{row.symbol}</td>
                        <td className="num">{row.timeframe}</td>
                        <td className="num">{row.row_count}</td>
                        <td className="num">{row.missing_count}</td>
                        <td className="num">{row.short_hash}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel">
            <div className="panel-header">
              <h2 className="panel-title">스냅샷 캔들 미리보기 (상위 20봉)</h2>
            </div>
            {previewQuery.data?.rows?.length ? (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>시각 (UTC)</th>
                      <th>시가</th>
                      <th>고가</th>
                      <th>저가</th>
                      <th>종가</th>
                      <th>거래량</th>
                    </tr>
                  </thead>
                  <tbody>
                    {previewQuery.data.rows.map((r, idx) => (
                      <tr key={idx}>
                        <td className="num">
                          {new Date(Number(r.open_ms)).toISOString().slice(0, 16)}
                        </td>
                        <td className="num">{String(r.open)}</td>
                        <td className="num">{String(r.high)}</td>
                        <td className="num">{String(r.low)}</td>
                        <td className="num">{String(r.close)}</td>
                        <td className="num">{String(r.volume)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p style={{ color: "var(--text-secondary)", fontSize: "0.88rem" }}>
                목록에서 스냅샷을 선택하면 캔들 데이터를 미리 볼 수 있어요.
              </p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
