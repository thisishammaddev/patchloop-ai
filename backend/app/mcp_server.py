"""IssueToPR AI as an MCP (Model Context Protocol) server.

Any MCP client — Claude Desktop, Cursor, VS Code, another agent — can drive
the same multi-agent fix pipeline the dashboard uses:

- start_run(repo, issue_title, issue_body): agents analyze, fix, test, review
- get_run(run_id) / list_runs(): check status and results
- approve_run(run_id): human approval; only then is a pull request created
- request_changes(run_id, feedback): send the fix back to the Developer agent
- search_runs(query, limit): search run history in the local SQLite database
- run_stats(): aggregate counts from the local database
- health(): service + LLM mode

This is the project's CUSTOM MCP server: its tools are backed by the
multi-agent pipeline and a local SQLite database (app.db).

Transports:
- stdio (local):  python -m app.mcp_server
- streamable HTTP: mounted at /mcp by app.main, bearer-token protected.
  The HTTP endpoint only serves tools when MCP_API_KEY is set in the
  environment, and every request must send it as "Authorization: Bearer".
  The key is read from the environment only; it is never logged or returned.
"""
import hmac
import os

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from . import db, runs_service
from .guardrails import GuardrailBlocked
from .llm import llm_mode

mcp = FastMCP(
    "issuetopr",
    instructions=(
        "IssueToPR AI converts a GitHub bug issue into a tested, human-approved "
        "pull request. Use start_run to begin a fix, get_run to check it, and "
        "approve_run only when the human has reviewed the patch. Nothing merges "
        "by itself; approval creates the pull request for a human to merge."
    ),
    stateless_http=True,
    streamable_http_path="/mcp",
    # Remote endpoint: the MCP_API_KEY bearer token is the guard (no cookies,
    # so browser DNS-rebinding does not apply). Without this, the SDK only
    # accepts localhost Host headers and rejects the deployed domain.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)

TOOL_NAMES = [
    "start_run",
    "get_run",
    "list_runs",
    "approve_run",
    "request_changes",
    "search_runs",
    "run_stats",
    "health",
]


@mcp.tool()
def start_run(repo: str, issue_title: str, issue_body: str = "") -> dict:
    """Start a fix run for a GitHub issue.

    repo is "owner/repo" or a GitHub repo URL. The agents analyze the issue,
    investigate the code, write a fix, test it, and review it, then pause for
    human approval. Returns the run summary with status awaiting_human_review
    when the fix is ready for a human to check.
    """
    try:
        run = runs_service.create_run(repo, issue_title, issue_body)
    except GuardrailBlocked as blocked:
        return {"error": f"Blocked by guardrails: {blocked.reason}"}
    return runs_service.summarize_run(run)


@mcp.tool()
def get_run(run_id: str) -> dict:
    """Get one run by id: status, test/review verdicts, patch preview, PR link."""
    try:
        return runs_service.summarize_run(runs_service.get_run(run_id))
    except runs_service.RunNotFound:
        return {"error": f"Run {run_id} not found"}


@mcp.tool()
def list_runs() -> dict:
    """List all runs known to this server, newest state first-class per run."""
    return {"runs": [runs_service.summarize_run(run) for run in runs_service.list_runs()]}


def _decide(run_id: str, decision: str, feedback: str) -> dict:
    try:
        run = runs_service.get_run(run_id)
    except runs_service.RunNotFound:
        return {"error": f"Run {run_id} not found"}
    if run.get("status") != "awaiting_human_review":
        return {
            "error": (
                f"Run {run_id} is '{run.get('status')}', not awaiting human review. "
                "Only a run waiting for review can be approved or sent back."
            )
        }
    return runs_service.summarize_run(runs_service.resume_run(run_id, decision, feedback))


@mcp.tool()
def approve_run(run_id: str, feedback: str = "") -> dict:
    """Approve a run that is awaiting human review.

    This is the human approval step: after it, a real pull request is created
    (when PR creation is enabled) for a human to merge. Only call this when
    the human has actually reviewed the patch.
    """
    return _decide(run_id, "approved", feedback)


@mcp.tool()
def request_changes(run_id: str, feedback: str) -> dict:
    """Send a run awaiting review back to the Developer agent with feedback."""
    return _decide(run_id, "changes_requested", feedback or "Please revise the patch.")


@mcp.tool()
def search_runs(query: str = "", limit: int = 20) -> dict:
    """Search run history in the local database.

    Matches repo, issue title, status, or run id. Empty query returns the
    most recent runs. History survives backend restarts (SQLite).
    """
    return {"runs": db.search_runs(query, limit)}


@mcp.tool()
def run_stats() -> dict:
    """Aggregate statistics from the local run-history database."""
    return db.run_stats()


@mcp.tool()
def health() -> dict:
    """Service health: status, LLM mode, and how many runs are in memory."""
    return {"status": "ok", "service": "issuetopr-mcp", "llm_mode": llm_mode(), "runs": len(runs_service.runs)}


def http_enabled() -> bool:
    return bool(os.getenv("MCP_API_KEY", "").strip())


class _BearerAuthApp:
    """ASGI wrapper: MCP over HTTP requires the MCP_API_KEY bearer token."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") != "/mcp":
            # Mounted at the root so /mcp matches directly; anything else that
            # falls through the REST routes is a plain 404.
            await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, send)
            return
        if scope.get("type") == "http" and scope.get("method") == "GET":
            # Browsers land here; MCP itself is POST-only. Explain instead of
            # a bare 401. Tool names are already public via /health.
            await JSONResponse(
                {
                    "service": "issuetopr-mcp",
                    "transport": "streamable-http",
                    "message": (
                        "This is an MCP endpoint, not a web page. MCP clients connect "
                        "with POST and an 'Authorization: Bearer <MCP_API_KEY>' header."
                    ),
                    "tools": TOOL_NAMES,
                }
            )(scope, receive, send)
            return
        if scope.get("type") == "http":
            key = os.getenv("MCP_API_KEY", "").strip()
            if not key:
                response = JSONResponse(
                    {"error": "MCP HTTP endpoint is disabled. Set MCP_API_KEY in the server environment to enable it."},
                    status_code=503,
                )
                await response(scope, receive, send)
                return
            headers = dict(scope.get("headers") or [])
            presented = headers.get(b"authorization", b"").decode("latin-1")
            if not hmac.compare_digest(presented, f"Bearer {key}"):
                response = JSONResponse({"error": "Unauthorized"}, status_code=401)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def http_app():
    """Streamable-HTTP MCP app for mounting in FastAPI at /mcp."""
    return _BearerAuthApp(mcp.streamable_http_app())


if __name__ == "__main__":
    mcp.run(transport="stdio")
