import contextlib
import hashlib
import hmac
import os

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from . import db, external_mcp, mcp_server, runs_service
from .agent import run_agent
from .chat import handle_chat
from .guardrails import GuardrailBlocked, check_input, check_output, check_rate_limit, guardrails_status
from .config import CORS_ORIGINS
from .llm import llm_mode
from .tracing import configure_langsmith, langsmith_status

configure_langsmith()


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    # The MCP streamable-HTTP session manager must run for the app's lifetime.
    async with mcp_server.mcp.session_manager.run():
        yield


app = FastAPI(title="IssueToPR AI", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)

graph = runs_service.graph
runs = runs_service.runs


class RunCreate(BaseModel):
    repo: str = "owner/repo"
    issue_title: str
    issue_body: str = ""


class HumanDecision(BaseModel):
    feedback: str = ""


class ChatRequest(BaseModel):
    message: str
    run_id: str | None = None
    history: list | None = None


class AgentRequest(BaseModel):
    message: str


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "patchloop-api",
        "llm_mode": llm_mode(),
        "mcp": {
            "endpoint": "/mcp",
            "http_enabled": mcp_server.http_enabled(),
            "tools": mcp_server.TOOL_NAMES,
        },
        "langsmith": langsmith_status(),
        "database": {"type": "sqlite", "runs_stored": db.run_stats()["total_runs"]},
        "external_mcp": external_mcp.external_status(),
        "guardrails": guardrails_status(),
    }


def _guard(bucket: str, request: Request):
    client = request.client.host if request.client else "unknown"
    try:
        check_rate_limit(bucket, client)
    except GuardrailBlocked as blocked:
        raise HTTPException(status_code=429, detail=blocked.reason)


@app.post("/runs")
def create_run(payload: RunCreate, request: Request):
    _guard("runs", request)
    try:
        return runs_service.create_run(payload.repo, payload.issue_title, payload.issue_body)
    except GuardrailBlocked as blocked:
        raise HTTPException(status_code=400, detail=f"Blocked by guardrails: {blocked.reason}")


@app.get("/runs")
def list_runs():
    return {"runs": runs_service.list_runs()}


@app.get("/runs/{run_id}")
def get_run(run_id: str):
    try:
        return runs_service.get_run(run_id)
    except runs_service.RunNotFound:
        raise HTTPException(status_code=404, detail="Run not found")


def _resume(run_id: str, decision: str, feedback: str):
    try:
        return runs_service.resume_run(run_id, decision, feedback)
    except runs_service.RunNotFound:
        raise HTTPException(status_code=404, detail="Run not found")


@app.post("/runs/{run_id}/approve")
def approve(run_id: str, payload: HumanDecision | None = None):
    return _resume(run_id, "approved", payload.feedback if payload else "")


@app.post("/runs/{run_id}/request-changes")
def request_changes(run_id: str, payload: HumanDecision | None = None):
    return _resume(run_id, "changes_requested", payload.feedback if payload else "Please revise the patch.")


@app.post("/chat")
def chat(payload: ChatRequest, request: Request):
    _guard("chat", request)
    try:
        message = check_input(payload.message, "message")
    except GuardrailBlocked as blocked:
        return {"reply": f"Blocked by guardrails: {blocked.reason}", "action": None}
    result = handle_chat(
        message,
        payload.run_id,
        payload.history,
        runs,
        approve_fn=lambda run_id, feedback="": _resume(run_id, "approved", feedback),
        create_fn=lambda repo, title, body: runs_service.create_run(repo, title, body),
        request_changes_fn=lambda run_id, feedback: _resume(
            run_id, "changes_requested", feedback or "Please revise the patch."
        ),
    )
    if isinstance(result, dict) and result.get("reply"):
        result["reply"] = check_output(result["reply"])
    return result


@app.post("/agent")
async def agent(payload: AgentRequest, request: Request, authorization: str | None = Header(default=None)):
    """Agent with dynamic tool access to BOTH MCP servers.

    Discovers tools at runtime from the custom IssueToPR MCP server
    (pipeline + local database) and the external Render MCP server
    (read-only), then lets the LLM choose tools per query.
    Bearer-protected with MCP_API_KEY when that secret is set, because
    the agent can read deployment data through the external server.
    """
    key = os.getenv("MCP_API_KEY", "").strip()
    if key and not hmac.compare_digest(authorization or "", f"Bearer {key}"):
        raise HTTPException(status_code=401, detail="Unauthorized")
    _guard("agent", request)
    return await run_agent(payload.message)


@app.post("/webhooks/github")
async def github_webhook(request: Request, x_hub_signature_256: str | None = Header(default=None)):
    body = await request.body()
    secret = os.getenv("GITHUB_WEBHOOK_SECRET", "")
    if secret:
        expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        if not x_hub_signature_256 or not hmac.compare_digest(expected, x_hub_signature_256):
            raise HTTPException(status_code=401, detail="Invalid webhook signature")
    payload = await request.json()
    issue = payload.get("issue") or {}
    if payload.get("action") not in {"opened", "reopened"} or not issue:
        return {"status": "ignored"}
    repo = (payload.get("repository") or {}).get("full_name", "owner/repo")
    return runs_service.create_run(repo, issue.get("title", "Untitled issue"), issue.get("body") or "")


# MCP (Model Context Protocol) endpoint for agent clients; bearer-protected,
# and only enabled when MCP_API_KEY is set in the environment. Mounted last,
# at the root, so POST /mcp matches directly (no trailing-slash redirect)
# and every REST route above takes precedence.
app.mount("/", mcp_server.http_app())
