from concurrent.futures import ThreadPoolExecutor
import pytest
from app.ml.prediction_store import InMemoryPredictionStore

def test_saved_snapshot_cannot_be_mutated_by_callers():
    store = InMemoryPredictionStore()
    record = {'prediction_id': 'p', 'features': {'x': [1]}}
    store.save(record)
    record['features']['x'].append(2)
    found = store.find('p')
    found['features']['x'].append(3)
    assert store.find('p')['features']['x'] == [1]

def test_concurrent_duplicate_saves_have_one_winner():
    store = InMemoryPredictionStore()
    def save(_):
        try:
            store.save({'prediction_id': 'p'})
            return True
        except ValueError:
            return False
    with ThreadPoolExecutor(max_workers=8) as executor:
        assert sum(executor.map(save, range(32))) == 1
