"""Read-only external sources and local theme-desk records."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.errors import ApiError
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/situation/themes", tags=["situation-themes"])
Region = Literal["all", "kr", "us"]
Period = Literal["1d", "1w", "1m", "3m", "6m", "1y", "3y", "5y"]


class ThemeInput(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    symbols: list[str] = Field(min_length=1, max_length=18)
    hidden: bool = False


class NoteInput(BaseModel):
    text: str = Field(min_length=1, max_length=800)
    date: date
    url: str = Field(default="", max_length=500)


@router.get("")
def board(session: SessionDep, region: Region = "all", period: Period = "1w") -> dict:
    session.theme_desk.start()
    return session.theme_desk.board(region, period)


@router.get("/summary")
def summary(session: SessionDep) -> dict:
    session.theme_desk.start()
    return session.theme_desk.summary()


@router.post("/refresh", status_code=202)
def refresh(session: SessionDep) -> dict:
    session.theme_desk.start(force=True)
    return {"started": session.theme_desk.live}


@router.get("/archive")
def archive(session: SessionDep, at: str = Query(min_length=10, max_length=40)) -> dict:
    saved = session.theme_desk.store.archive(at)
    if saved is None:
        raise ApiError(404, "보관된 관측을 찾지 못했어요.", "다른 관측 시각을 선택해 주세요.", True)
    return saved


@router.get("/search")
def search(session: SessionDep, q: str = Query(min_length=1, max_length=50)) -> dict:
    return session.theme_desk.search(q)


@router.post("/custom", status_code=201)
def create_theme(session: SessionDep, body: ThemeInput) -> dict:
    return safe_call(lambda: session.theme_desk.save_custom(None, **body.model_dump()), "테마를 저장하지 못했어요.")


@router.put("/custom/{theme_id}")
def edit_theme(session: SessionDep, theme_id: str, body: ThemeInput) -> dict:
    return safe_call(lambda: session.theme_desk.save_custom(theme_id, **body.model_dump()), "테마를 저장하지 못했어요.")


@router.get("/{theme_id}/notes")
def notes(session: SessionDep, theme_id: str) -> dict:
    return {"items": session.theme_desk.store.notes(theme_id)}


@router.post("/{theme_id}/notes", status_code=201)
def create_note(session: SessionDep, theme_id: str, body: NoteInput) -> dict:
    return safe_call(lambda: session.theme_desk.note(theme_id, body.text, body.date, body.url), "메모를 저장하지 못했어요.")
