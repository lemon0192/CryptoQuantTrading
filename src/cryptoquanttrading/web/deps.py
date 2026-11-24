"""FastAPI dependency helpers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from cryptoquanttrading.web.state import WebSession


def get_session(request: Request) -> WebSession:
    """Return the active WebSession attached to FastAPI app state."""
    return request.app.state.session


SessionDep = Annotated[WebSession, Depends(get_session)]
