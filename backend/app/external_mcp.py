"""External MCP server integration: Render's official MCP server.

The agent connects to Render's hosted MCP server
(https://mcp.render.com/mcp, streamable HTTP, bearer RENDER_API_KEY) as an
MCP *client*, discovers its tools at runtime, and can call them alongside
the custom IssueToPR MCP tools. Render fits this project because the
backend itself is deployed on Render: the agent can answer questions like
"is my backend service healthy?", "what was the last deploy?", or "show
recent logs" using live Render data.

Safety: only read-only Render tools are exposed to the agent
(list_*, get_*, query_*). Write tools (create service, update env vars,
trigger deploy, ...) are filtered out, so the agent can observe the
deployment but never change it.

The API key is read from the RENDER_API_KEY environment variable only;
it is never logged or returned. Use a read-only Render API key.
"""
import os

DEFAULT_URL = "https://mcp.render.com/mcp"
READ_ONLY_PREFIXES = ("list_", "get_", "query_")
# Read-only by name but sensitive: env var values can contain secrets, and
# arbitrary Postgres queries can read application data. Never expose these.
BLOCKED_TOOLS = {"list_environment_variables", "query_render_postgres"}


def external_url() -> str:
    return os.getenv("RENDER_MCP_URL", "").strip() or DEFAULT_URL


def external_configured() -> bool:
    return bool(os.getenv("RENDER_API_KEY", "").strip())


def external_status() -> dict:
    return {
        "server": "render",
        "url": external_url(),
        "configured": external_configured(),
        "access": "read-only tools only (list_*, get_*, query_*)",
    }


def _is_read_only(tool_name: str) -> bool:
    return tool_name.startswith(READ_ONLY_PREFIXES) and tool_name not in BLOCKED_TOOLS


async def _session():
    """Open an MCP client session to the Render MCP server."""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    headers = {"Authorization": f"Bearer {os.environ['RENDER_API_KEY'].strip()}"}
    return streamablehttp_client(external_url(), headers=headers), ClientSession


async def list_external_tools() -> list[dict]:
    """Discover Render MCP tools at runtime (read-only subset)."""
    if not external_configured():
        return []
    transport, ClientSession = await _session()
    async with transport as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.list_tools()
    return [
        {
            "name": tool.name,
            "description": tool.description or "",
            "input_schema": tool.inputSchema or {"type": "object", "properties": {}},
        }
        for tool in result.tools
        if _is_read_only(tool.name)
    ]


async def call_external_tool(name: str, arguments: dict) -> dict:
    """Call one read-only Render MCP tool and return its result as data."""
    if not external_configured():
        return {"error": "Render MCP is not configured. Set RENDER_API_KEY on the server."}
    if not _is_read_only(name):
        return {"error": f"Tool {name} is not read-only and is blocked for the agent."}
    transport, ClientSession = await _session()
    async with transport as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, arguments or {})
    if getattr(result, "structuredContent", None):
        return result.structuredContent
    texts = [block.text for block in result.content if getattr(block, "text", None)]
    return {"result": "\n".join(texts)[:8000]}
