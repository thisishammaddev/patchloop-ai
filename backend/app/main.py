import hashlib
import hmac
import os
import uuid

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .chat import handle_chat
from .config import CORS_ORIGINS
from .graph import build_graph
from .llm import llm_mode

app = FastAPI(title="IssueToPR AI", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

graph = build_graph()
runs: dict[str, dict] = {}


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


def _snapshot(run_id: str) -> dict:
    config = {"configurable": {"thread_id": run_id}}
    state = graph.get_state(config)
    values = dict(state.values)
    values["run_id"] = run_id
    values["next"] = list(state.next)
    if "human_review" in state.next:
        values["status"] = "awaiting_human_review"
    runs[run_id] = values
    return values


@app.get("/health")
def health():
    return {"status": "ok", "service": "patchloop-api", "llm_mode": llm_mode()}


@app.post("/runs")
def create_run(payload: RunCreate):
    run_id = uuid.uuid4().hex[:12]
    config = {"configurable": {"thread_id": run_id}}
    graph.invoke(
        {
            "run_id": run_id,
            "repo": payload.repo,
            "issue_title": payload.issue_title,
            "issue_body": payload.issue_body,
            "attempts": 0,
            "human_decision": "pending",
            "events": [],
        },
        config,
    )
    return _snapshot(run_id)


@app.get("/runs")
def list_runs():
    return {"runs": list(runs.values())}


@app.get("/runs/{run_id}")
def get_run(run_id: str):
    if run_id not in runs:
        raise HTTPException(status_code=404, detail="Run not found")
    return _snapshot(run_id)


def _resume(run_id: str, decision: str, feedback: str):
    if run_id not in runs:
        raise HTTPException(status_code=404, detail="Run not found")
    config = {"configurable": {"thread_id": run_id}}
    graph.update_state(config, {"human_decision": decision, "human_feedback": feedback})
    graph.invoke(None, config)
    return _snapshot(run_id)


@app.post("/runs/{run_id}/approve")
def approve(run_id: str, payload: HumanDecision | None = None):
    return _resume(run_id, "approved", payload.feedback if payload else "")


@app.post("/runs/{run_id}/request-changes")
def request_changes(run_id: str, payload: HumanDecision | None = None):
    return _resume(run_id, "changes_requested", payload.feedback if payload else "Please revise the patch.")


@app.post("/chat")
def chat(payload: ChatRequest):
    return handle_chat(
        payload.message,
        payload.run_id,
        payload.history,
        runs,
        approve_fn=lambda run_id, feedback="": _resume(run_id, "approved", feedback),
        create_fn=lambda repo, title, body: create_run(
            RunCreate(repo=repo, issue_title=title, issue_body=body)
        ),
        request_changes_fn=lambda run_id, feedback: _resume(
            run_id, "changes_requested", feedback or "Please revise the patch."
        ),
    )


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
    return create_run(RunCreate(repo=repo, issue_title=issue.get("title", "Untitled issue"), issue_body=issue.get("body") or ""))
