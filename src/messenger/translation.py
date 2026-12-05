"""Text translation with Azure Translator (one request for every target language at once)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class TextTranslation:
    detected_language: str
    translations: dict[str, str]  # target code -> text
    latency_ms: int = 0
    service: str = "Azure Translator"
    extra: dict = field(default_factory=dict)


class AzureTranslator:
    def __init__(self, endpoint: str, credential, region: str = ""):
        from azure.ai.translation.text.aio import TextTranslationClient

        kwargs = {"credential": credential, "endpoint": endpoint}
        if region:
            kwargs["region"] = region
        self._client = TextTranslationClient(**kwargs)

    async def translate(self, text: str, targets: list[str], source: str | None = None) -> TextTranslation:
        from azure.ai.translation.text.models import InputTextItem

        t0 = time.monotonic()
        targets = sorted(set(targets))
        result = await self._client.translate(
            body=[InputTextItem(text=text)], to_language=targets, from_language=source
        )
        item = result[0]
        detected = item.detected_language.language if item.detected_language else (source or "")
        out = {t.to: t.text for t in item.translations}
        return TextTranslation(detected, out, int((time.monotonic() - t0) * 1000))

    async def translate_batch(self, texts: list[str], target: str) -> list[str]:
        """Several texts to one language in a single request (used to backfill history)."""
        from azure.ai.translation.text.models import InputTextItem

        result = await self._client.translate(body=[InputTextItem(text=t) for t in texts], to_language=[target])
        return [item.translations[0].text for item in result]

    async def close(self) -> None:
        await self._client.close()


class FakeTranslator:
    """Offline backend for UI development and tests: tags the text with the target language."""

    async def translate(self, text: str, targets: list[str], source: str | None = None) -> TextTranslation:
        src = source or "en"
        return TextTranslation(
            src, {t: (text if t == src else f"[{t}] {text}") for t in sorted(set(targets))}, 1, "offline demo"
        )

    async def translate_batch(self, texts: list[str], target: str) -> list[str]:
        return [f"[{target}] {t}" for t in texts]

    async def close(self) -> None:
        pass
