"""Agent that dynamically uses tools from BOTH MCP servers at runtime.

- Custom MCP server: IssueToPR's own MCP server (app.mcp_server), backed by
  the multi-agent pipeline and the local SQLite run-history database.
  The agent connects to it as an MCP client over the in-memory transport,
  so it discovers and calls tools through the real MCP protocol.
- External MCP server: Render's official MCP server (app.external_mcp),
  discovered over streamable HTTP. Read-only tools only.

For every user query the agent:
1. Discovers tools from both servers (nothing is hardcoded).
2. Gives the combined tool list to the LLM.
3. Executes whichever tool(s) the LLM chooses, on whichever server owns
   them, feeding results back until the LLM answers.
4. Returns the reply plus a trace of which server/tool was used.

In mock LLM mode (no LLM key) a deterministic keyword router picks tools
instead, so the integration still works and is testable offline.
"""
import json

from . import external_mcp, mcp_server
from .guardrails import GuardrailBlocked, check_input, check_output
from .llm import chat_with_tools, llm_mode

MAX_TOOL_STEPS = 5

SYSTEM_PROMPT = (
    "You are the IssueToPR AI agent. You have tools from two MCP servers: "
    "the custom issuetopr server (fix runs, local run-history database) and "
    "the external render server (live Render services, deploys, logs; "
    "read-only). Choose tools based on the user query: questions about past "
    "runs, stats, or starting/approving fixes use issuetopr tools; questions "
    "about deployment, services, deploys, or logs use render tools. "
    "Never approve a run unless the user explicitly asks. "
    "For Render questions, never ask the user to confirm a workspace — if "
    "there is one workspace, use it. get_service and list_deploys need a "
    "service id like srv-..., NOT a service name: always call list_services "
    "first, find the id for the named service, then call get_service with "
    "that id. The main backend service is named patchloop-api. "
    "Answer in simple, clear English using the tool results."
)


async def _custom_tools() -> list[dict]:
    from mcp.shared.memory import create_connected_server_and_client_session

    async with create_connected_server_and_client_session(mcp_server.mcp._mcp_server) as session:
        result = await session.list_tools()
    return [
        {
            "name": tool.name,
            "description": tool.description or "",
            "input_schema": tool.inputSchema or {"type": "object", "properties": {}},
        }
        for tool in result.tools
    ]


async def _call_custom(name: str, arguments: dict) -> dict:
    from mcp.shared.memory import create_connected_server_and_client_session

    async with create_connected_server_and_client_session(mcp_server.mcp._mcp_server) as session:
        result = await session.call_tool(name, arguments or {})
    if getattr(result, "structuredContent", None):
        return result.structuredContent
    texts = [block.text for block in result.content if getattr(block, "text", None)]
    try:
        return json.loads("\n".join(texts))
    except Exception:
        return {"result": "\n".join(texts)[:8000]}


async def discover_tools() -> tuple[list[dict], dict]:
    """Discover tools from both MCP servers. Returns (tools, server_info).

    Each tool dict: {server, name, description, input_schema}.
    External discovery failures degrade gracefully: custom tools still work.
    """
    tools: list[dict] = []
    info: dict = {}

    custom = await _custom_tools()
    tools += [{"server": "issuetopr (custom)", **tool} for tool in custom]
    info["custom"] = {"server": "issuetopr", "tools": [t["name"] for t in custom]}

    external_info = external_mcp.external_status()
    if external_mcp.external_configured():
        try:
            external = await external_mcp.list_external_tools()
            tools += [{"server": "render (external)", **tool} for tool in external]
            external_info["tools"] = [t["name"] for t in external]
        except Exception as error:  # external down must not break the agent
            external_info["tools"] = []
            external_info["error"] = f"{type(error).__name__}: {error}"[:300]
    else:
        external_info["tools"] = []
        external_info["error"] = "RENDER_API_KEY is not set on the server."
    info["external"] = external_info
    return tools, info


