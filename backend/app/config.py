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

# low = fastest replies; raise to medium/high if feedback quality matters more than speed.
TUTOR_EFFORT = os.getenv("TUTOR_EFFORT", "low")
