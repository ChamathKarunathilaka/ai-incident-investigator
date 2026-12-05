import httpx
import pytest
from app.investigation.llm import OpenAIProvider, LLMUnavailableError

@pytest.mark.parametrize('content', [None, '', '  ', [], {'text': 'bad'}])
def test_invalid_content_is_recoverable(monkeypatch, content):
    monkeypatch.setattr(httpx, 'post', lambda *a, **k: httpx.Response(200, json={'choices': [{'message': {'content': content}}]}))
    with pytest.raises(LLMUnavailableError):
        OpenAIProvider('test-key', 'model', 'http://provider', 1).generate('system', 'user')

def test_provider_error_body_is_not_exposed(monkeypatch):
    monkeypatch.setattr(httpx, 'post', lambda *a, **k: httpx.Response(400, text='private provider details'))
    with pytest.raises(LLMUnavailableError) as error:
        OpenAIProvider('test-key', 'model', 'http://provider', 1).generate('system', 'user')
    assert 'private' not in str(error.value)
