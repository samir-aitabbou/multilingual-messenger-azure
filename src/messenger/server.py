"""FastAPI server: web UI, WebSocket chat, voice-message upload and on-demand speech.

    PYTHONPATH=src python -m messenger        (or: make run)

Routes
    GET  /                                           web app
    GET  /api/config                                 languages + non-secret configuration
    WS   /ws?room=&name=&lang=&mode=                 join a room; send {"type": "text"|"settings", ...}
    POST /api/rooms/{room}/voice?member=             voice message (WAV PCM16 mono 16 kHz body)
    GET  /api/rooms/{room}/messages/{id}/speech?member=&lang=   translation read aloud (cached TTS)
    GET  /api/rooms/{room}/messages/{id}/original?member=       original recording
The member id (random, issued at join) authorises the HTTP calls of that member's room.
"""

from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, languages
from .config import PROJECT_ROOT, ConfigError, Settings
from .rooms import Hub, Member, Room

WEB_DIR = PROJECT_ROOT / "web"
log = logging.getLogger("messenger")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("azure").setLevel(logging.WARNING)  # silence per-request HTTP logs of the Azure SDKs


def build_services(settings: Settings):
    if settings.backend == "fake":
        from .speech import FakeSpeech
        from .translation import FakeTranslator

        return FakeTranslator(), FakeSpeech(), []
    from .auth import speech_credential, translator_credential
    from .speech import AzureSpeech
    from .translation import AzureTranslator

    t_cred = translator_credential(settings)
    translator = AzureTranslator(settings.endpoint, t_cred, settings.region)
    speech = AzureSpeech(settings.endpoint, speech_credential(settings), settings.auth_mode)
    return translator, speech, [t_cred]


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.error = None
    app.state.hub = None
    closables = []
    try:
        settings = Settings.from_env()
        translator, speech, closables = build_services(settings)
        app.state.settings = settings
        app.state.hub = Hub(translator, speech)
        log.info("backend=%s resource=%s auth=%s", settings.backend, settings.resource_name, settings.auth_mode)
    except ConfigError as exc:
        app.state.error = str(exc)
        log.error("%s", exc)
    yield
    if app.state.hub:
        await app.state.hub.translator.close()
    for c in closables:
        close = getattr(c, "close", None)
        if close:
            await close()


app = FastAPI(title="Multilingual Messenger", version=__version__, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


def hub() -> Hub:
    if app.state.hub is None:
        raise HTTPException(503, app.state.error or "not configured")
    return app.state.hub


def member_of(room_name: str, member_id: str) -> tuple[Room, Member]:
    try:
        room = hub().room(room_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    member = room.members.get(member_id)
    if member is None:
        raise HTTPException(403, "join the room first")
    return room, member


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/config")
async def config() -> JSONResponse:
    if app.state.error:
        return JSONResponse({"error": app.state.error}, status_code=503)
    return JSONResponse({"version": __version__, "languages": languages.public_list(), **app.state.settings.public_view()})


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok" if app.state.hub else "misconfigured"}


@app.post("/api/rooms/{room_name}/voice")
async def voice(room_name: str, request: Request, member: str = Query(...)) -> dict:
    room, m = member_of(room_name, member)
    limit = app.state.settings.max_voice_seconds * 32_000 + 4096  # 16 kHz * 2 bytes + header
    body = await request.body()
    if len(body) > limit:
        raise HTTPException(413, f"voice messages are limited to {app.state.settings.max_voice_seconds} s")
    try:
        msg = await hub().post_voice(room, m, body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:  # Azure error: surface it to the sender
        log.exception("voice translation failed")
        raise HTTPException(502, f"speech translation failed: {exc}") from exc
    return {"id": msg.id}


@app.get("/api/rooms/{room_name}/messages/{message_id}/speech")
async def speech(room_name: str, message_id: str, member: str = Query(...), lang: str = Query(...)) -> Response:
    room, _ = member_of(room_name, member)
    try:
        audio = await hub().speak(room, message_id, lang)
    except KeyError as exc:
        raise HTTPException(404, "no translation for this message in that language") from exc
    except Exception as exc:
        log.exception("speech synthesis failed")
        raise HTTPException(502, f"speech synthesis failed: {exc}") from exc
    return Response(audio, media_type=hub().speech.mime, headers={"Cache-Control": "private, max-age=3600"})


@app.get("/api/rooms/{room_name}/messages/{message_id}/original")
async def original(room_name: str, message_id: str, member: str = Query(...)) -> Response:
    room, _ = member_of(room_name, member)
    audio = room.voice.get(message_id)
    if audio is None:
        raise HTTPException(404, "recording not available")
    return Response(audio, media_type="audio/wav")


def _same_origin(ws: WebSocket) -> bool:
    origin = ws.headers.get("origin")
    return not origin or urlparse(origin).netloc == ws.headers.get("host")


@app.websocket("/ws")
async def chat(ws: WebSocket, room: str = "", name: str = "", lang: str = "en", mode: str = "text") -> None:
    if not _same_origin(ws):
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        r, m = await hub().join(room, name, lang, mode, ws)
    except (ValueError, HTTPException) as exc:
        await ws.send_text(json.dumps({"type": "error", "message": str(getattr(exc, "detail", exc)), "fatal": True}))
        await ws.close()
        return
    try:
        while True:
            data = json.loads(await ws.receive_text())
            try:
                if data.get("type") == "text":
                    await hub().post_text(r, m, str(data.get("text", "")))
                elif data.get("type") == "settings":
                    await hub().update_member(r, m, data.get("language"), data.get("mode"))
            except ValueError as exc:
                await hub().send(m, {"type": "error", "message": str(exc)})
            except Exception as exc:
                log.exception("message failed")
                await hub().send(m, {"type": "error", "message": f"translation failed: {exc}"})
    except WebSocketDisconnect:
        pass
    finally:
        await hub().leave(r, m)
