import json

import app.chat as chat


def _run(**overrides):
    run = {
        "run_id": "abc123def456",
        "repo": "thisishammaddev/patchloop-test-app",
        "issue_title": "Login has 5 bugs",
        "issue_body": "Wrong password crashes the app.",
        "status": "awaiting_human_review",
        "analysis": "The login function throws instead of returning 401.",
        "plan": "Fix src/auth.js to return 401.",
        "investigation": "Found the bug in src/auth.js.",
        "patch": "FILE: src/auth.js\n```\nreturn { status: 401 };\n```",
        "test_result": "Tests passed.",
        "test_passed": True,
        "review": "Review passed.",
        "review_passed": True,
        "pr_url": None,
        "pr_error": None,
        "fork_repo": "",
        "attempts": 1,
        "events": [{"agent": "Developer", "message": "Patch proposed."}],
    }
    run.update(overrides)
    return run


def test_build_chat_context_includes_run_and_no_secrets():
    runs = {"abc123def456": _run()}
    context = chat.build_chat_context("abc123def456", runs)
    assert "patchloop-test-app" in context
    assert "Login has 5 bugs" in context
    assert "Tests passed." in context
    assert "src/auth.js" in context
    assert "OPENROUTER_API_KEY" not in context
    assert "GITHUB_TOKEN" not in context
    assert "ghp_" not in context


def test_build_chat_context_without_run():
    context = chat.build_chat_context(None, {})
    assert "IssueToPR AI" in context
    assert "has not selected a run" in context


def test_handle_chat_approve_action(monkeypatch):
    chat.chat_history.clear()
    runs = {"abc123def456": _run()}
    calls = []

    def fake_generate(system, user):
        return json.dumps({
            "reply": "Approving the run now.",
            "action": {"type": "approve_run", "run_id": "abc123def456"},
        })

    monkeypatch.setattr(chat, "generate", fake_generate)
    result = chat.handle_chat(
        "Please approve this run",
        "abc123def456",
        None,
        runs,
        approve_fn=lambda rid, feedback="": calls.append(("approve", rid)) or {**runs[rid], "status": "ready_for_merge", "pr_url": "https://github.com/x/y/pull/1"},
        create_fn=lambda repo, title, body: (_ for _ in ()).throw(AssertionError("create must not run")),
        request_changes_fn=lambda rid, feedback="": (_ for _ in ()).throw(AssertionError("request-changes must not run")),
    )
    assert result["reply"] == "Approving the run now."
    assert result["action"]["type"] == "approve_run"
    assert result["action_result"]["status"] == "ok"
    assert calls == [("approve", "abc123def456")]
    assert result["run"]["status"] == "ready_for_merge"


def test_handle_chat_start_run_action(monkeypatch):
    chat.chat_history.clear()
    calls = []

    def fake_generate(system, user):
        return json.dumps({
            "reply": "Starting a run on the test app.",
            "action": {
                "type": "start_run",
                "repo": "thisishammaddev/patchloop-test-app",
                "issue_title": "Add one line to the README",
                "issue_body": "Add a line at the top.",
            },
        })

    monkeypatch.setattr(chat, "generate", fake_generate)
    result = chat.handle_chat(
        "Please start a run on thisishammaddev/patchloop-test-app to add one line to the README",
        None,
        None,
        {},
        approve_fn=lambda rid, feedback="": (_ for _ in ()).throw(AssertionError("approve must not run")),
        create_fn=lambda repo, title, body: calls.append((repo, title, body)) or {"run_id": "newrun123456", "repo": repo, "status": "awaiting_human_review"},
        request_changes_fn=lambda rid, feedback="": (_ for _ in ()).throw(AssertionError("request-changes must not run")),
    )
    assert calls == [("thisishammaddev/patchloop-test-app", "Add one line to the README", "Add a line at the top.")]
    assert result["action_result"]["status"] == "ok"
    assert result["run_id"] == "newrun123456"


