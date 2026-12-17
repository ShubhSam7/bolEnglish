"""Shared test setup. Tests never call Gemini or any other network service."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "ml" / "youtube_text"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    """Fail loudly if any test reaches the real LLM; tests patch llm.structured themselves."""
    from backend.app import llm

    def _blocked(*args, **kwargs):
        raise AssertionError("A test tried to call the real LLM - patch backend.app.llm.structured")

    # The real routing function, for tests of provider choice/fallback (they patch _groq/_gemini).
    monkeypatch.setattr(llm, "real_structured", llm.structured, raising=False)
    monkeypatch.setattr(llm, "structured", _blocked)
    monkeypatch.setattr(llm, "_gemini", _blocked)
    monkeypatch.setattr(llm, "_ollama", _blocked)
    monkeypatch.setattr(llm, "_groq", _blocked)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    # No ElevenLabs calls either: tests that need Scribe set a fake key and patch httpx themselves.
    from backend.app import config
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")
    # Read caches are process-wide: start every test empty so no result leaks between tests.
    from backend.app import cache
    cache.clear()
