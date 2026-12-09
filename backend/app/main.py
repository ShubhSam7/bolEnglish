"""FastAPI server: audio in -> transcript + feedback + reply out.

Run from the project root:
    uvicorn backend.app.main:app --reload
Then open http://localhost:8000
"""
import os
import tempfile
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import asr, llm, tutor

app = FastAPI(title="BolEnglish")

# In-memory conversation store: {session_id: [{"role", "content"}, ...]}.
# Fine for a prototype; move to Postgres/Redis in Phase 6.
SESSIONS: dict[str, list[dict]] = {}
MAX_HISTORY_TURNS = 10


class TextIn(BaseModel):
    text: str
    session_id: str | None = None
    scenario: str = "free_talk"


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/scenarios")
def scenarios():
    return tutor.SCENARIOS


@app.post("/api/talk")
def talk(audio: UploadFile = File(...), session_id: str | None = Form(None),
         scenario: str = Form("free_talk")):
    """Voice turn. Plain `def` so FastAPI runs it in a thread pool (Whisper is blocking)."""
    suffix = Path(audio.filename or "a.webm").suffix or ".webm"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
        f.write(audio.file.read())
        path = f.name
    try:
        t0 = time.perf_counter()
        asr_result = asr.transcribe(path)
        asr_ms = round((time.perf_counter() - t0) * 1000)
    finally:
        os.unlink(path)

    if not asr_result["text"]:
        raise HTTPException(422, "Couldn't hear anything - try speaking a bit louder.")
    out = _tutor_turn(asr_result["text"], session_id, scenario)
    out["fluency"] = asr_result["fluency"]
    out["timings_ms"]["asr"] = asr_ms
    return out


@app.post("/api/text")
def text_turn(body: TextIn):
    """Typed turn - also the 'Kaise bolun?' mode: type Hinglish, get English."""
    return _tutor_turn(body.text, body.session_id, body.scenario)


def _tutor_turn(user_text: str, session_id: str | None, scenario: str) -> dict:
    session_id = session_id or uuid.uuid4().hex
    history = SESSIONS.setdefault(session_id, [])
    t0 = time.perf_counter()
    try:
        fb = tutor.get_feedback(history, user_text, scenario)
    except llm.LLMError as e:
        raise HTTPException(e.status, str(e)) from e
    llm_ms = round((time.perf_counter() - t0) * 1000)

    # Keep history as plain text so it stays model-agnostic (easy to swap in your own model).
    history += [{"role": "user", "content": user_text},
                {"role": "assistant", "content": fb.reply}]
    del history[:-2 * MAX_HISTORY_TURNS]

    return {"session_id": session_id, "transcript": user_text,
            "feedback": fb.model_dump(), "timings_ms": {"llm": llm_ms}}


# Serve the web UI at "/" (mounted last so /api routes win).
app.mount("/", StaticFiles(directory=Path(__file__).resolve().parents[2] / "web", html=True),
          name="web")
