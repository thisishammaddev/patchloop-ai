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

        def get_authenticated_user(self):
            return "owner"

        def create_fork(self, owner, repo):
            calls["fork"] = (owner, repo)
            return {"owner": {"login": "owner"}, "full_name": f"owner/{repo}"}

        def wait_for_repo(self, owner, repo):
            calls["waited_for"] = (owner, repo)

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


def test_resolve_path_readme_extension():
    """README.md must resolve to the real extensionless README file."""
    allowed = {"README", "src/auth.js"}
    assert agents._resolve_path("README.md", allowed) == "README"
    assert agents._resolve_path("readme.md", allowed) == "README"
    assert agents._resolve_path("README", allowed) == "README"
    assert agents._resolve_path("src/Auth.js", allowed) == "src/auth.js"
    assert agents._resolve_path("src/auth.py", allowed) is None
    assert agents._resolve_path("other.txt", allowed) is None


def test_developer_normalizes_readme_filename(monkeypatch):
    """When the LLM writes FILE: README.md for inspected file README,
    the Developer must correct the filename deterministically."""
    monkeypatch.setattr(agents, "generate", lambda *a, **k: "FILE: README.md\n```\nNew README content\n```")
    state = {
        "repo": "octocat/Hello-World",
        "issue_title": "README does not explain",
        "investigation": "add a description",
        "repo_files": [{"path": "README", "content": "Hello World!"}],
    }
    out = agents.developer(state)
    assert out["patch"].startswith("FILE: README\n")


def test_fetch_repo_files_includes_readme(monkeypatch):
    """The Investigator must inspect README files too, so the Developer
    targets the real filename (e.g. README, not an invented README.md)."""
    from app.github_client import GitHubClient

    class FakeClient:
        def __init__(self, token):
            pass

        def get_default_branch(self, owner, repo):
            return "master"

        def list_tree_paths(self, owner, repo, ref):
            return ["README", "src/app.js", "docs/guide.md"]

        def get_file(self, owner, repo, path, ref):
            return (f"content of {path}", "sha")

    monkeypatch.setattr(agents, "GITHUB_TOKEN", "test-token")
    monkeypatch.setattr(agents, "GitHubClient", FakeClient)
    files = agents._fetch_repo_files({"repo": "octocat/Hello-World", "issue_title": "README does not explain", "issue_body": "Add a description to the README"})
    paths = [f["path"] for f in files]
    assert "README" in paths


def test_create_fork_returns_existing_fork_on_422(monkeypatch):
    from app.github_client import GitHubClient, GitHubError

    client = GitHubClient("test-token")

    def fake_request(method, path, json_body=None):
        if path.endswith("/forks"):
            raise GitHubError("GitHub API 422: fork already exists")
        if path == "/user":
            return {"login": "helper"}
        raise AssertionError(path)

    monkeypatch.setattr(client, "_request", fake_request)
    fork = client.create_fork("octocat", "Hello-World")
    assert fork["full_name"] == "helper/Hello-World"


def test_tester_accepts_generic_diff_without_repo_files(monkeypatch):
    """The Tester must not assume every issue is the login bug: a valid
    README diff passes even with no inspected repo files."""
    readme = "# Hello-World\n"
    patch = (
        "### Patch Summary\nAdds a description.\n\n"
        "```diff\n--- README.md\n+++ README.md\n@@ -1,0 +1,2 @@\n+# Repository Purpose\n+This repository serves as a demo.\n```\n"
    )

    class FakeClient:
        def __init__(self, token):
            pass

        def get_default_branch(self, owner, repo):
            return "main"

        def get_file(self, owner, repo, path, ref):
            return readme, "blob-sha"

    monkeypatch.setattr(agents, "GITHUB_TOKEN", "test-token")
    monkeypatch.setattr(agents, "GitHubClient", FakeClient)
    result = agents.tester({"repo": "octocat/Hello-World", "patch": patch, "repo_files": [], "events": []})
    assert result["test_passed"] is True


def test_tester_rejects_empty_patch_without_repo_files():
    result = agents.tester({"repo": "octocat/Hello-World", "patch": "no diff here", "repo_files": [], "events": []})
    assert result["test_passed"] is False


def test_create_pr_forks_when_token_owner_differs(monkeypatch):
    """For someone else's public repo, PatchLoop forks, commits to the fork,
    and opens a cross-repo PR back to the original repo."""
    calls = {}

    class ForkFakeClient:
        def __init__(self, token):
            pass

        def get_authenticated_user(self):
            return "helper"

        def create_fork(self, owner, repo):
            calls["fork"] = (owner, repo)
            return {"owner": {"login": "helper"}, "full_name": f"helper/{repo}"}

        def wait_for_repo(self, owner, repo):
            calls["waited_for"] = (owner, repo)

        def get_default_branch(self, owner, repo):
            return "main"

        def get_branch_sha(self, owner, repo, branch):
            return "abc123"

        def create_branch(self, owner, repo, branch, sha):
            calls["branch"] = (owner, repo, branch)

        def get_file(self, owner, repo, path, ref):
            return AUTH_JS, "blob-sha"

        def put_file(self, owner, repo, path, branch, content, message, sha=""):
            calls["put"] = (owner, path, content)

        def create_pull_request(self, owner, repo, title, body, head, base):
            calls["pr"] = (owner, repo, head, base)
            return "https://github.com/upstream-owner/repo/pull/7"

    monkeypatch.setattr(agents, "ALLOW_PR_CREATION", True)
    monkeypatch.setattr(agents, "GITHUB_TOKEN", "test-token")
    monkeypatch.setattr(agents, "GitHubClient", ForkFakeClient)

    result = agents.create_pr(
        {
            "repo": "upstream-owner/repo",
            "run_id": "run2",
            "issue_title": "Login returns 500",
            "patch": PATCH_TEXT,
            "analysis": "Bug summary",
            "test_result": "Tests passed",
            "review": "Review passed",
            "events": [],
        }
    )
    assert result["status"] == "ready_for_merge"
    assert result["pr_url"] == "https://github.com/upstream-owner/repo/pull/7"
    assert result["fork_repo"] == "helper/repo"
    assert calls["fork"] == ("upstream-owner", "repo")
    assert calls["waited_for"] == ("helper", "repo")
    assert calls["branch"] == ("helper", "repo", "patchloop/run2")
    assert calls["put"][0] == "helper"  # fix committed to the fork, not upstream
    assert calls["pr"] == ("upstream-owner", "repo", "helper:patchloop/run2", "main")


def test_create_pr_stays_dry_run_when_disabled(monkeypatch):
    monkeypatch.setattr(agents, "ALLOW_PR_CREATION", False)
    result = agents.create_pr({"repo": "owner/repo", "run_id": "r1", "events": []})
    assert "dry-run" in result["pr_url"]
