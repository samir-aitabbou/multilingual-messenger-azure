"""Languages offered in the UI, with the identifiers each Azure service expects.

    code      Azure Translator / speech-translation target code (fr, zh-Hans, ...)
    locale    Azure Speech recognition locale of a spoken voice message (fr-FR, ...)
    voice     Azure neural voice used to read a translation aloud
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str
    name: str
    native: str
    locale: str
    voice: str


LANGUAGES: dict[str, Language] = {
    lang.code: lang
    for lang in [
        Language("en", "English", "English", "en-US", "en-US-AvaMultilingualNeural"),
        Language("fr", "French", "Français", "fr-FR", "fr-FR-DeniseNeural"),
        Language("es", "Spanish", "Español", "es-ES", "es-ES-ElviraNeural"),
        Language("de", "German", "Deutsch", "de-DE", "de-DE-KatjaNeural"),
        Language("it", "Italian", "Italiano", "it-IT", "it-IT-ElsaNeural"),
        Language("pt", "Portuguese", "Português", "pt-BR", "pt-BR-FranciscaNeural"),
        Language("nl", "Dutch", "Nederlands", "nl-NL", "nl-NL-ColetteNeural"),
        Language("ar", "Arabic", "العربية", "ar-MA", "ar-MA-MounaNeural"),
        Language("tr", "Turkish", "Türkçe", "tr-TR", "tr-TR-EmelNeural"),
        Language("hi", "Hindi", "हिन्दी", "hi-IN", "hi-IN-SwaraNeural"),
        Language("zh-Hans", "Chinese (Simplified)", "中文", "zh-CN", "zh-CN-XiaoxiaoNeural"),
        Language("ja", "Japanese", "日本語", "ja-JP", "ja-JP-NanamiNeural"),
    ]
}


def get(code: str) -> Language:
    try:
        return LANGUAGES[code]
    except KeyError as exc:
        raise ValueError(f"Unsupported language: {code}") from exc


def public_list() -> list[dict]:
    return [{"code": lang.code, "name": lang.name, "native": lang.native} for lang in LANGUAGES.values()]
