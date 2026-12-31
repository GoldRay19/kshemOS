def test_database_pool_health_reports_connection_metrics(tmp_path, monkeypatch):
    from app.services import persistence

    database = tmp_path / "pool-health.db"
    monkeypatch.setenv("PERSISTENCE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    persistence.reset_engine_cache()

    try:
        engine = persistence.get_engine()

        with engine.connect():
            health = persistence.get_pool_health()

        assert "active_connections" in health
        assert "idle_connections" in health
        assert "checkout_wait_ms" in health
        assert health["checkout_wait_ms"]["count"] >= 1
        assert isinstance(health["exhausted"], bool)
    finally:
        persistence.reset_engine_cache()
