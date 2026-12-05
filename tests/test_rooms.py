import pytest

from messenger.rooms import Hub, clean_room
from messenger.speech import FakeSpeech
from messenger.translation import FakeTranslator, TextTranslation
from tests.conftest import FakeSocket


class CountingTranslator(FakeTranslator):
    def __init__(self):
        self.calls = []

    async def translate(self, text, targets, source=None):
        self.calls.append(sorted(set(targets)))
        return TextTranslation("es", {t: f"<{t}>{text}" for t in set(targets)}, 42)


class CountingSpeech(FakeSpeech):
    def __init__(self):
        self.tts = 0

    async def synthesize(self, text, lang):
        self.tts += 1
        return f"audio:{lang}:{text}".encode()


@pytest.fixture
def hub():
    return Hub(CountingTranslator(), CountingSpeech())


async def join(hub, name, lang, mode="text"):
    sock = FakeSocket()
    room, member = await hub.join("team", name, lang, mode, sock)
    return room, member, sock


async def test_text_is_translated_once_for_all_room_languages(hub):
    room, ana, s_ana = await join(hub, "Ana", "es")
    _, sam, s_sam = await join(hub, "Samir", "fr", "voice")
    _, kenji, s_kenji = await join(hub, "Kenji", "ja")
    await join(hub, "Lucie", "fr")  # a second French speaker adds no extra language

    await hub.post_text(room, ana, "Hola a todos")
    assert hub.translator.calls == [["es", "fr", "ja"]]  # one request, one entry per distinct language

    got = {name: s.of("message")[-1] for name, s in [("ana", s_ana), ("sam", s_sam), ("kenji", s_kenji)]}
    assert got["sam"]["message"]["text"] == "<fr>Hola a todos" and got["sam"]["message"]["translated"]
    assert got["kenji"]["message"]["language"] == "ja"
    assert got["ana"]["message"]["text"] == "Hola a todos" and not got["ana"]["message"]["translated"]
    assert got["sam"]["autoplay"] is True and got["kenji"]["autoplay"] is False  # voice mode only
    assert got["ana"]["autoplay"] is False  # never auto-play your own message


async def test_roster_and_history_follow_language_changes(hub):
    room, ana, _ = await join(hub, "Ana", "es")
    _, sam, s_sam = await join(hub, "Samir", "fr")
    await hub.post_text(room, ana, "Buenos días")
    assert s_sam.of("roster")[-1]["languages"] == ["es", "fr"]
    await hub.update_member(room, sam, "ja", "voice")
    backfilled = s_sam.of("history")[-1]["history"][0]
    assert backfilled["language"] == "ja" and backfilled["text"] == "[ja] Buenos días"  # history translated on switch
    assert sam.mode == "voice" and room.target_languages() == ["es", "ja"]
    await hub.leave(room, ana)
    assert s_sam.of("roster")[-1]["left"] == "Ana"


async def test_late_joiner_gets_history_in_their_language(hub):
    room, ana, _ = await join(hub, "Ana", "es")
    await hub.post_text(room, ana, "Hola")
    _, _, s_lucie = await join(hub, "Lucie", "de")
    assert s_lucie.of("welcome")[0]["history"][0]["text"] == "[de] Hola"


async def test_voice_message_and_cached_speech(hub, wav):
    room, ana, _ = await join(hub, "Ana", "es")
    _, sam, s_sam = await join(hub, "Samir", "fr")
    msg = await hub.post_voice(room, ana, wav)
    view = s_sam.of("message")[-1]["message"]
    assert view["kind"] == "voice" and view["has_audio"] and view["duration_s"] == 1.0
    assert room.voice[msg.id] == wav
    a1 = await hub.speak(room, msg.id, "fr")
    a2 = await hub.speak(room, msg.id, "fr")
    assert a1 == a2 and hub.speech.tts == 1  # synthesized once, then served from cache
    with pytest.raises(KeyError):
        await hub.speak(room, msg.id, "de")


async def test_validation(hub):
    with pytest.raises(ValueError):
        clean_room("Bad Room!")
    with pytest.raises(ValueError):
        await hub.join("team", "  ", "fr", "text", FakeSocket())
    with pytest.raises(ValueError):
        await hub.join("team", "Bob", "xx", "text", FakeSocket())
    room, ana, _ = await join(hub, "Ana", "es")
    with pytest.raises(ValueError):
        await hub.post_text(room, ana, "   ")
