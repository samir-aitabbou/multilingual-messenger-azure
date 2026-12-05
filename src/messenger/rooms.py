"""Chat rooms: members, message history and per-language fan-out.

A message is translated once per *distinct* language present in the room (one Translator or one
Speech-translation request), then every member receives the version in their own language.
State is in memory: rooms live as long as the server process (enough for a demo; swap for Redis /
Cosmos DB to scale out).
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import re
import secrets
import time
from collections import OrderedDict, deque
from dataclasses import asdict, dataclass, field
from typing import Any

from . import languages

ROOM_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")
HISTORY = 200
TTS_CACHE = 300
VOICE_CACHE = 100
_ids = itertools.count(1)


def clean_room(name: str) -> str:
    name = (name or "").strip().lower()
    if not ROOM_RE.match(name):
        raise ValueError("room names use 2-32 characters: a-z, 0-9 and '-'")
    return name


def clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", (name or "").strip())[:32]
    if not name:
        raise ValueError("display name is required")
    return name


@dataclass
class Member:
    id: str
    name: str
    language: str
    mode: str  # "text" | "voice" (auto-play the translation aloud)
    socket: Any = field(repr=False, default=None)

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "language": self.language, "mode": self.mode}


@dataclass
class Message:
    id: str
    kind: str  # "text" | "voice"
    sender_id: str
    sender_name: str
    source_language: str
    original: str
    translations: dict[str, str]
    service: str
    latency_ms: int
    created_at: float
    duration_s: float | None = None
    has_audio: bool = False

    def for_language(self, lang: str) -> dict:
        data = asdict(self)
        data.pop("translations")
        data["text"] = self.translations.get(lang, self.original)
        data["language"] = lang if lang in self.translations else self.source_language
        data["translated"] = data["language"] != self.source_language
        return data


class Room:
    def __init__(self, name: str):
        self.name = name
        self.members: dict[str, Member] = {}
        self.history: deque[Message] = deque(maxlen=HISTORY)
        self.voice: OrderedDict[str, bytes] = OrderedDict()  # message id -> original WAV

    def target_languages(self) -> list[str]:
        return sorted({m.language for m in self.members.values()})

    def roster(self) -> list[dict]:
        return [m.public() for m in self.members.values()]


class Hub:
    """Rooms + translation pipeline. Services are injected (Azure or offline fakes)."""

    def __init__(self, translator, speech):
        self.translator = translator
        self.speech = speech
        self.rooms: dict[str, Room] = {}
        self.tts_cache: OrderedDict[tuple[str, str], bytes] = OrderedDict()
        self._tts_locks: dict[tuple[str, str], asyncio.Lock] = {}

    # ── Membership ──────────────────────────────────────────────────
    def room(self, name: str) -> Room:
        name = clean_room(name)
        return self.rooms.setdefault(name, Room(name))

    async def backfill(self, room: Room, lang: str) -> None:
        """A newcomer (or a language switch) brings a language the history was not translated into:
        translate the missing messages in one batched request."""
        missing = [m for m in room.history if lang not in m.translations]
        if not missing:
            return
        for start in range(0, len(missing), 100):  # Translator accepts up to 1000 items per request
            chunk = missing[start : start + 100]
            texts = await self.translator.translate_batch([m.original for m in chunk], lang)
            for msg, text in zip(chunk, texts, strict=True):
                msg.translations[lang] = text

    async def join(self, room_name: str, name: str, language: str, mode: str, socket) -> tuple[Room, Member]:
        languages.get(language)
        room = self.room(room_name)
        member = Member(secrets.token_urlsafe(9), clean_name(name), language, "voice" if mode == "voice" else "text", socket)
        with contextlib.suppress(Exception):  # history in the original language is an acceptable fallback
            await self.backfill(room, language)
        room.members[member.id] = member
        await self.send(member, {"type": "welcome", "member": member.public(), "room": room.name,
                                 "history": [m.for_language(language) for m in room.history]})
        await self.broadcast_roster(room, joined=member.name)
        return room, member

    async def leave(self, room: Room, member: Member) -> None:
        if room.members.pop(member.id, None):
            await self.broadcast_roster(room, left=member.name)

    async def update_member(self, room: Room, member: Member, language: str | None, mode: str | None) -> None:
        if language:
            languages.get(language)
            member.language = language
            with contextlib.suppress(Exception):
                await self.backfill(room, language)
            await self.send(member, {"type": "history", "history": [m.for_language(language) for m in room.history]})
        if mode in ("text", "voice"):
            member.mode = mode
        await self.broadcast_roster(room)

    # ── Messages ────────────────────────────────────────────────────
    async def post_text(self, room: Room, member: Member, text: str) -> Message:
        text = text.strip()[:2000]
        if not text:
            raise ValueError("empty message")
        result = await self.translator.translate(text, room.target_languages() + [member.language])
        source = result.detected_language or member.language
        translations = dict(result.translations)
        translations[source] = text  # speakers of the source language always see the exact original
        msg = Message(f"m{next(_ids)}", "text", member.id, member.name, source, text, translations,
                      result.service, result.latency_ms, time.time())
        await self._publish(room, msg)
        return msg

    async def post_voice(self, room: Room, member: Member, wav: bytes) -> Message:
        result = await self.speech.translate_voice(wav, member.language, room.target_languages())
        if not result.transcript:
            raise ValueError("no speech was recognized in this recording")
        msg = Message(f"m{next(_ids)}", "voice", member.id, member.name, member.language, result.transcript,
                      result.translations, result.service, result.latency_ms, time.time(),
                      round(result.duration_s, 1), True)
        room.voice[msg.id] = wav
        while len(room.voice) > VOICE_CACHE:
            room.voice.popitem(last=False)
        await self._publish(room, msg)
        return msg

    async def _publish(self, room: Room, msg: Message) -> None:
        room.history.append(msg)
        await asyncio.gather(*(self.send(m, {"type": "message", "message": msg.for_language(m.language),
                                             "autoplay": m.mode == "voice" and m.id != msg.sender_id})
                               for m in list(room.members.values())))

    # ── Speech output (on demand, cached) ───────────────────────────
    def find(self, room: Room, message_id: str) -> Message:
        for msg in room.history:
            if msg.id == message_id:
                return msg
        raise KeyError(message_id)

    async def speak(self, room: Room, message_id: str, lang: str) -> bytes:
        msg = self.find(room, message_id)
        text = msg.translations.get(lang)
        if text is None:
            raise KeyError(lang)
        key = (lang, text)
        if key in self.tts_cache:
            self.tts_cache.move_to_end(key)
            return self.tts_cache[key]
        lock = self._tts_locks.setdefault(key, asyncio.Lock())
        async with lock:  # several listeners asking at once → one synthesis
            if key not in self.tts_cache:
                self.tts_cache[key] = await self.speech.synthesize(text, lang)
                while len(self.tts_cache) > TTS_CACHE:
                    self.tts_cache.popitem(last=False)
        self._tts_locks.pop(key, None)
        return self.tts_cache[key]

    # ── Transport ───────────────────────────────────────────────────
    async def send(self, member: Member, payload: dict) -> None:
        if member.socket is None:
            return
        with contextlib.suppress(Exception):  # a closing socket must not break the broadcast
            await member.socket.send_text(json.dumps(payload, ensure_ascii=False))

    async def broadcast_roster(self, room: Room, joined: str | None = None, left: str | None = None) -> None:
        payload = {"type": "roster", "members": room.roster(), "languages": room.target_languages(),
                   "joined": joined, "left": left}
        await asyncio.gather(*(self.send(m, payload) for m in list(room.members.values())))
