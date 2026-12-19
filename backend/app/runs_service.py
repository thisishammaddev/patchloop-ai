"""Shared run logic for the REST API, the Assistant chatbot, and the MCP server.

One graph and one in-memory runs store, so a run started from the dashboard,
the chatbot, or an MCP client (Claude Desktop, Cursor, ...) is the same run.
"""
import uuid

from . import db
from .guardrails import check_input
from .graph import build_graph

graph = build_graph()
runs: dict[str, dict] = {}


class RunNotFound(Exception):
    pass


def _config(run_id: str, repo: str = "", issue_title: str = "") -> dict:
    # run_name/tags/metadata label the LangSmith trace for this graph run;
    # they are harmless when tracing is off.
    return {
        "configurable": {"thread_id": run_id},
        "run_name": f"issuetopr:{repo or run_id}",
        "tags": ["issuetopr", "langgraph"],
        "metadata": {"run_id": run_id, "repo": repo, "issue_title": issue_title},
    }


def snapshot(run_id: str) -> dict:
    state = graph.get_state(_config(run_id))
    values = dict(state.values)
    values["run_id"] = run_id
    values["next"] = list(state.next)
    if "human_review" in state.next:
        values["status"] = "awaiting_human_review"
    runs[run_id] = values
    db.save_run(values)  # local database history for the custom MCP tools
    return values


def create_run(repo: str, issue_title: str, issue_body: str = "") -> dict:
    # Guardrail layer 1+2: block injection/harmful input, redact secrets
    # before anything reaches the agents or the database.
    issue_title = check_input(issue_title, "issue_title")
    issue_body = check_input(issue_body, "issue_body")
    run_id = uuid.uuid4().hex[:12]
    graph.invoke(
        {
            "run_id": run_id,
            "repo": repo,
            "issue_title": issue_title,
            "issue_body": issue_body,
            "attempts": 0,
            "human_decision": "pending",
            "events": [],
        },
        _config(run_id, repo, issue_title),
    )
    return snapshot(run_id)


def list_runs() -> list[dict]:
    return list(runs.values())


def get_run(run_id: str) -> dict:
    if run_id not in runs:
        raise RunNotFound(run_id)
    return snapshot(run_id)


def resume_run(run_id: str, decision: str, feedback: str = "") -> dict:
    if run_id not in runs:
        raise RunNotFound(run_id)
    known = runs.get(run_id) or {}
    config = _config(run_id, known.get("repo", ""), known.get("issue_title", ""))
    graph.update_state(config, {"human_decision": decision, "human_feedback": feedback})
    graph.invoke(None, config)
    return snapshot(run_id)


def summarize_run(run: dict) -> dict:
    """Compact run view for MCP tools and other agent-facing surfaces.

    The full patch and fetched repo files stay in the REST API/dashboard;
    agent clients get status, verdicts, PR link, and a patch preview.
    """
    patch = run.get("patch") or ""
    return {
        "run_id": run.get("run_id"),
        "repo": run.get("repo"),
        "issue_title": run.get("issue_title"),
        "status": run.get("status"),
        "attempts": run.get("attempts"),
        "test_passed": run.get("test_passed"),
        "review_passed": run.get("review_passed"),
        "pr_url": run.get("pr_url") or None,
        "pr_error": run.get("pr_error") or None,
        "fork_repo": run.get("fork_repo") or None,
        "patch_preview": patch[:2000],
        "events": run.get("events") or [],
    }
