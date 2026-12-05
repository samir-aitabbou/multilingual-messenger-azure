"""Settings read from the environment (.env supported). Secrets never leave the server."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(ValueError):
    pass


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


@dataclass(frozen=True)
class Settings:
    endpoint: str = ""
    backend: str = "azure"  # azure | fake (offline UI development, no Azure calls)
    auth_mode: str = "entra"  # entra | key
    api_key: str = field(default="", repr=False)
    region: str = ""
    max_voice_seconds: int = 60
    host: str = "127.0.0.1"
    port: int = 8000

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> Settings:
        load_dotenv(env_file or PROJECT_ROOT / ".env", override=False)
        s = cls(
            endpoint=_env("AZURE_FOUNDRY_ENDPOINT"),
            backend=_env("BACKEND", "azure").lower(),
            auth_mode=_env("AUTH_MODE", "entra").lower(),
            api_key=_env("AZURE_FOUNDRY_KEY"),
            region=_env("AZURE_REGION"),
            max_voice_seconds=int(_env("MAX_VOICE_SECONDS", "60")),
            host=_env("HOST", "127.0.0.1"),
            port=int(_env("PORT", "8000")),
        )
        s.validate()
        return s

    def validate(self) -> None:
        problems = []
        if self.backend not in {"azure", "fake"}:
            problems.append("BACKEND must be 'azure' or 'fake'")
        if self.backend == "azure":
            host = urlparse(self.endpoint).hostname or ""
            if not self.endpoint or "<" in self.endpoint:
                problems.append("AZURE_FOUNDRY_ENDPOINT is not set")
            elif urlparse(self.endpoint).scheme != "https" or not host.endswith(".cognitiveservices.azure.com"):
                problems.append("AZURE_FOUNDRY_ENDPOINT must be https://<resource>.cognitiveservices.azure.com/")
            if self.auth_mode not in {"entra", "key"}:
                problems.append("AUTH_MODE must be 'entra' or 'key'")
            if self.auth_mode == "key" and not self.api_key:
                problems.append("AUTH_MODE=key needs AZURE_FOUNDRY_KEY")
        if not 5 <= self.max_voice_seconds <= 300:
            problems.append("MAX_VOICE_SECONDS must be between 5 and 300")
        if problems:
            raise ConfigError("Invalid configuration:\n  - " + "\n  - ".join(problems))

    @property
    def resource_name(self) -> str:
        return (urlparse(self.endpoint).hostname or "").split(".")[0]

    def public_view(self) -> dict:
        return {
            "backend": self.backend,
            "resource": self.resource_name if self.backend == "azure" else "offline demo",
            "auth": "Microsoft Entra ID" if self.auth_mode == "entra" else "API key (server-side)",
            "max_voice_seconds": self.max_voice_seconds,
        }
