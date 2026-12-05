import pytest

from messenger.speech import FakeSpeech, wav_to_pcm16k
from tests.conftest import make_wav


def test_wav_validation():
    pcm, duration = wav_to_pcm16k(make_wav(2.0))
    assert duration == 2.0 and len(pcm) == 64000
    with pytest.raises(ValueError):
        wav_to_pcm16k(make_wav(1.0, rate=44100))
    with pytest.raises(ValueError):
        wav_to_pcm16k(make_wav(1.0, channels=2))


async def test_fake_voice_translation_keeps_source_text():
    r = await FakeSpeech().translate_voice(make_wav(), "fr", ["fr", "en"])
    assert r.translations["fr"] == r.transcript and r.translations["en"].startswith("[en]")
