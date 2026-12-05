import pytest
from app.db import postgres_connection_settings

@pytest.mark.parametrize('value', ['0', '-1', '65536'])
def test_invalid_port(monkeypatch, value):
    monkeypatch.setenv('POSTGRES_PORT', value)
    with pytest.raises(ValueError, match='POSTGRES_PORT'):
        postgres_connection_settings()

@pytest.mark.parametrize('name', ['POSTGRES_HOST', 'POSTGRES_DB', 'POSTGRES_USER'])
def test_blank_connection_fields(monkeypatch, name):
    monkeypatch.setenv(name, ' ')
    monkeypatch.setenv('POSTGRES_PASSWORD', 'secret-never-in-error')
    with pytest.raises(ValueError) as error:
        postgres_connection_settings()
    assert 'secret-never-in-error' not in str(error.value)
