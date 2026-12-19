import asyncio
import json

from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

from app import mcp_server
from app.main import app

EXPECTED_TOOLS = {
    "start_run",
    "get_run",
    "list_runs",
    "approve_run",
    "request_changes",
    "search_runs",
    "run_stats",
    "health",
}


def _payload(result):
    if result.structuredContent:
        return result.structuredContent
    return json.loads(result.content[0].text)


def test_mcp_tools_over_protocol():
    async def scenario():
        async with create_connected_server_and_client_session(mcp_server.mcp._mcp_server) as session:
            tools = await session.list_tools()
            assert {t.name for t in tools.tools} == EXPECTED_TOOLS

            health = _payload(await session.call_tool("health", {}))
            assert health["status"] == "ok"

            run = _payload(
                await session.call_tool(
                    "start_run",
                    {"repo": "owner/repo", "issue_title": "Login 500", "issue_body": "Expected 401"},
                )
            )
            assert run["status"] == "awaiting_human_review"
            assert run["test_passed"] is True
            assert run["review_passed"] is True

            approved = _payload(await session.call_tool("approve_run", {"run_id": run["run_id"]}))
            assert approved["status"] == "ready_for_merge"
            assert "dry-run" in approved["pr_url"]

            # Guard: a finished run cannot be approved again.
            again = _payload(await session.call_tool("approve_run", {"run_id": run["run_id"]}))
            assert "error" in again

            missing = _payload(await session.call_tool("get_run", {"run_id": "nope"}))
            assert "error" in missing

    asyncio.run(scenario())


def test_health_and_mcp_http_auth(monkeypatch):
    # One TestClient context for both checks: the MCP session manager's
    # lifespan can only run once per process instance.
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1.0"},
        },
    }
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}

    with TestClient(app) as client:
        body = client.get("/health").json()
        assert body["mcp"]["endpoint"] == "/mcp"
        assert set(body["mcp"]["tools"]) == EXPECTED_TOOLS
        assert isinstance(body["mcp"]["http_enabled"], bool)

        monkeypatch.delenv("MCP_API_KEY", raising=False)
        assert client.post("/mcp", json=init, headers=headers).status_code == 503

        monkeypatch.setenv("MCP_API_KEY", "test-key")
        assert client.post("/mcp", json=init, headers=headers).status_code == 401
        wrong = {**headers, "Authorization": "Bearer wrong"}
        assert client.post("/mcp", json=init, headers=wrong).status_code == 401

        ok = client.post("/mcp", json=init, headers={**headers, "Authorization": "Bearer test-key"})
        assert ok.status_code == 200
        data = json.loads(ok.text.split("data: ", 1)[1]) if "data: " in ok.text else ok.json()
        assert data["result"]["serverInfo"]["name"] == "issuetopr"
