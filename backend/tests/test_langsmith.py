from fastapi.testclient import TestClient

from app.main import app
from app.tracing import configure_langsmith, langsmith_enabled


def test_disabled_without_key():
    env = {}
    assert langsmith_enabled(env) is False
    assert configure_langsmith(env) == {"enabled": False, "project": None}
    assert env == {}  # nothing written when disabled


def test_enabled_with_key_mirrors_env_names():
    env = {"LANGSMITH_API_KEY": "lsv2_test"}
    status = configure_langsmith(env)
    assert status == {"enabled": True, "project": "issuetopr-ai"}
    assert env["LANGSMITH_TRACING"] == "true"
    assert env["LANGCHAIN_TRACING_V2"] == "true"
    assert env["LANGCHAIN_API_KEY"] == "lsv2_test"
    assert env["LANGSMITH_PROJECT"] == "issuetopr-ai"
    assert "lsv2_test" not in str(status)  # status never carries the key


def test_old_langchain_names_and_custom_project():
    env = {"LANGCHAIN_API_KEY": "lsv2_old", "LANGSMITH_PROJECT": "my-project"}
    status = configure_langsmith(env)
    assert status == {"enabled": True, "project": "my-project"}
    assert env["LANGSMITH_API_KEY"] == "lsv2_old"


def test_explicit_off_wins_over_key():
    env = {"LANGSMITH_API_KEY": "lsv2_test", "LANGSMITH_TRACING": "false"}
    assert langsmith_enabled(env) is False
    assert configure_langsmith(env)["enabled"] is False


def test_health_reports_langsmith_without_key(monkeypatch):
    for name in ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    body = TestClient(app).get("/health").json()
    assert body["langsmith"] == {"enabled": False, "project": None}
