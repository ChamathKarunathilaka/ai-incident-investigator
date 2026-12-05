from datetime import datetime, timezone
import json
import pytest
from app.investigation.llm import DEFAULT_FAKE_RESPONSE
from app.investigation.schema import InvestigationResult
from app.investigation.store import InvestigationStore

def make_result():
    return InvestigationResult(**json.loads(DEFAULT_FAKE_RESPONSE), investigation_id='i', incident_id='a',
        generated_by='fallback', provider='none', model_name=None, created_at=datetime.now(timezone.utc))

def test_nested_mutations_do_not_change_saved_investigation():
    store = InvestigationStore()
    original = make_result()
    store.save(original)
    original.likely_root_cause.service = 'changed'
    found = store.find('i')
    found.recommended_checks.append('changed')
    assert store.find('i').likely_root_cause.service == 'payment-service'
    assert store.find('i').recommended_checks == []

def test_duplicate_id_preserves_original_result():
    store = InvestigationStore()
    original = make_result()
    store.save(original)
    with pytest.raises(ValueError, match='already exists'):
        store.save(original.model_copy(update={'summary': 'overwrite'}))
    assert store.find('i').summary == original.summary
