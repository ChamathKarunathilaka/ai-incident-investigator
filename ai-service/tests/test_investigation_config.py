import pytest
from app.investigation.config import get_settings

@pytest.mark.parametrize('name', ['LLM_TIMEOUT_SECONDS', 'INVESTIGATION_HTTP_TIMEOUT_SECONDS', 'INVESTIGATION_WINDOW_SECONDS'])
@pytest.mark.parametrize('value', ['0', '-1'])
def test_rejects_nonpositive_limits(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match='positive'):
        get_settings()

@pytest.mark.parametrize('value', ['nan', 'inf'])
def test_rejects_nonfinite_timeouts(monkeypatch, value):
    monkeypatch.setenv('LLM_TIMEOUT_SECONDS', value)
    with pytest.raises(ValueError, match='finite'):
        get_settings()

def test_whitespace_key_uses_missing_key_fallback(monkeypatch):
    monkeypatch.setenv('LLM_API_KEY', '  ')
    assert get_settings().llm_api_key is None
