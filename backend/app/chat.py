"""Context-aware assistant chat for the PatchLoop dashboard.

The chat answers questions using the live state of the project (the
selected run, recent runs, and a short project summary) and can carry
out three actions the user asks for in plain words: approve a run,
request changes on a run, and start a new run.

No secrets are ever included in the context or returned by this
module: tokens and API keys live only in environment variables and
are never read here.
"""
import json
import re

from .llm import generate, llm_mode

PROJECT_SUMMARY = (
    "IssueToPR AI is a multi-agent AI dev team that turns a GitHub bug "
    "issue into a tested, human-approved pull request. The user pastes a "
    "repository (owner/repo) and a short issue title and description, then "
    "six agents work in order: Issue Analyst reads the bug and writes what "
    "'fixed' means; Planner makes a step-by-step plan; Code Investigator "
    "reads the real repository files on GitHub and finds the buggy file; "
    "Developer writes the fixed file; Tester checks the fix; Code Reviewer "
    "checks safety and secret leaks. A human reviewer (the user) must "
    "approve before anything goes to GitHub. After approval, for the user's "
    "own repo IssueToPR creates a branch and opens a real pull request; "
    "for someone else's public repo it first forks the repo into the user's "
    "account, fixes the fork, and opens a cross-repo pull request. "
    "If tests fail, the Developer retries up to 3 attempts."
)

MAX_HISTORY = 20
MAX_CONTEXT_CHARS = 12000

chat_history: dict[str, list[dict]] = {}