def test_approve_guard_blocks_when_not_waiting(monkeypatch):
    chat.chat_history.clear()
    runs = {"abc123def456": _run(status="ready_for_merge")}
    calls = []

    def fake_generate(system, user):
        return json.dumps({
            "reply": "Approving.",
            "action": {"type": "approve_run", "run_id": "abc123def456"},
        })

    monkeypatch.setattr(chat, "generate", fake_generate)
    result = chat.handle_chat(
        "Please approve this run",
        "abc123def456",
        None,
        runs,
        approve_fn=lambda rid, feedback="": calls.append(rid),
        create_fn=lambda repo, title, body: (_ for _ in ()).throw(AssertionError("create must not run")),
        request_changes_fn=lambda rid, feedback="": (_ for _ in ()).throw(AssertionError("request-changes must not run")),
    )
    assert calls == []
    assert result["action_result"]["status"] == "error"
    assert "not waiting for review" in result["action_result"]["message"]


def test_request_changes_action(monkeypatch):
    chat.chat_history.clear()
    runs = {"abc123def456": _run()}
    calls = []

    def fake_generate(system, user):
        return json.dumps({
            "reply": "Asking for changes.",
            "action": {"type": "request_changes", "run_id": "abc123def456", "feedback": "The fix is incomplete."},
        })

    monkeypatch.setattr(chat, "generate", fake_generate)
    result = chat.handle_chat(
        "Please request changes, the fix is incomplete",
        "abc123def456",
        None,
        runs,
        approve_fn=lambda rid, feedback="": (_ for _ in ()).throw(AssertionError("approve must not run")),
        create_fn=lambda repo, title, body: (_ for _ in ()).throw(AssertionError("create must not run")),
        request_changes_fn=lambda rid, feedback="": calls.append((rid, feedback)) or {**runs[rid], "status": "patch_proposed"},
    )
    assert calls == [("abc123def456", "The fix is incomplete.")]
    assert result["action_result"]["status"] == "ok"


def test_mock_mode_fallback_no_actions(monkeypatch):
    chat.chat_history.clear()
    runs = {"abc123def456": _run(status="pr_failed", pr_error="GitHub API 403: token cannot fork")}
    calls = []
    monkeypatch.setattr(chat, "generate", lambda system, user: None)
    result = chat.handle_chat(
        "Please approve this run and tell me why it failed",
        "abc123def456",
        None,
        runs,
        approve_fn=lambda rid, feedback="": calls.append(rid),
        create_fn=lambda repo, title, body: calls.append(("create", repo)),
        request_changes_fn=lambda rid, feedback="": calls.append(("changes", rid)),
    )
    assert calls == []
    assert result["action"] is None
    assert "pr_failed" in result["reply"]
    assert "GitHub API 403" in result["reply"]
    assert result["action_result"]["status"] == "unavailable"


def test_placeholder_reply_is_replaced_with_action_result(monkeypatch):
    """The model sometimes answers an action with a '...' reply. The user
    must see a real sentence describing what happened instead."""
    chat.chat_history.clear()
    runs = {"abc123def456": _run()}
    monkeypatch.setattr(chat, "generate", lambda system, user: json.dumps({
        "reply": "...",
        "action": {"type": "approve_run", "run_id": "abc123def456"},
    }))
    result = chat.handle_chat(
        "Please approve this run",
        "abc123def456",
        None,
        runs,
        approve_fn=lambda rid, feedback="": {**runs[rid], "status": "ready_for_merge", "pr_url": "https://github.com/x/y/pull/1"},
        create_fn=lambda repo, title, body: (_ for _ in ()).throw(AssertionError("create must not run")),
        request_changes_fn=lambda rid, feedback="": (_ for _ in ()).throw(AssertionError("request-changes must not run")),
    )
    assert result["reply"] != "..."
    assert "Approved run abc123def456" in result["reply"]
    assert "https://github.com/x/y/pull/1" in result["reply"]


def test_plain_text_reply_when_json_parse_fails(monkeypatch):
    chat.chat_history.clear()
    monkeypatch.setattr(chat, "generate", lambda system, user: "Hello, here is the answer in plain text.")
    result = chat.handle_chat(
        "How does IssueToPR work?",
        None,
        None,
        {},
        approve_fn=lambda rid, feedback="": None,
        create_fn=lambda repo, title, body: None,
        request_changes_fn=lambda rid, feedback="": None,
    )
    assert result["reply"] == "Hello, here is the answer in plain text."
    assert result["action"] is None
