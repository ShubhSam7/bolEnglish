"""GET /api/ice and the STUN/TURN settings behind it (no network, auth mocked)."""
from fastapi.testclient import TestClient

from backend.app import auth, config, main


def test_default_is_google_stun_only(monkeypatch):
    monkeypatch.setattr(config, "STUN_URLS", "stun:stun.l.google.com:19302")
    monkeypatch.setattr(config, "TURN_URL", "")
    assert config.ice_servers() == [{"urls": ["stun:stun.l.google.com:19302"]}]


def test_turn_is_added_with_its_credentials(monkeypatch):
    monkeypatch.setattr(config, "STUN_URLS", "stun:a:3478, stun:b:3478")
    monkeypatch.setattr(config, "TURN_URL", "turn:relay.example:3478,turns:relay.example:5349?transport=tcp")
    monkeypatch.setattr(config, "TURN_USERNAME", "u")
    monkeypatch.setattr(config, "TURN_CREDENTIAL", "p")
    assert config.ice_servers() == [
        {"urls": ["stun:a:3478", "stun:b:3478"]},
        {"urls": ["turn:relay.example:3478", "turns:relay.example:5349?transport=tcp"],
         "username": "u", "credential": "p"},
    ]


def test_api_ice_needs_a_session_and_returns_the_servers(monkeypatch):
    monkeypatch.setattr(config, "TURN_URL", "turn:relay.example:3478")
    monkeypatch.setattr(config, "TURN_USERNAME", "u")
    monkeypatch.setattr(config, "TURN_CREDENTIAL", "secret")
    client = TestClient(main.app)
    monkeypatch.setattr(auth, "current_user", lambda cookies: None)
    assert client.get("/api/ice").status_code == 401            # no TURN credentials for strangers
    monkeypatch.setattr(auth, "current_user", lambda cookies: {"id": "u1", "name": "A", "email": "a@x"})
    body = client.get("/api/ice").json()
    assert body["iceServers"][-1] == {"urls": ["turn:relay.example:3478"], "username": "u", "credential": "secret"}
