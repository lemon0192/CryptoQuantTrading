"""Non-blocking background worker runner with cooperative cancellation (P8-A)."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from cryptoquanttrading.errors import CQTError, ValidationError


class WorkerStatus(StrEnum):
    """Execution lifecycle state for background compute tasks."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskCancelledError(Exception):
    """Raised inside a cooperative worker callback when cancellation is requested."""


class CancellationToken:
    """Thread-safe cooperative cancellation handle shared between UI and workers."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise TaskCancelledError("operation cancelled by user")


@dataclass(frozen=True, slots=True)
class WorkerProgress:
    """Throttled progress snapshot pushed by worker threads without blocking UI."""

    task_id: str
    label: str
    completed: int
    total: int
    message: str = ""

    @property
    def percent(self) -> int:
        if self.total <= 0:
            return 0
        raw = round((self.completed / self.total) * 100)
        return max(0, min(100, raw))


@dataclass(frozen=True, slots=True)
class WorkerResult:
    """Terminal summary emitted when a background task finishes cleanly."""

    task_id: str
    label: str
    status: WorkerStatus
    value: Any = None
    error_code: str | None = None
    error_message: str | None = None


ProgressCallback = Callable[[WorkerProgress], None]
DoneCallback = Callable[[WorkerResult], None]
WorkerTaskFn = Callable[[CancellationToken, Callable[[int, int, str], None]], Any]


class BackgroundTaskRunner:
    """Isolated ThreadPoolExecutor ensuring GUI rendering thread never stalls."""

    def __init__(self, *, max_workers: int = 2) -> None:
        if max_workers < 1:
            raise ValidationError("max_workers must be >= 1")
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="cqt-ui-worker",
        )
        self._lock = threading.Lock()
        self._tasks: dict[str, tuple[Future[WorkerResult], CancellationToken, str]] = {}
        self._closed = False

    @property
    def active_count(self) -> int:
        with self._lock:
            return sum(1 for fut, _, _ in self._tasks.values() if not fut.done())

    @property
    def active_task_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(tid for tid, (fut, _, _) in self._tasks.items() if not fut.done())

    def submit(
        self,
        label: str,
        fn: WorkerTaskFn,
        *,
        on_progress: ProgressCallback | None = None,
        on_done: DoneCallback | None = None,
    ) -> str:
        """Schedule `fn(token, report_progress)` on the worker pool and return `task_id`."""
        if not isinstance(label, str) or not label.strip():
            raise ValidationError("worker task label must be non-empty")
        with self._lock:
            if self._closed:
                raise ValidationError("BackgroundTaskRunner is already shut down")
            task_id = uuid.uuid4().hex[:12]
            token = CancellationToken()

            def _report(completed: int, total: int, message: str = "") -> None:
                token.raise_if_cancelled()
                if on_progress is not None:
                    on_progress(
                        WorkerProgress(
                            task_id=task_id,
                            label=label,
                            completed=completed,
                            total=total,
                            message=message,
                        )
                    )

            def _execute() -> WorkerResult:
                try:
                    token.raise_if_cancelled()
                    value = fn(token, _report)
                    token.raise_if_cancelled()
                    result = WorkerResult(
                        task_id=task_id,
                        label=label,
                        status=WorkerStatus.SUCCEEDED,
                        value=value,
                    )
                except TaskCancelledError as exc:
                    result = WorkerResult(
                        task_id=task_id,
                        label=label,
                        status=WorkerStatus.CANCELLED,
                        error_code="CANCELLED",
                        error_message=str(exc),
                    )
                except CQTError as exc:
                    result = WorkerResult(
                        task_id=task_id,
                        label=label,
                        status=WorkerStatus.FAILED,
                        error_code=exc.code,
                        error_message=str(exc),
                    )
                except Exception as exc:  # noqa: BLE001 — never crash worker thread silently
                    result = WorkerResult(
                        task_id=task_id,
                        label=label,
                        status=WorkerStatus.FAILED,
                        error_code=type(exc).__name__.upper(),
                        error_message=str(exc),
                    )
                if on_done is not None:
                    on_done(result)
                return result

            future = self._executor.submit(_execute)
            self._tasks[task_id] = (future, token, label)
            return task_id

    def cancel(self, task_id: str) -> bool:
        """Request cooperative cancellation for a running/queued task."""
        with self._lock:
            entry = self._tasks.get(task_id)
        if entry is None:
            return False
        future, token, _ = entry
        token.cancel()
        future.cancel()
        return True

    def cancel_all(self) -> int:
        """Cancel all running/pending tasks cleanly and return count signaled."""
        with self._lock:
            items = list(self._tasks.values())
        count = 0
        for future, token, _ in items:
            if not future.done():
                token.cancel()
                future.cancel()
                count += 1
        return count

    def wait(self, task_id: str, timeout: float | None = 5.0) -> WorkerResult:
        """Block until `task_id` completes (used in tests and clean teardown)."""
        with self._lock:
            entry = self._tasks.get(task_id)
        if entry is None:
            raise ValidationError(f"unknown worker task_id '{task_id}'")
        future, _, label = entry
        if future.cancelled():
            return WorkerResult(
                task_id=task_id,
                label=label,
                status=WorkerStatus.CANCELLED,
                error_code="CANCELLED",
                error_message="cancelled before start",
            )
        return future.result(timeout=timeout)

    def shutdown(self, *, wait: bool = True, cancel_running: bool = True) -> None:
        """Cancel active tasks and cleanly drain worker threads before closing stores."""
        if cancel_running:
            self.cancel_all()
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._executor.shutdown(wait=wait, cancel_futures=True)
