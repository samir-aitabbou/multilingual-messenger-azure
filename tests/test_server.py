import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.conftest import make_wav


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("BACKEND", "fake")
    from messenger.server import app

    with TestClient(app) as c:
        yield c


def test_config_lists_languages(client):
    body = client.get("/api/config").json()
    assert body["backend"] == "fake" and {"code": "fr", "name": "French", "native": "Français"} in body["languages"]
    assert client.get("/").status_code == 200 and client.get("/static/app.js").status_code == 200


def test_chat_voice_and_speech_flow(client):
    with client.websocket_connect("/ws?room=demo&name=Ana&lang=es&mode=text") as ana, \
            client.websocket_connect("/ws?room=demo&name=Samir&lang=fr&mode=voice") as sam:
        ana_id = ana.receive_json()["member"]["id"]
        sam_id = sam.receive_json()["member"]["id"]
        ana.send_json({"type": "text", "text": "Hola"})
        msg = sam.receive_json()
        while msg["type"] != "message":  # skip roster updates
            msg = sam.receive_json()
        assert msg["message"]["text"] == "[fr] Hola" and msg["autoplay"]

        r = client.post(f"/api/rooms/demo/voice?member={ana_id}", content=make_wav(1.5))
        assert r.status_code == 200
        mid = r.json()["id"]
        assert client.get(f"/api/rooms/demo/messages/{mid}/speech?member={sam_id}&lang=fr").status_code == 200
        assert client.get(f"/api/rooms/demo/messages/{mid}/original?member={sam_id}").content.startswith(b"RIFF")
        # outsiders and bad audio are refused
        assert client.get(f"/api/rooms/demo/messages/{mid}/original?member=nope").status_code == 403
        assert client.post(f"/api/rooms/demo/voice?member={ana_id}", content=make_wav(1, rate=8000)).status_code == 422
        assert client.post(f"/api/rooms/demo/voice?member={ana_id}", content=make_wav(70)).status_code == 413


def test_bad_join_and_cross_site_socket(client):
    with client.websocket_connect("/ws?room=Bad Room&name=Ana&lang=es") as ws:
        assert ws.receive_json()["fatal"] is True
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(
            "/ws?room=demo&name=A&lang=es", headers={"origin": "https://evil.example"}) as ws:
        ws.receive_json()
