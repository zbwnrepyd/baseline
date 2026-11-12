def test_init_creates_database_and_is_repeatable(tmp_path, monkeypatch):
    from baseline.cli import main

    path = tmp_path / "data" / "baseline.sqlite3"
    monkeypatch.setenv("BASELINE_DB_PATH", str(path))
    assert main(["init"]) == 0
    assert main(["init"]) == 0
    assert path.exists()
