"""FastAPI server (API only): voice call signalling, text / hold-to-talk turns, scenarios.

Run from the project root, next to the Next.js frontend:
    uvicorn backend.app.main:app --reload        # http://localhost:8000/api/...
    cd frontend && npm run dev                    # http://localhost:3000 (proxies /api to :8000)
"""
import asyncio
import os
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger
from pydantic import BaseModel

from backend.call import server as call_server

from . import asr, config, db, llm, services, store, tutor


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"services: {services.describe()}")     # what this server will use, visible in deploy logs
    yield
    await call_server.shutdown()      # close any open WebRTC calls
    await asyncio.to_thread(db.close_pool)


app = FastAPI(title="BolEnglish", lifespan=lifespan)
app.include_router(call_server.router)   # /api/offer: real-time voice call (frontend/, route "/")
# Next.js proxies /api (dev and Vercel), so CORS is only needed when a browser calls this API directly:
# the local dev server, plus any deployed origins in ALLOWED_ORIGINS.
app.add_middleware(CORSMiddleware,
                   allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", *config.ALLOWED_ORIGINS],
                   allow_methods=["*"], allow_headers=["*"], allow_credentials=True)

@app.middleware("http")
async def timing(request: Request, call_next):
    """One log line per API request with its duration, so slow endpoints show up in the deploy logs (R16)."""
    t0 = time.perf_counter()
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/") and path != "/api/health":
        logger.info(f"{request.method} {path} {response.status_code} {(time.perf_counter() - t0) * 1000:.0f} ms")
    return response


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


@app.get("/api/progress")
async def progress(request: Request, tz: str | None = None):
    """The signed-in learner's last 30 days: recurring mistakes with trends, per-call numbers, streak and
    today's minutes (days counted in `tz`, the browser's IANA time zone), recent calls with scores."""
    user = await call_server.signed_in_user(request)
    return {"user": {"name": user["name"], "email": user["email"]},
            **await asyncio.to_thread(store.progress, user["id"], tz=tz)}


@app.get("/api/profile")
async def get_profile(request: Request):
    """Onboarding choices: topics, level, daily goal; onboarded_at is null until the first save."""
    user = await call_server.signed_in_user(request)
    return await asyncio.to_thread(store.get_profile, user["id"])


@app.put("/api/profile")
async def put_profile(request: Request):
    user = await call_server.signed_in_user(request)
    body = await request.json()
    try:
        profile = store.clean_profile(body if isinstance(body, dict) else {})
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return await asyncio.to_thread(store.save_profile, user["id"], profile)


@app.get("/api/calls/{call_id}/report")
async def call_report(call_id: str, request: Request):
    """Post-call scorecard for one of the learner's own calls (404 for anyone else's)."""
    user = await call_server.signed_in_user(request)
    report = await asyncio.to_thread(store.call_report, user["id"], call_id)
    if report is None:
        raise HTTPException(404, "That call isn't in your last 30 days.")
    return report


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
