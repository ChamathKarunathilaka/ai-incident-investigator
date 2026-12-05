import httpx
import pytest
from app.investigation.incident_client import IncidentClient, IncidentServiceUnavailableError

@pytest.mark.parametrize('payload', [{}, {'id': 'bad'}])
def test_malformed_incident_is_classified(monkeypatch, payload):
    monkeypatch.setattr(httpx, 'get', lambda *a, **kw: httpx.Response(200, json=payload))
    with pytest.raises(IncidentServiceUnavailableError, match='malformed'):
        IncidentClient('http://backend', 1).get_incident('id')

def test_identifier_is_a_single_path_segment(monkeypatch):
    seen = []
    def get(url, **kwargs):
        seen.append(url)
        return httpx.Response(200, text='invalid json')
    monkeypatch.setattr(httpx, 'get', get)
    with pytest.raises(IncidentServiceUnavailableError):
        IncidentClient('http://backend', 1).get_incident('../other?x=1')
    assert seen == ['http://backend/api/incidents/..%2Fother%3Fx%3D1']
