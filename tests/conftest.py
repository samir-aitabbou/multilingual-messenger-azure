import io
import os
import wave

import pytest

for k in list(os.environ):
    if k.startswith(("AZURE_FOUNDRY", "AUTH_MODE", "BACKEND", "AZURE_REGION", "MAX_VOICE")):
        del os.environ[k]


def make_wav(seconds: float = 1.0, rate: int = 16000, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * int(seconds * rate) * channels)
    return buf.getvalue()


@pytest.fixture
def wav():
    return make_wav()


class FakeSocket:
    def __init__(self):
        self.sent = []

    async def send_text(self, data):
        import json

        self.sent.append(json.loads(data))

    def of(self, kind):
        return [m for m in self.sent if m["type"] == kind]
