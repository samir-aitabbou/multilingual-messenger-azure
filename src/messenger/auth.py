"""Credentials for Azure Translator (async client) and Azure Speech (SDK, sync token credential).

Entra ID (default): DefaultAzureCredential — reuses `az login` locally (enable managed identity when hosting in Azure).
The required data-plane role on the Foundry resource is Cognitive Services User.
"""

from __future__ import annotations

from azure.core.credentials import AzureKeyCredential

from .config import Settings


def translator_credential(settings: Settings):
    if settings.auth_mode == "key":
        return AzureKeyCredential(settings.api_key)
    from azure.identity.aio import DefaultAzureCredential

    return DefaultAzureCredential(exclude_managed_identity_credential=True)


def speech_credential(settings: Settings):
    if settings.auth_mode == "key":
        return AzureKeyCredential(settings.api_key)
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential(exclude_managed_identity_credential=True)
