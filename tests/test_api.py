"""/api/text smoke test with the LLM mocked out."""
from fastapi.testclient import TestClient

from backend.app import llm, main
from backend.app.tutor import Mistake, TutorReply

FAKE = TutorReply(
    corrected_sentence="Yesterday I went to the office.",
    natural_version="I went to the office yesterday.",
    mistakes=[Mistake(original="i go", corrected="I went", type="tense",
                      explanation_hinglish="Past ki baat hai, toh 'went' aayega.")],
    reply="How was your day at the office?",
)


def test_api_text_returns_tutor_reply(monkeypatch):
    calls = []

    def fake_structured(system, messages, schema):
        calls.append(messages)
        assert schema is TutorReply
        return FAKE

    monkeypatch.setattr(llm, "structured", fake_structured)
    client = TestClient(main.app)

    resp = client.post("/api/text", json={"text": "yesterday i go to office"})

    assert resp.status_code == 200
    body = resp.json()
    assert TutorReply.model_validate(body["feedback"]) == FAKE
    assert body["transcript"] == "yesterday i go to office"
    assert body["session_id"]
    assert "llm" in body["timings_ms"]
    assert calls[0][-1] == {"role": "user", "content": "yesterday i go to office"}


def test_api_text_keeps_session_history(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "structured", lambda system, messages, schema: seen.append(messages) or FAKE)
    client = TestClient(main.app)

    sid = client.post("/api/text", json={"text": "hello"}).json()["session_id"]
    client.post("/api/text", json={"text": "second turn", "session_id": sid})

    assert [m["content"] for m in seen[1]] == ["hello", FAKE.reply, "second turn"]


def test_api_text_llm_error_becomes_http_error(monkeypatch):
    def boom(*a, **k):
        raise llm.LLMError("quota", 429)

    monkeypatch.setattr(llm, "structured", boom)
    resp = TestClient(main.app).post("/api/text", json={"text": "hi"})
    assert resp.status_code == 429


def test_cors_allows_the_next_dev_server():
    resp = TestClient(main.app).options("/api/text", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_backend_is_api_only_now():
    client = TestClient(main.app)
    assert client.get("/").status_code == 404          # the UI lives in frontend/ (Next.js)
    assert client.get("/api/health").json() == {"ok": True}


def test_cors_also_allows_origins_from_allowed_origins_env():
    import os
    import subprocess
    import sys
    code = ("from fastapi.testclient import TestClient; from backend.app import main; "
            "r = TestClient(main.app).options('/api/text', headers={'Origin': 'https://bol.vercel.app', "
            "'Access-Control-Request-Method': 'POST'}); print(r.headers.get('access-control-allow-origin'))")
    env = {**os.environ, "ALLOWED_ORIGINS": "https://bol.vercel.app/, https://other.example"}
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True,
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert out.stdout.strip().splitlines()[-1] == "https://bol.vercel.app"
