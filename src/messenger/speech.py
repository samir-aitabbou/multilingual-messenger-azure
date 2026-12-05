"""Voice messages with Azure Speech.

* translate_voice: one speech-translation session recognizes the recorded message in the sender's
  language and returns the transcript plus one translation per target language (continuous
  recognition, so messages longer than one utterance are fully transcribed).
* synthesize: reads a text aloud with the neural voice of its language (MP3), on demand.

The Speech SDK is callback-based and blocking: calls run in a worker thread (asyncio.to_thread).
"""

from __future__ import annotations

import asyncio
import io
import threading
import time
import wave
from dataclasses import dataclass

from . import languages

SPEECH_RATE = 16_000  # voice messages are recorded by the browser as PCM16 mono 16 kHz WAV


@dataclass
class VoiceTranslation:
    transcript: str
    translations: dict[str, str]
    duration_s: float
    latency_ms: int
    service: str = "Azure Speech translation"


def wav_to_pcm16k(data: bytes) -> tuple[bytes, float]:
    """Validate the uploaded WAV and return its raw PCM frames and duration."""
    with wave.open(io.BytesIO(data)) as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, SPEECH_RATE):
            raise ValueError("voice messages must be WAV PCM16 mono 16 kHz")
        frames = w.readframes(w.getnframes())
        return frames, w.getnframes() / SPEECH_RATE


class AzureSpeech:
    mime = "audio/mpeg"

    def __init__(self, endpoint: str, credential, auth_mode: str):
        self.endpoint = endpoint
        self.credential = credential
        self.auth_mode = auth_mode

    def _auth(self) -> dict:
        if self.auth_mode == "key":
            return {"subscription": self.credential.key, "endpoint": self.endpoint}
        return {"token_credential": self.credential, "endpoint": self.endpoint}

    # ── Speech translation ──────────────────────────────────────────
    def _translate_blocking(self, pcm: bytes, duration: float, source: str, targets: list[str]) -> VoiceTranslation:
        import azure.cognitiveservices.speech as sdk

        t0 = time.monotonic()
        cfg = sdk.translation.SpeechTranslationConfig(**self._auth())
        cfg.speech_recognition_language = languages.get(source).locale
        others = sorted(set(targets) - {source}) or ["en" if source != "en" else "fr"]  # API needs >= 1 target
        for code in others:
            cfg.add_target_language(code)

        stream = sdk.audio.PushAudioInputStream(sdk.audio.AudioStreamFormat(samples_per_second=SPEECH_RATE))
        recognizer = sdk.translation.TranslationRecognizer(
            translation_config=cfg, audio_config=sdk.audio.AudioConfig(stream=stream)
        )
        segments: list[str] = []
        per_lang: dict[str, list[str]] = {}
        errors: list[str] = []
        done = threading.Event()

        def on_recognized(evt):
            if evt.result.reason == sdk.ResultReason.TranslatedSpeech and evt.result.text:
                segments.append(evt.result.text)
                for lang, text in evt.result.translations.items():
                    per_lang.setdefault(lang, []).append(text)

        def on_canceled(evt):
            details = evt.cancellation_details if hasattr(evt, "cancellation_details") else evt.result.cancellation_details
            if details.reason == sdk.CancellationReason.Error:
                errors.append(details.error_details)
            done.set()

        recognizer.recognized.connect(on_recognized)
        recognizer.canceled.connect(on_canceled)
        recognizer.session_stopped.connect(lambda _evt: done.set())

        recognizer.start_continuous_recognition()
        stream.write(pcm)
        stream.close()
        done.wait(timeout=max(30.0, duration * 3))
        recognizer.stop_continuous_recognition()
        if errors and not segments:
            raise RuntimeError(errors[0])

        transcript = " ".join(segments).strip()
        translations = {lang: " ".join(parts).strip() for lang, parts in per_lang.items()}
        translations[source] = transcript
        return VoiceTranslation(transcript, translations, duration, int((time.monotonic() - t0) * 1000))

    async def translate_voice(self, wav: bytes, source: str, targets: list[str]) -> VoiceTranslation:
        pcm, duration = wav_to_pcm16k(wav)
        return await asyncio.to_thread(self._translate_blocking, pcm, duration, source, targets)

    # ── Text to speech ──────────────────────────────────────────────
    def _synthesize_blocking(self, text: str, lang: str) -> bytes:
        import azure.cognitiveservices.speech as sdk

        cfg = sdk.SpeechConfig(**self._auth())
        cfg.speech_synthesis_voice_name = languages.get(lang).voice
        cfg.set_speech_synthesis_output_format(sdk.SpeechSynthesisOutputFormat.Audio24Khz48KBitRateMonoMp3)
        synthesizer = sdk.SpeechSynthesizer(speech_config=cfg, audio_config=None)  # keep audio in memory
        result = synthesizer.speak_text_async(text).get()
        if result.reason != sdk.ResultReason.SynthesizingAudioCompleted:
            details = getattr(result, "cancellation_details", None)
            raise RuntimeError(getattr(details, "error_details", str(result.reason)))
        return result.audio_data

    async def synthesize(self, text: str, lang: str) -> bytes:
        return await asyncio.to_thread(self._synthesize_blocking, text, lang)


class FakeSpeech:
    """Offline backend: pretends the recording said a fixed sentence; TTS returns a short silent MP3-like blob."""

    SENTENCE = "This is a recorded voice message."
    mime = "audio/wav"

    async def translate_voice(self, wav: bytes, source: str, targets: list[str]) -> VoiceTranslation:
        _, duration = wav_to_pcm16k(wav)
        out = {t: (self.SENTENCE if t == source else f"[{t}] {self.SENTENCE}") for t in set(targets) | {source}}
        return VoiceTranslation(self.SENTENCE, out, duration, 1, "offline demo")

    async def synthesize(self, text: str, lang: str) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:  # 0.3 s of silence (served as audio/wav in offline mode)
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(bytes(9600))
        return buf.getvalue()
