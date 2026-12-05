import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import type { TaskRecord } from "../api/types";
import "../styles/refresh-status.css";

export type RefreshRequest = "starting" | "start-failed" | "tracking-failed" | null;

export const REFRESH_PANEL_ID = "refresh-status-panel";

function statusCopy(task: TaskRecord | null, request: RefreshRequest) {
  if (request === "starting") return { tone: "working", title: "자료 받기를 시작하고 있어요…", detail: "잠시만 기다려 주세요." };
  if (request === "start-failed") return { tone: "caution", title: "자료 받기를 시작하지 못했어요.", detail: "‘새 자료 받기’를 눌러 다시 시도해 주세요." };
  if (task?.status === "succeeded") {
    const warnings = task.result?.feed_warnings;
    if (Array.isArray(warnings) && warnings.length > 0) return { tone: "caution", title: "확인이 필요한 출처가 있어요.", detail: "일부 자료는 이전 자료나 예비 출처를 사용했을 수 있어요. ‘시세 상태 보기’에서 확인해 주세요." };
    return { tone: "done", title: "새 자료를 반영했어요.", detail: "관제 화면에서 결과를 확인할 수 있어요." };
  }
  if (task?.status === "failed") return { tone: "caution", title: "새 자료를 받지 못했어요.", detail: "잠시 후 ‘새 자료 받기’를 눌러 다시 시도해 주세요." };
  if (task?.status === "cancelled") return { tone: "idle", title: "자료 받기를 중단했어요.", detail: "필요하면 ‘새 자료 받기’로 다시 시작해 주세요." };
  if (request === "tracking-failed") return { tone: "caution", title: "진행 상태를 확인하지 못했어요.", detail: "자료 받기는 계속될 수 있어요." };
  return { tone: "working", title: "새 자료를 받고 있어요…", detail: "시세와 뉴스를 받아 분석하는 중이에요." };
}

export function RefreshStatusPanel({ task, request, onClose, onCancel, onRetryStatus }: {
  task: TaskRecord | null;
  request: RefreshRequest;
  onClose: () => void;
  onCancel: (taskId: string) => Promise<unknown>;
  onRetryStatus: () => void;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const [cancelState, setCancelState] = useState<{ taskId: string; status: "requested" | "failed" } | null>(null);
  const copy = statusCopy(task, request);
  const running = task?.status === "running" && request !== "starting" && request !== "start-failed";
  const cancelForCurrentTask = cancelState?.taskId === task?.task_id ? cancelState?.status : null;

  useEffect(() => { closeRef.current?.focus({ preventScroll: true }); }, []);

  return (
    <section id={REFRESH_PANEL_ID} className="refresh-popover" data-tone={copy.tone} aria-labelledby="refresh-popover-title">
      <header>
        <h2 id="refresh-popover-title">자료 받기 상태</h2>
        <button ref={closeRef} type="button" className="btn" aria-label="진행 상태 닫기" onClick={onClose}><X size={17} aria-hidden="true" /></button>
      </header>
      <div className="refresh-message" role="status">
        <strong>{copy.title}</strong>
        <p>{copy.detail}</p>
      </div>
      {running && <div className="refresh-progress">
        <progress max={100} value={task.percent} aria-label="자료 받기 진행률" />
        <span>{task.percent}%</span>
      </div>}
      {running && <footer>
        <p role="status">{cancelForCurrentTask === "failed" ? "중단을 요청하지 못했어요. 다시 시도해 주세요." : cancelForCurrentTask === "requested" ? "중단을 요청했어요." : "이 창을 닫아도 계속 받아요."}</p>
        {request === "tracking-failed" && <button type="button" className="btn" onClick={onRetryStatus}>상태 다시 확인</button>}
        <button type="button" className="btn" disabled={cancelForCurrentTask === "requested"} onClick={() => {
          setCancelState({ taskId: task.task_id, status: "requested" });
          void onCancel(task.task_id).catch(() => setCancelState({ taskId: task.task_id, status: "failed" }));
        }}>자료 받기 중단</button>
      </footer>}
    </section>
  );
}
