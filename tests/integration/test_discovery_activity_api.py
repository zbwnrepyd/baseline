import sqlite3

import pytest
from fastapi.testclient import TestClient

from baseline.api.server import create_app
from baseline.discovery import discover
from baseline.domain.models import new_id
from baseline.services.commands import CommandService
from baseline.services.demo import DemoEmbedder, DemoReviewer
from baseline.store.sqlite import SQLiteRepository


def test_completed_run_api_is_persistent_mode_scoped_and_omits_internal_snapshots(tmp_path):
    path = tmp_path / 'db.sqlite'
    repo = SQLiteRepository(path)
    client = TestClient(create_app(repository=repo))
    assert client.get('/api/discovery-runs').json()['items'] == []
    CommandService(repo).demo()
    fixture = client.get('/api/discovery-runs', params={'mode': 'fixture'}).json()
    assert fixture['total'] == 1
    assert fixture['items'][0]['new_count'] == 1
    assert 'snapshots' not in fixture['items'][0]
    assert 'witnesses' not in fixture['items'][0]['changes'][0]['pattern']
    assert client.get('/api/discovery-runs').json()['total'] == 0
    discover(repo, DemoEmbedder(), DemoReviewer(), mode='live')
    live = TestClient(create_app(repository=SQLiteRepository(path))).get('/api/discovery-runs').json()
    assert live['total'] == 1 and live['items'][0]['mode'] == 'live'
    assert live['items'][0]['new_count'] == live['items'][0]['updated_count'] == 0
    assert live['items'][0]['unchanged_count'] == 1
    discover(repo, DemoEmbedder(), DemoReviewer(), mode='live')
    page = client.get('/api/discovery-runs', params={'limit': 1}).json()
    assert page['total'] == 2 and page['has_more']
    assert client.get('/api/discovery-runs', params={'offset': 1}).json()['items'][0]['id'] == live['items'][0]['id']


def test_completed_run_write_failure_rolls_back_patterns_and_latest_run(tmp_path):
    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    CommandService(repo).demo()
    previous = repo.latest_discovery_run('fixture')
    pattern = repo.list_patterns()[0]
    changed = pattern.model_copy(update={'name': '不应写入', 'version': pattern.version + 1})
    run = previous.model_copy(update={'id': new_id()})
    with sqlite3.connect(repo.path) as db:
        db.executescript("CREATE TRIGGER reject_run BEFORE INSERT ON discovery_runs BEGIN SELECT RAISE(ABORT,'run write failed'); END;")
    with pytest.raises(sqlite3.IntegrityError, match='run write failed'):
        repo.save_patterns([changed], expected_revision=repo.discovery_revision(), completed_run=run)
    assert repo.get_pattern(pattern.id) == pattern
    assert repo.latest_discovery_run('fixture') == previous


def test_successful_empty_discovery_is_a_completed_run(tmp_path):
    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    assert discover(repo, DemoEmbedder(), DemoReviewer(), mode='live') == []
    run = repo.latest_discovery_run('live')
    assert run is not None
    assert run.pattern_ids == run.changes == []
    assert run.new_count == run.updated_count == run.retired_count == 0
