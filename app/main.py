"""A tiny notes API. The AI pipeline adds features to this app from Jira tickets."""

from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import dividends, portfolio

app = FastAPI(title="AI Pipeline Sandbox")
app.include_router(portfolio.router)
app.include_router(portfolio.holdings_router)
app.include_router(portfolio.prices_router)
app.include_router(dividends.router)

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


class HealthStatus(BaseModel):
    status: str


@app.get("/health")
def health() -> HealthStatus:
    """Liveness check for monitoring. Deliberately does not touch the database."""
    return HealthStatus(status="ok")


class NoteIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = ""


class Note(NoteIn):
    id: int


_notes: dict[int, Note] = {}
_next_id = 1


def reset_store() -> None:
    """Clear all notes. Used by tests."""
    global _next_id
    _notes.clear()
    _next_id = 1


@app.get("/notes")
def list_notes() -> list[Note]:
    return list(_notes.values())


@app.post("/notes", status_code=status.HTTP_201_CREATED)
def create_note(note: NoteIn) -> Note:
    global _next_id
    created = Note(id=_next_id, **note.model_dump())
    _notes[created.id] = created
    _next_id += 1
    return created


@app.get("/notes/{note_id}")
def get_note(note_id: int) -> Note:
    if note_id not in _notes:
        raise HTTPException(status_code=404, detail="Note not found")
    return _notes[note_id]


@app.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int) -> None:
    if _notes.pop(note_id, None) is None:
        raise HTTPException(status_code=404, detail="Note not found")