def _truncate(text, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "\n... (truncated)"


def _run_summary(run: dict) -> str:
    lines = [
        f"Run ID: {run.get('run_id', '')}",
        f"Repository: {run.get('repo', '')}",
        f"Issue: {run.get('issue_title', '')}",
        f"Issue body: {_truncate(run.get('issue_body', ''), 500)}",
        f"Status: {run.get('status', '')}",
        f"Attempts: {run.get('attempts', 0)}",
        f"Tests passed: {run.get('test_passed')}",
        f"Test result: {_truncate(run.get('test_result', ''), 400)}",
        f"Review passed: {run.get('review_passed')}",
        f"Review: {_truncate(run.get('review', ''), 400)}",
        f"PR URL: {run.get('pr_url') or 'none yet'}",
        f"PR error: {run.get('pr_error') or 'none'}",
        f"Fork: {run.get('fork_repo') or 'none (same-repo flow)'}",
        f"Analysis: {_truncate(run.get('analysis', ''), 800)}",
        f"Plan: {_truncate(run.get('plan', ''), 800)}",
        f"Investigation: {_truncate(run.get('investigation', ''), 800)}",
        f"Patch/diff: {_truncate(run.get('patch', ''), 2000)}",
    ]
    events = run.get("events") or []
    if events:
        lines.append("Recent agent events:")
        for event in events[-8:]:
            lines.append(f"  - {event.get('agent', '')}: {event.get('message', '')}")
    return "\n".join(lines)


def build_chat_context(run_id: str | None, runs: dict) -> str:
    """Plain-text context for the chat model. Never contains secrets."""
    parts = [
        "PROJECT SUMMARY:",
        PROJECT_SUMMARY,
        f"Backend LLM mode: {llm_mode()}",
    ]
    selected = runs.get(run_id) if run_id else None
    if selected:
        parts.append("\nSELECTED RUN (the run the user is looking at):")
        parts.append(_run_summary(selected))
    else:
        parts.append("\nSELECTED RUN: none. The user has not selected a run yet.")
    others = [r for r in runs.values() if not selected or r.get("run_id") != selected.get("run_id")]
    if others:
        parts.append("\nRECENT RUNS:")
        for run in list(others)[-5:]:
            parts.append(
                f"  - {run.get('run_id', '')} | {run.get('repo', '')} | "
                f"{run.get('issue_title', '')} | status {run.get('status', '')} | "
                f"PR {run.get('pr_url') or 'none'}"
            )
    text = "\n".join(parts)
    return _truncate(text, MAX_CONTEXT_CHARS)


def _parse_model_json(raw: str) -> tuple[str, dict | None]:
    """Parse the model's JSON reply. Falls back to plain text on failure."""
    text = (raw or "").strip()
    if not text:
        return "I could not answer that. Please try again.", None
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        return text, None
    try:
        data = json.loads(match.group(0))
    except (json.JSONDecodeError, ValueError):
        return text, None
    if not isinstance(data, dict):
        return text, None
    reply = data.get("reply") or text
    action = data.get("action")
    if action is not None and not isinstance(action, dict):
        action = None
    return str(reply), action


def _user_wants_action(message: str, action_type: str) -> bool:
    msg = (message or "").lower()
    if action_type == "approve_run":
        return "approv" in msg
    if action_type == "request_changes":
        return any(k in msg for k in ("request change", "ask for change", "send back", "revise", "redo", "fix it again"))
    if action_type == "start_run":
        return any(k in msg for k in ("start a run", "start run", "new run", "create a run", "run it", "fix this repo", "fix the repo"))
    return False


def _fallback_reply(message: str, run_id: str | None, runs: dict) -> str:
    """Deterministic answer when the LLM is unavailable. Never runs actions."""
    run = runs.get(run_id) if run_id else None
    if run:
        status = run.get("status", "unknown")
        parts = [
            f"Here is the status of run {run.get('run_id', '')} on {run.get('repo', '')}: {status}.",
            f"Issue: {run.get('issue_title', '')}.",
        ]
        if run.get("test_passed"):
            parts.append("Tests passed.")
        elif run.get("test_result"):
            parts.append(f"Tests: {run.get('test_result')}")
        if run.get("review_passed"):
            parts.append("Review passed.")
        if run.get("pr_url"):
            parts.append(f"The pull request is ready: {run['pr_url']}")
        if run.get("pr_error"):
            parts.append(f"It failed with this error: {run['pr_error']}")
        if status == "awaiting_human_review":
            parts.append("It is waiting for your approval. Open the run and click Approve, or ask me to approve it once the AI is back.")
        elif status == "ready_for_merge":
            parts.append("You already approved it and the pull request is ready.")
        elif status == "pr_failed":
            parts.append("The pull request step failed. Check the error above and try again, or ask for changes.")
        else:
            parts.append("The agents are still working, or the run has not finished yet.")
        parts.append("(The AI is unavailable right now, so this is a simple status summary, not a full answer.)")
        return " ".join(parts)
    return (
        "The AI is unavailable right now, so I can only give a short summary. "
        "IssueToPR turns a GitHub bug issue into a tested, human-approved pull "
        "request: you paste a repo and an issue, six agents plan, find, fix, "
        "test and review the code, and you approve before any pull request is "
        "created. Pick a run to see its status, or start a new run from "
        "Orchestration."
    )


def handle_chat(message, run_id, history, runs, approve_fn, create_fn, request_changes_fn):
    """Answer one chat message, optionally running one requested action.

    approve_fn(run_id, feedback) and request_changes_fn(run_id, feedback)
    resume a run; create_fn(repo, issue_title, issue_body) starts a run
    and returns its snapshot. All three are supplied by main.py.
    """
    message = (message or "").strip()
    if not message:
        return {
            "reply": "Please write a question or a request first.",
            "action": None,
            "action_result": None,
            "run_id": run_id,
            "run": None,
        }
    key = run_id if run_id and run_id in runs else "general"
    stored = chat_history.setdefault(key, [])
    if history:
        for item in history[-6:]:
            if isinstance(item, dict) and item.get("role") in ("user", "assistant") and item.get("content"):
                stored.append({"role": item["role"], "content": str(item["content"])[:2000]})
    context = build_chat_context(run_id, runs)
    recent = stored[-8:]
    convo = "\n".join(f"{h['role']}: {h['content']}" for h in recent)

    system = (
        "You are the IssueToPR AI assistant inside the IssueToPR dashboard. "
        "Answer in super-easy, simple English, step by step when it helps. "
        "Use ONLY the live project context below. Never invent repo names, "
        "run IDs, PR links, or file names. If the context does not contain "
        "the answer, say so plainly. Never mention API keys, tokens, or "
        "secrets; they are never in the context.\n\n"
        "You may also do ONE action, but ONLY when the user clearly asks for "
        "it in this message. Otherwise action must be null.\n"
        "Actions:\n"
        "- approve_run: {\"type\": \"approve_run\", \"run_id\": \"...\"} "
        "when the user asks to approve the selected run.\n"
        "- request_changes: {\"type\": \"request_changes\", \"run_id\": \"...\", "
        "\"feedback\": \"...\"} when the user asks for changes or a redo.\n"
        "- start_run: {\"type\": \"start_run\", \"repo\": \"owner/repo\", "
        "\"issue_title\": \"...\", \"issue_body\": \"...\"} when the user asks "
        "to start or create a new run. Use the repo and issue details from "
        "the message; if any are missing, do NOT propose the action, ask "
        "for them instead.\n\n"
        "Reply with ONLY this JSON, no other text:\n"
        "{\"reply\": \"...\", \"action\": null | {...}}\n\n"
        f"PROJECT CONTEXT:\n{context}"
    )
    user_prompt = (
        f"Conversation so far:\n{convo}\n\nUser: {message}\n\n"
        "Answer as JSON only."
    )

    raw = generate(system, user_prompt)
    if raw is None:
        reply = _fallback_reply(message, run_id, runs)
        stored.append({"role": "user", "content": message})
        stored.append({"role": "assistant", "content": reply})
        del stored[:-MAX_HISTORY]
        return {
            "reply": reply,
            "action": None,
            "action_result": {
                "status": "unavailable",
                "message": "The AI is unavailable right now, so no action was run.",
            },
            "run_id": run_id,
            "run": None,
        }

    reply, action = _parse_model_json(raw)
    action_result = None
    updated_run = None
    effective_run_id = run_id

    if action and isinstance(action, dict):
        action_type = action.get("type")
        if not _user_wants_action(message, action_type or ""):
            # The model proposed an action the user did not ask for. Ignore it.
            action = None
        elif action_type == "approve_run":
            target = action.get("run_id") or run_id
            target_run = runs.get(target) if target else None
            if not target_run:
                action_result = {"status": "error", "message": "I could not find that run. Select a run first."}
            elif target_run.get("status") != "awaiting_human_review":
                action_result = {
                    "status": "error",
                    "message": f"That run is {target_run.get('status')}, not waiting for review, so I cannot approve it.",
                }
            else:
                updated_run = approve_fn(target, "")
                effective_run_id = target
                action_result = {
                    "status": "ok",
                    "message": f"Approved run {target}. Status is now {updated_run.get('status')}.",
                    "pr_url": updated_run.get("pr_url"),
                }
        elif action_type == "request_changes":
            target = action.get("run_id") or run_id
            target_run = runs.get(target) if target else None
            if not target_run:
                action_result = {"status": "error", "message": "I could not find that run. Select a run first."}
            elif target_run.get("status") != "awaiting_human_review":
                action_result = {
                    "status": "error",
                    "message": f"That run is {target_run.get('status')}, not waiting for review, so I cannot ask for changes.",
                }
            else:
                feedback = action.get("feedback") or message
                updated_run = request_changes_fn(target, feedback)
                effective_run_id = target
                action_result = {"status": "ok", "message": f"Asked for changes on run {target}."}
        elif action_type == "start_run":
            repo = (action.get("repo") or "").strip()
            title = (action.get("issue_title") or "").strip()
            body = (action.get("issue_body") or "").strip()
            if not re.match(r"^[\w.-]+/[\w.-]+$", repo):
                action_result = {"status": "error", "message": "I need a repo in owner/repo format to start a run."}
            elif not title:
                action_result = {"status": "error", "message": "I need an issue title to start a run."}
            else:
                updated_run = create_fn(repo, title, body)
                effective_run_id = updated_run.get("run_id")
                action_result = {
                    "status": "ok",
                    "message": f"Started run {effective_run_id} on {repo}.",
                    "run_id": effective_run_id,
                }
        else:
            action = None

    # The model sometimes answers an action request with a placeholder
    # reply like "...". Replace it with a real sentence from the result.
    if not reply.strip() or reply.strip() in ("...", "..", "…") or len(reply.strip()) < 3:
        if action_result and action_result.get("message"):
            reply = action_result["message"]
            if action_result.get("pr_url"):
                reply += f" Pull request: {action_result['pr_url']}"
        elif action:
            reply = "Done."
        else:
            reply = "I could not write a full answer. Please try again."

    stored.append({"role": "user", "content": message})
    stored.append({"role": "assistant", "content": reply})
    del stored[:-MAX_HISTORY]
    return {
        "reply": reply,
        "action": action,
        "action_result": action_result,
        "run_id": effective_run_id,
        "run": updated_run,
    }
