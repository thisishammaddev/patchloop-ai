import asyncio

import pytest
from fastapi.testclient import TestClient

from app import agent, db, external_mcp
from app.main import app


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    return tmp_path


def test_local_database_search_and_stats(temp_db):
    db.save_run(
        {
            "run_id": "abc123",
            "repo": "owner/repo",
            "issue_title": "Login 500",
            "status": "awaiting_human_review",
            "attempts": 1,
            "test_passed": True,
            "review_passed": True,
            "pr_url": "",
        }
    )
    db.save_run(
        {
            "run_id": "def456",
            "repo": "owner/other",
            "issue_title": "Crash on save",
            "status": "ready_for_merge",
            "attempts": 2,
            "test_passed": True,
            "review_passed": True,
            "pr_url": "https://github.com/owner/other/pull/1",
        }
    )
    assert [r["run_id"] for r in db.search_runs("login")] == ["abc123"]
    assert len(db.search_runs("")) == 2
    stats = db.run_stats()
    assert stats["total_runs"] == 2
    assert stats["pull_requests_created"] == 1
    assert stats["by_status"]["ready_for_merge"] == 1


def test_external_mcp_read_only_filter():
    assert external_mcp._is_read_only("list_services")
    assert external_mcp._is_read_only("get_service")
    assert external_mcp._is_read_only("query_render_logs")
    assert not external_mcp._is_read_only("create_web_service")
    assert not external_mcp._is_read_only("update_environment_variables")
    assert not external_mcp._is_read_only("trigger_deploy")
    # Sensitive read tools are blocked too (secret values / raw DB access).
    assert not external_mcp._is_read_only("list_environment_variables")
    assert not external_mcp._is_read_only("query_render_postgres")


def test_agent_discovers_both_servers_and_routes_custom(temp_db, monkeypatch):
    monkeypatch.delenv("RENDER_API_KEY", raising=False)
    for name in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    db.save_run(
        {"run_id": "abc123", "repo": "owner/repo", "issue_title": "Login 500",
         "status": "awaiting_human_review", "attempts": 1,
         "test_passed": True, "review_passed": True}
    )

    result = asyncio.run(agent.run_agent("How many runs in total?"))
    assert result["servers"]["custom"]["tools"]  # custom MCP discovered
    assert "search_runs" in result["servers"]["custom"]["tools"]
    assert result["servers"]["external"]["configured"] is False
    assert result["tools_used"][0]["tool"] == "run_stats"
    assert result["tools_used"][0]["server"].startswith("issuetopr")


def test_agent_routes_external_when_configured(temp_db, monkeypatch):
    for name in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RENDER_API_KEY", "rnd_test")

    async def fake_list():
        return [
            {"name": "list_services", "description": "List Render services",
             "input_schema": {"type": "object", "properties": {}}}
        ]

    async def fake_call(name, arguments):
        return {"services": [{"name": "patchloop-api", "status": "live"}]}

    monkeypatch.setattr(external_mcp, "list_external_tools", fake_list)
    monkeypatch.setattr(external_mcp, "call_external_tool", fake_call)

    result = asyncio.run(agent.run_agent("Show my Render services and deploys"))
    assert result["servers"]["external"]["tools"] == ["list_services"]
    assert result["tools_used"][0]["server"].startswith("render")
    assert result["tools_used"][0]["tool"] == "list_services"
    assert "patchloop-api" in result["reply"]


def test_agent_endpoint_requires_bearer_when_key_set(monkeypatch, temp_db):
    monkeypatch.setenv("MCP_API_KEY", "test-secret")
    for name in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "RENDER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    client = TestClient(app)
    assert client.post("/agent", json={"message": "stats?"}).status_code == 401
    ok = client.post(
        "/agent",
        json={"message": "How many runs in total?"},
        headers={"Authorization": "Bearer test-secret"},
    )
    assert ok.status_code == 200
    assert ok.json()["tools_used"][0]["tool"] == "run_stats"


def test_health_reports_database_and_external(monkeypatch, temp_db):
    monkeypatch.delenv("RENDER_API_KEY", raising=False)
    body = TestClient(app).get("/health").json()
    assert body["database"]["type"] == "sqlite"
    assert body["external_mcp"]["server"] == "render"
    assert body["external_mcp"]["configured"] is False
    assert "search_runs" in body["mcp"]["tools"]
