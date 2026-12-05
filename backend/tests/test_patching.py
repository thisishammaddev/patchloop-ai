import app.agents as agents
from app.patching import apply_hunks, parse_patch

AUTH_JS = """const users = {
  admin: "secret123",
};

function login(username, password) {
  if (!username || users[username] !== password) {
    throw new Error("Invalid credentials at AuthService.verify (internal trace)");
  }
  return { status: 200, message: "Login successful" };
}
"""

PATCH_TEXT = """Here is the fix:

```diff
--- a/src/auth.js
+++ b/src/auth.js
@@ -6,7 +6,7 @@
 function login(username, password) {
   if (!username || users[username] !== password) {
-    throw new Error("Invalid credentials at AuthService.verify (internal trace)");
+    return { status: 401, message: "Invalid credentials" };
   }
   return { status: 200, message: "Login successful" };
 }
```
"""


def test_parse_and_apply_patch():
    parsed = parse_patch(PATCH_TEXT)
    assert list(parsed.keys()) == ["src/auth.js"]
    updated = apply_hunks(AUTH_JS, parsed["src/auth.js"])
    assert 'return { status: 401, message: "Invalid credentials" };' in updated
    assert "throw new Error" not in updated


def test_create_pr_real_flow_with_fake_github(monkeypatch):
    calls = {}

    class FakeClient:
        def __init__(self, token):
            calls["token"] = token

        def get_default_branch(self, owner, repo):
            return "main"

        def get_branch_sha(self, owner, repo, branch):
            return "abc123"

        def create_branch(self, owner, repo, branch, sha):
            calls["branch"] = branch

        def get_file(self, owner, repo, path, ref):
            return AUTH_JS, "blob-sha"

        def put_file(self, owner, repo, path, branch, content, message, sha=""):
            calls["put"] = (path, content)

        def create_pull_request(self, owner, repo, title, body, head, base):
            calls["pr"] = (title, head, base)
            return "https://github.com/owner/repo/pull/1"

    monkeypatch.setattr(agents, "ALLOW_PR_CREATION", True)
    monkeypatch.setattr(agents, "GITHUB_TOKEN", "test-token")
    monkeypatch.setattr(agents, "GitHubClient", FakeClient)

    result = agents.create_pr(
        {
            "repo": "owner/repo",
            "run_id": "run1",
            "issue_title": "Login returns 500",
            "patch": PATCH_TEXT,
            "analysis": "Bug summary",
            "test_result": "Tests passed",
            "review": "Review passed",
            "events": [],
        }
    )
    assert result["status"] == "ready_for_merge"
    assert result["pr_url"] == "https://github.com/owner/repo/pull/1"
    assert calls["branch"] == "patchloop/run1"
    assert "status: 401" in calls["put"][1]


def test_create_pr_stays_dry_run_when_disabled(monkeypatch):
    monkeypatch.setattr(agents, "ALLOW_PR_CREATION", False)
    result = agents.create_pr({"repo": "owner/repo", "run_id": "r1", "events": []})
    assert "dry-run" in result["pr_url"]
