"""Settings read from environment variables (or a .env file)."""
import os
from pathlib import Path

# Load .env if present (tiny loader so we don't need python-dotenv).
_env = Path(__file__).resolve().parents[2] / ".env"
if _env.exists():
    for line in _env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()   # allow "export KEY=value"
            v = v.split(" #")[0].strip().strip('"').strip("'")
            os.environ.setdefault(k, v)

# Whisper size: tiny | base | small | medium | large-v3. "small" runs OK on a laptop CPU.
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")
# Later, point this at your fine-tuned model folder (CTranslate2 format) instead.
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")  # "cuda" if you have a GPU
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
# "en" keeps Hinglish in Roman script ("mujhe kal leave chahiye"). Empty = auto-detect.
ASR_LANGUAGE = os.getenv("ASR_LANGUAGE", "en") or None

# ---- Speech-to-text for feedback (the slow loop and /api/talk), see asr.py ----
# auto = ElevenLabs Scribe when ELEVENLABS_API_KEY is set, else local Whisper; or force scribe / whisper.
FEEDBACK_STT = os.getenv("FEEDBACK_STT", "auto").lower()
# When Scribe fails for a turn, try local Whisper for that turn. Off by default: the deployed image ships no
# Whisper model (a first fallback would download ~460 MB mid-call), and feedback should stay on ElevenLabs.
WHISPER_FALLBACK = os.getenv("WHISPER_FALLBACK", "").lower() in ("1", "true", "yes")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
# scribe_v3: accepted and verbatim ("Since three months…" kept) in R12; scribe_v2 also works.
ELEVENLABS_STT_MODEL = os.getenv("ELEVENLABS_STT_MODEL", "scribe_v3")
SCRIBE_TIMEOUT_SECS = float(os.getenv("SCRIBE_TIMEOUT_SECS", "15"))

# ---- Real-time call (backend/call/) ----
# The call's live speech-to-text and voice: "elevenlabs" or "sarvam"; auto = ElevenLabs when its key is set.
CALL_STT = os.getenv("CALL_STT", "auto").lower()
CALL_TTS = os.getenv("CALL_TTS", "auto").lower()
ELEVENLABS_REALTIME_MODEL = os.getenv("ELEVENLABS_REALTIME_MODEL", "scribe_v2_realtime")
# Flash v2.5: ElevenLabs' lowest-latency voice model. The voice itself comes from the chosen tutor (tutors.py).
ELEVENLABS_TTS_MODEL = os.getenv("ELEVENLABS_TTS_MODEL", "eleven_flash_v2_5")
ELEVENLABS_TTS_SPEED = float(os.getenv("ELEVENLABS_TTS_SPEED", "0.95"))   # a touch slower for learners
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "")
# Sarvam realtime STT: "verbatim" keeps fillers and learner mistakes; "transcribe" tidies them.
SARVAM_STT_MODE = os.getenv("SARVAM_STT_MODE", "verbatim")
SARVAM_TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
SARVAM_TTS_VOICE = os.getenv("SARVAM_TTS_VOICE", "priya")
SARVAM_TTS_PACE = float(os.getenv("SARVAM_TTS_PACE", "0.95"))
# Longest silence before the learner's turn is ended even if the smart-turn model thinks they
# are mid-sentence. Learners pause to think, so this is longer than for native speakers.
TURN_STOP_SECS = float(os.getenv("TURN_STOP_SECS", "3.0"))
# Silence before voice detection calls the speech stopped and asks the smart-turn model.
VAD_STOP_SECS = float(os.getenv("VAD_STOP_SECS", "0.4"))
# Save each learner turn as WAV under data/calls/ (only with the learner's consent).
KEEP_CALL_AUDIO = os.getenv("KEEP_CALL_AUDIO", "").lower() in ("1", "true", "yes")
# Gemini 3 thinking for the call's reply model: lower = faster first word. "minimal" suits the default
# Flash-Lite (R12: no thinking tokens, no leaked reasoning in 15 runs). Some models reject it
# (e.g. gemini-3.8-flash): set "low" if you change GEMINI_CALL_MODEL to one of those.
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "minimal")
# Reply model for the call (fast loop). Flash-Lite: lowest latency, and often up when Flash is
# overloaded. Feedback (slow loop) keeps GEMINI_MODEL with GEMINI_FALLBACK_MODEL on 503.
GEMINI_CALL_MODEL = os.getenv("GEMINI_CALL_MODEL", "gemini-3.5-flash-lite")

# Extra browser origins allowed to call this API directly (CORS), comma-separated, e.g. the deployed Vercel app.
# Normally not needed: Next.js proxies /api on its own domain (next.config.ts rewrites).
ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]

# ---- WebRTC ICE servers (served by GET /api/ice, also used by the server's side of the call) ----
# STUN finds a public address; enough on home Wi-Fi. TURN relays the audio when a direct path is blocked,
# which is common on Indian mobile data and carrier NATs: set it when hosting for real users (docs/DEPLOY.md).
STUN_URLS = os.getenv("STUN_URLS", "stun:stun.l.google.com:19302")
TURN_URL = os.getenv("TURN_URL", "")                  # comma-separated, e.g. turn:x:3478,turns:x:5349?transport=tcp
TURN_USERNAME = os.getenv("TURN_USERNAME", "")
TURN_CREDENTIAL = os.getenv("TURN_CREDENTIAL", "")


def _urls(value: str) -> list[str]:
    return [u.strip() for u in value.split(",") if u.strip()]


def ice_servers() -> list[dict]:
    """ICE servers in the browser's RTCIceServer shape: [{"urls": [...]}, {"urls": [...], "username", "credential"}]."""
    servers = [{"urls": _urls(STUN_URLS)}] if _urls(STUN_URLS) else []
    if _urls(TURN_URL):
        servers.append({"urls": _urls(TURN_URL), "username": TURN_USERNAME, "credential": TURN_CREDENTIAL})
    return servers


# ---- Groq (fast hosted LLMs; console.groq.com) ----
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
# Call reply model. gpt-oss-120b: ~0.5 s to first word and reliable recasts in our tests;
# qwen/qwen3.8-27b is faster (~0.3 s) but often skips the recast (use reasoning effort "none").
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_REASONING_EFFORT = os.getenv("GROQ_REASONING_EFFORT", "low")
# Feedback JSON (slow loop) when LLM_PROVIDER is groq: more reasoning is fine, it runs in the background.
GROQ_FEEDBACK_MODEL = os.getenv("GROQ_FEEDBACK_MODEL", "openai/gpt-oss-120b")
GROQ_FEEDBACK_REASONING_EFFORT = os.getenv("GROQ_FEEDBACK_REASONING_EFFORT", "medium")
# Which LLM speaks in the call: groq (default when GROQ_API_KEY is set) or gemini.
CALL_LLM_PROVIDER = (os.getenv("CALL_LLM_PROVIDER") or ("groq" if GROQ_API_KEY else "gemini")).lower()
