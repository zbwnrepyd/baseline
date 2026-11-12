def test_init_creates_database_and_is_repeatable(tmp_path, monkeypatch):
    from baseline.cli import main

    path = tmp_path / "data" / "baseline.sqlite3"
    monkeypatch.setenv("BASELINE_DB_PATH", str(path))
    assert main(["init"]) == 0
    assert main(["init"]) == 0
    assert path.exists()


def test_serve_api_uses_configured_host_and_port(tmp_path, monkeypatch):
    import uvicorn

    from baseline.cli import main

    monkeypatch.setenv("BASELINE_DB_PATH", str(tmp_path / "baseline.sqlite3"))
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: calls.append((app, kwargs)))
    assert main(["serve-api", "--port", "8765"]) == 0
    assert calls[0][1] == {"host": "127.0.0.1", "port": 8765}