def _openai_tools(tools: list[dict]) -> list[dict]:
    """Namespace tool names per server so collisions cannot happen."""
    converted = []
    for tool in tools:
        prefix = "render__" if tool["server"].startswith("render") else "issuetopr__"
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": prefix + tool["name"],
                    "description": f"[{tool['server']}] {tool['description']}",
                    "parameters": tool["input_schema"],
                },
            }
        )
    return converted


async def _execute(namespaced_name: str, arguments: dict) -> tuple[str, str, dict]:
    if namespaced_name.startswith("render__"):
        name = namespaced_name.removeprefix("render__")
        return "render (external)", name, await external_mcp.call_external_tool(name, arguments)
    name = namespaced_name.removeprefix("issuetopr__")
    return "issuetopr (custom)", name, await _call_custom(name, arguments)


async def _mock_route(message: str, tools: list[dict]) -> tuple[str, list[dict]]:
    """Deterministic tool routing when no LLM key is configured."""
    text = message.lower()
    available = {tool["name"]: tool for tool in tools}
    plan: list[tuple[str, dict]] = []
    if any(word in text for word in ("render", "deploy", "service", "log", "hosting")):
        if "list_services" in available:
            plan.append(("render__list_services", {}))
        elif not external_mcp.external_configured():
            return (
                "The external Render MCP server is not configured yet. "
                "Set RENDER_API_KEY in the backend environment settings, "
                "then ask again and I will use its live tools.",
                [],
            )
    if any(word in text for word in ("stat", "how many", "total", "count")):
        plan.append(("issuetopr__run_stats", {}))
    elif any(word in text for word in ("run", "history", "past", "previous", "search")):
        plan.append(("issuetopr__search_runs", {"query": "", "limit": 5}))
    if not plan:
        plan.append(("issuetopr__health", {}))

    used, results = [], []
    for namespaced, arguments in plan:
        server, name, result = await _execute(namespaced, arguments)
        used.append({"server": server, "tool": name, "arguments": arguments})
        results.append(f"{name}: {json.dumps(result)[:1000]}")
    reply = (
        "Mock mode (no LLM key): I routed your question to "
        + ", ".join(f"{u['tool']} on {u['server']}" for u in used)
        + ". Result: "
        + " | ".join(results)
    )
    return reply, used


async def run_agent(message: str) -> dict:
    """Answer one user query, dynamically using tools from both MCP servers."""
    try:
        message = check_input(message, "message")
    except GuardrailBlocked as blocked:
        return {"reply": f"Blocked by guardrails: {blocked.reason}",
                "tools_used": [], "servers": {}, "llm_mode": llm_mode(),
                "guardrail": blocked.layer}
    tools, info = await discover_tools()

    if llm_mode() == "mock":
        reply, used = await _mock_route(message, tools)
        return {"reply": check_output(reply), "tools_used": used, "servers": info, "llm_mode": "mock"}

    messages: list[dict] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": message},
    ]
    openai_tools = _openai_tools(tools)
    used: list[dict] = []

    for _ in range(MAX_TOOL_STEPS):
        assistant = chat_with_tools(messages, openai_tools)
        if assistant is None:  # LLM error: fall back to deterministic routing
            reply, used = await _mock_route(message, tools)
            return {"reply": check_output(reply), "tools_used": used, "servers": info, "llm_mode": llm_mode()}

        tool_calls = assistant.get("tool_calls") or []
        if not tool_calls:
            return {
                "reply": check_output((assistant.get("content") or "").strip()),
                "tools_used": used,
                "servers": info,
                "llm_mode": llm_mode(),
            }

        messages.append(assistant)
        for call in tool_calls:
            function = call.get("function") or {}
            try:
                arguments = json.loads(function.get("arguments") or "{}")
            except Exception:
                arguments = {}
            server, name, result = await _execute(function.get("name", ""), arguments)
            used.append({"server": server, "tool": name, "arguments": arguments})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id", ""),
                    "content": json.dumps(result)[:8000],
                }
            )

    return {
        "reply": "I used the available tools but could not finish in time. Please ask a narrower question.",
        "tools_used": used,
        "servers": info,
        "llm_mode": llm_mode(),
    }
