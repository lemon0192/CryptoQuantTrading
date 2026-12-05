import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import type { TaskRecord } from "./types";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

function invalidateForTask(queryClient: ReturnType<typeof useQueryClient>, task: TaskRecord): void {
  const kind = task.kind;
  if (kind.startsWith("catalog_")) {
    void queryClient.invalidateQueries({ queryKey: ["catalog"] });
    void queryClient.invalidateQueries({ queryKey: ["selection"] });
  } else if (kind === "backtest_run") {
    void queryClient.invalidateQueries({ queryKey: ["backtest"] });
    void queryClient.invalidateQueries({ queryKey: ["charts"] });
    void queryClient.invalidateQueries({ queryKey: ["selection"] });
    void queryClient.invalidateQueries({ queryKey: ["research"] });
  } else if (kind.startsWith("research_")) {
    void queryClient.invalidateQueries({ queryKey: ["research"] });
  } else if (kind === "paper_step") {
    void queryClient.invalidateQueries({ queryKey: ["paper"] });
  } else if (kind.startsWith("cockpit_")) {
    void queryClient.invalidateQueries({ queryKey: ["cockpit"] });
  } else if (kind.startsWith("situation_")) {
    void queryClient.invalidateQueries({ queryKey: ["situation"] });
  }
}

export function useTaskRunner() {
  const queryClient = useQueryClient();
  const handleTaskEvent = useWorkspaceStore((s) => s.handleTaskEvent);
  const setBanner = useWorkspaceStore((s) => s.setBanner);
  const setSelectedSnapshotId = useWorkspaceStore((s) => s.setSelectedSnapshotId);
  const setActiveRunId = useWorkspaceStore((s) => s.setActiveRunId);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${proto}//${window.location.host}/api/ws/tasks`;
    let closed = false;
    let timer: number | undefined;

    const connect = () => {
      if (closed) return;
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onmessage = (ev) => {
        try {
          const payload = JSON.parse(String(ev.data)) as {
            type: string;
            task?: TaskRecord;
          };
          if (payload.task) {
            handleTaskEvent(payload.task);
            if (payload.task.status === "succeeded") {
              const res = payload.task.result ?? {};
              if (typeof res.snapshot_id === "string" && res.snapshot_id) {
                setSelectedSnapshotId(res.snapshot_id);
              }
              if (typeof res.run_id === "string" && res.run_id) {
                setActiveRunId(res.run_id);
              }
              invalidateForTask(queryClient, payload.task);
            }
          }
        } catch {
          // ignore malformed event
        }
      };

      ws.onclose = () => {
        if (!closed) {
          timer = window.setTimeout(connect, 1500);
        }
      };
    };

    connect();
    return () => {
      closed = true;
      if (timer !== undefined) window.clearTimeout(timer);
      wsRef.current?.close();
    };
  }, [handleTaskEvent, queryClient, setActiveRunId, setSelectedSnapshotId]);

  const awaitTask = async (task: TaskRecord): Promise<TaskRecord> => {
    handleTaskEvent(task);
    for (let i = 0; i < 600; i += 1) {
      const cur = await api.getTask(task.task_id);
      handleTaskEvent(cur);
      if (cur.status !== "running") {
        if (cur.status === "succeeded") {
          const res = cur.result ?? {};
          if (typeof res.snapshot_id === "string" && res.snapshot_id) {
            setSelectedSnapshotId(res.snapshot_id);
          }
          if (typeof res.run_id === "string" && res.run_id) {
            setActiveRunId(res.run_id);
          }
          invalidateForTask(queryClient, cur);
        }
        return cur;
      }
      await new Promise((r) => setTimeout(r, 80));
    }
    if (task.kind === "situation_refresh") throw new Error("자료 받기 결과를 확인하지 못했어요.");
    return task;
  };

  const runTask = async (
    submit: () => Promise<{ task: TaskRecord }>,
    onRequestError?: () => void,
  ): Promise<TaskRecord | null> => {
    try {
      const { task } = await submit();
      return await awaitTask(task);
    } catch (err) {
      if (onRequestError) {
        onRequestError();
        return null;
      }
      const e = err as { message?: string; detail?: string };
      setBanner({
        kind: "error",
        message: e.message ?? "작업을 시작할 수 없어요",
        detail: e.detail ?? "",
      });
      return null;
    }
  };

  const cancelActive = async (taskId: string) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "cancel", task_id: taskId }));
    }
    await api.cancelTask(taskId);
  };

  return { runTask, cancelActive };
}
