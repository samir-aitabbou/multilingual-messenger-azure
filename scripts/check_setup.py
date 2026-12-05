"""Pre-flight check against your Foundry resource: config, Entra token, Translator, Speech TTS.

    python scripts/check_setup.py        (or: make check)
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import logging  # noqa: E402

from messenger.config import ConfigError, Settings  # noqa: E402
from messenger.server import build_services  # noqa: E402

OK, KO = "[ ok ]", "[FAIL]"


async def main() -> int:
    logging.getLogger("azure").setLevel(logging.WARNING)
    try:
        s = Settings.from_env()
    except ConfigError as exc:
        print(KO, exc)
        return 1
    print(OK, f"config      backend={s.backend} resource={s.resource_name or '-'} auth={s.auth_mode}")
    if s.backend == "azure" and s.auth_mode == "entra":
        from azure.identity import DefaultAzureCredential

        try:
            DefaultAzureCredential(exclude_managed_identity_credential=True).get_token(
                "https://cognitiveservices.azure.com/.default")
            print(OK, "auth        Entra ID token for https://cognitiveservices.azure.com/.default")
        except Exception as exc:
            print(KO, f"auth        no token — run `az login` ({type(exc).__name__})")
            return 1
    translator, speech, closables = build_services(s)
    try:
        r = await translator.translate("Hello, how are you?", ["fr", "es", "ja"])
        print(OK, f"translator  detected={r.detected_language} {r.latency_ms} ms → {r.translations}")
        audio = await speech.synthesize("Bonjour, comment allez-vous ?", "fr")
        print(OK, f"speech TTS  {len(audio)} bytes of audio (fr-FR-DeniseNeural)")
    except Exception as exc:
        print(KO, f"{type(exc).__name__}: {exc}")
        return 1
    finally:
        await translator.close()
        for c in closables:
            await c.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
