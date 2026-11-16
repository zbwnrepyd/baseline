from fastapi.testclient import TestClient

from baseline.api.server import create_app
from baseline.domain.ports import Repository
from baseline.services.commands import CommandService
from baseline.store.sqlite import SQLiteRepository


class RepositoryPortOnly:
    """Expose the declared port, so accidental SQLite-specific access fails."""

    def __init__(self, wrapped):
        self._wrapped = wrapped

    def __getattr__(self, name):
        if name.startswith("_") or name not in Repository.__dict__:
            raise AttributeError(name)
        return getattr(self._wrapped, name)


def test_database_path_switch_preserves_and_isolates_data(tmp_path, monkeypatch):
    first_path = tmp_path / "first.sqlite3"
    second_path = tmp_path / "second.sqlite3"
    monkeypatch.setenv("BASELINE_DB_PATH", str(first_path))
    with TestClient(create_app()) as first:
        response = first.post("/api/documents", json={"title": "库一", "text": "第一份资料"})
        assert response.status_code == 201
        first_id = response.json()["id"]

    monkeypatch.setenv("BASELINE_DB_PATH", str(second_path))
    with TestClient(create_app()) as second:
        assert second.get("/api/documents").json() == []
        assert second.get(f"/api/documents/{first_id}").status_code == 404
        response = second.post("/api/documents", json={"title": "库二", "text": "第二份资料"})
        assert response.status_code == 201

    monkeypatch.setenv("BASELINE_DB_PATH", str(first_path))
    with TestClient(create_app()) as reopened:
        assert [doc["id"] for doc in reopened.get("/api/documents").json()] == [first_id]


def test_processing_and_http_need_only_repository_port(tmp_path, monkeypatch):
    import baseline.api.server as api

    port = RepositoryPortOnly(SQLiteRepository(tmp_path / "injected.sqlite3"))

    def unexpected_default_repository(*args, **kwargs):
        raise AssertionError("an injected repository must not open the default database")

    monkeypatch.setattr(api, "SQLiteRepository", unexpected_default_repository)
    summary = CommandService(port).demo()
    assert summary == {
        "mode": "fixture", "document_count": 4, "claim_count": 8,
        "case_count": 4, "pattern_count": 1, "active_count": 1,
    }
    with TestClient(create_app(repository=port)) as client:
        pattern = client.get("/api/patterns").json()[0]
        assert pattern["status"] == "active"
        case_id = pattern["case_links"][0]["case_id"]
        case = client.get(f"/api/cases/{case_id}").json()
        evidence = client.get(f"/api/evidence/{case['action_claim_ids'][0]}")
        assert evidence.status_code == 200
        assert client.get(f"/api/documents/{evidence.json()['document_id']}").status_code == 200
        assert all(check["passed"] for check in pattern["promotion_checks"])
