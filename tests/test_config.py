import pytest

from messenger import languages
from messenger.config import ConfigError, Settings


def test_azure_backend_needs_cognitiveservices_endpoint():
    with pytest.raises(ConfigError, match="cognitiveservices"):
        Settings(endpoint="https://x.services.ai.azure.com/").validate()
    Settings(endpoint="https://ai103-res.cognitiveservices.azure.com/").validate()


def test_key_mode_needs_key_and_never_exposes_it():
    with pytest.raises(ConfigError, match="AZURE_FOUNDRY_KEY"):
        Settings(endpoint="https://r.cognitiveservices.azure.com/", auth_mode="key").validate()
    s = Settings(endpoint="https://r.cognitiveservices.azure.com/", auth_mode="key", api_key="secret-123")
    assert "secret-123" not in str(s.public_view()) and "secret-123" not in repr(s)


def test_fake_backend_needs_no_azure():
    Settings(backend="fake").validate()


def test_every_language_has_a_locale_and_a_voice():
    for lang in languages.LANGUAGES.values():
        assert lang.locale.count("-") == 1 and lang.voice.startswith(lang.locale)
    with pytest.raises(ValueError):
        languages.get("xx")
