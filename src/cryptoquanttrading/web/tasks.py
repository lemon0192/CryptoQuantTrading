"""Background task registry with progress fan-out for WebSocket clients (wraps ui.workers)."""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from cryptoquanttrading.ui.workers import (
    BackgroundTaskRunner,
    WorkerProgress,
    WorkerResult,
    WorkerStatus,
    WorkerTaskFn,
)
from cryptoquanttrading.web.errors import ApiError, korean_detail

TaskEvent = dict[str, object]
TaskListener = Callable[[TaskEvent], None]
SuccessHandler = Callable[[Any], dict[str, object] | None]

_MAX_RECORDS = 50


@dataclass(slots=True)
class TaskRecord:
    task_id: str
    label: str
    kind: str
    status: str = "running"
    percent: int = 0
    message: str = ""
    error: dict[str, object] | None = None
    result: dict[str, object] | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    done: threading.Event = field(default_factory=threading.Event)

    def as_dict(self) -> dict[str, object]:
        return {
            "task_id": self.task_id,
            "label": self.label,
            "kind": self.kind,
            "status": self.status,
            "percent": self.percent,
            "message": self.message,
            "error": self.error,
            "result": self.result,
            "created_at": self.created_at,
        }


class TaskManager:
    """Runs heavy work off the request thread; records status and broadcasts events."""

    def __init__(self, runner: BackgroundTaskRunner | None = None) -> None:
        self._runner = runner if runner is not None else BackgroundTaskRunner(max_workers=2)
        self._lock = threading.RLock()
        self._records: OrderedDict[str, TaskRecord] = OrderedDict()
        self._listeners: set[TaskListener] = set()
        self._closed = False

    # ---- listeners ----
    def subscribe(self, listener: TaskListener) -> Callable[[], None]:
        with self._lock:
            self._listeners.add(listener)

        def _unsubscribe() -> None:
            with self._lock:
                self._listeners.discard(listener)

        return _unsubscribe

    def _publish(self, event_type: str, record: TaskRecord) -> None:
        event: TaskEvent = {"type": event_type, "task": record.as_dict()}
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(event)
            except Exception:  # noqa: BLE001 - a broken socket must not stop other clients
                continue

    # ---- lifecycle ----
    def submit(
        self,
        label: str,
        kind: str,
        fn: WorkerTaskFn,
        *,
        on_success: SuccessHandler | None = None,
    ) -> TaskRecord:
        if self._closed:
            raise ApiError(503, "작업을 시작할 수 없어요", "프로그램이 종료되는 중이에요.", False)
        holder: dict[str, TaskRecord] = {}
        ready = threading.Event()

        def _progress(progress: WorkerProgress) -> None:
            ready.wait(timeout=5)
            record = holder.get("record")
            if record is None or record.done.is_set():
                return
            record.percent = progress.percent
            record.message = progress.message or f"{progress.completed}/{progress.total}"
            self._publish("progress", record)

        def _done(result: WorkerResult) -> None:
            ready.wait(timeout=5)
            record = holder.get("record")
            if record is None:
                return
            self._finish(record, result, on_success)

        task_id = self._runner.submit(label, fn, on_progress=_progress, on_done=_done)
        record = TaskRecord(task_id=task_id, label=label, kind=kind)
        with self._lock:
            self._records[task_id] = record
            while len(self._records) > _MAX_RECORDS:
                self._records.popitem(last=False)
        holder["record"] = record
        ready.set()
        self._publish("started", record)
        return record

    def _finish(
        self,
        record: TaskRecord,
        result: WorkerResult,
        on_success: SuccessHandler | None,
    ) -> None:
        if record.done.is_set():
            return
        if result.status is WorkerStatus.SUCCEEDED:
            try:
                record.result = on_success(result.value) if on_success is not None else None
                record.status = "succeeded"
                record.percent = 100
                record.message = f"{record.label} 완료"
            except ApiError as exc:
                record.status = "failed"
                record.error = exc.payload()
            except Exception as exc:  # noqa: BLE001 - surface as failed task, never crash
                record.status = "failed"
                record.error = {
                    "message": f"{record.label} 실패",
                    "detail": korean_detail(str(exc)),
                    "recoverable": True,
                    "code": type(exc).__name__.upper(),
                }
        elif result.status is WorkerStatus.CANCELLED:
            record.status = "cancelled"
            record.message = f"{record.label} 취소됨"
        else:
            record.status = "failed"
            record.error = {
                "message": f"{record.label} 실패",
                "detail": korean_detail(result.error_message or result.error_code or ""),
                "recoverable": True,
                "code": result.error_code or "FAILED",
            }
        record.done.set()
        self._publish("finished", record)

    def get(self, task_id: str) -> TaskRecord:
        with self._lock:
            record = self._records.get(task_id)
        if record is None:
            raise ApiError(404, "작업을 찾을 수 없어요", "이미 정리되었거나 잘못된 작업 번호예요.")
        return record

    def list(self) -> list[TaskRecord]:
        with self._lock:
            return list(reversed(self._records.values()))

    def cancel(self, task_id: str) -> TaskRecord:
        record = self.get(task_id)
        if record.done.is_set():
            return record
        self._runner.cancel(task_id)
        try:
            # A task cancelled before it started never calls on_done; finish it here.
            pending = self._runner.wait(task_id, timeout=0)
        except Exception:  # noqa: BLE001 - still running; cooperative cancel will finish it
            return record
        if pending.status is WorkerStatus.CANCELLED:
            self._finish(record, pending, None)
        return record

    def wait(self, task_id: str, timeout: float = 30.0) -> TaskRecord:
        record = self.get(task_id)
        record.done.wait(timeout=timeout)
        return record

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._runner.shutdown(wait=True, cancel_running=True)
