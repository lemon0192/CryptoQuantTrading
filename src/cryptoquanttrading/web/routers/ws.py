"""WebSocket endpoint streaming background task progress and accepting cancel commands."""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from cryptoquanttrading.web.state import WebSession

router = APIRouter(tags=["ws"])


@router.websocket("/api/ws/tasks")
async def tasks_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    session: WebSession = websocket.app.state.session
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict[str, object]] = asyncio.Queue(maxsize=256)

    def _on_event(event: dict[str, object]) -> None:
        def _put() -> None:
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            queue.put_nowait(event)

        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(_put)

    unsubscribe = session.tasks.subscribe(_on_event)

    async def _sender() -> None:
        # Push initial snapshot of active/recent tasks on connect.
        await websocket.send_json(
            {"type": "snapshot", "tasks": [t.as_dict() for t in session.tasks.list()]}
        )
        while True:
            event = await queue.get()
            await websocket.send_json(event)

    async def _receiver() -> None:
        while True:
            msg = await websocket.receive_json()
            if isinstance(msg, dict) and msg.get("type") == "cancel":
                tid = str(msg.get("task_id", "")).strip()
                if tid:
                    with contextlib.suppress(Exception):
                        session.tasks.cancel(tid)

    sender_task = asyncio.create_task(_sender())
    receiver_task = asyncio.create_task(_receiver())
    try:
        done, pending = await asyncio.wait(
            {sender_task, receiver_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for p in pending:
            p.cancel()
        for d in done:
            with contextlib.suppress(WebSocketDisconnect, asyncio.CancelledError):
                d.result()
    except WebSocketDisconnect:
        pass
    finally:
        unsubscribe()
        sender_task.cancel()
        receiver_task.cancel()
