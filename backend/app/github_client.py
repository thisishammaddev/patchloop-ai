"""Minimal GitHub REST client for real branch/commit/PR creation.

The token is read from the environment by config and passed in here.
It is never logged or returned by the API.
"""
import base64

import httpx


class GitHubError(RuntimeError):
    pass


class GitHubClient:
    def __init__(self, token: str, timeout: float = 30.0):
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        self._timeout = timeout

    def _request(self, method: str, path: str, json_body: dict | None = None) -> dict:
        try:
            response = httpx.request(
                method,
                f"https://api.github.com{path}",
                headers=self._headers,
                json=json_body,
                timeout=self._timeout,
            )
        except Exception as exc:  # network failure, no token details included
            raise GitHubError(f"GitHub request failed: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            message = ""
            try:
                message = str(response.json().get("message", ""))[:200]
            except Exception:
                message = ""
            raise GitHubError(f"GitHub API {response.status_code}: {message}".strip())
        if not response.content:
            return {}
        return response.json()

    def get_authenticated_user(self) -> str:
        """Return the login of the account the token belongs to."""
        data = self._request("GET", "/user")
        return data.get("login", "")

    def create_fork(self, owner: str, repo: str) -> dict:
        """Fork a repository into the token owner's account. Returns the fork data.
        If the fork already exists, returns the existing fork instead of failing."""
        try:
            return self._request("POST", f"/repos/{owner}/{repo}/forks", {})
        except GitHubError as exc:
            if "422" not in str(exc):
                raise
            user = self.get_authenticated_user()
            return {"owner": {"login": user}, "full_name": f"{user}/{repo}"}

    def wait_for_repo(self, owner: str, repo: str, attempts: int = 12, delay: float = 5.0) -> None:
        """Wait until a repository (e.g. a just-created fork) exists. Raises after the timeout."""
        import time

        for _ in range(attempts):
            try:
                self._request("GET", f"/repos/{owner}/{repo}")
                return
            except GitHubError as exc:
                if "404" not in str(exc):
                    raise
                time.sleep(delay)
        raise GitHubError("Fork was not ready in time; please try again.")

    def get_default_branch(self, owner: str, repo: str) -> str:
        data = self._request("GET", f"/repos/{owner}/{repo}")
        return data.get("default_branch") or "main"

    def get_branch_sha(self, owner: str, repo: str, branch: str) -> str:
        data = self._request("GET", f"/repos/{owner}/{repo}/git/ref/heads/{branch}")
        return data["object"]["sha"]

    def create_branch(self, owner: str, repo: str, branch: str, sha: str) -> None:
        try:
            self._request("POST", f"/repos/{owner}/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha})
        except GitHubError as exc:
            if "422" not in str(exc):  # 422 usually means the branch already exists
                raise

    def list_tree_paths(self, owner: str, repo: str, ref: str) -> list[str]:
        data = self._request("GET", f"/repos/{owner}/{repo}/git/trees/{ref}?recursive=1")
        return [item["path"] for item in data.get("tree", []) if item.get("type") == "blob"]

    def get_file(self, owner: str, repo: str, path: str, ref: str) -> tuple[str, str] | None:
        """Return (decoded content, blob sha), or None when the file does not exist."""
        try:
            data = self._request("GET", f"/repos/{owner}/{repo}/contents/{path}?ref={ref}")
        except GitHubError as exc:
            if "404" in str(exc):
                return None
            raise
        content = base64.b64decode(data.get("content", "")).decode("utf-8", errors="replace")
        return content, data.get("sha", "")

    def put_file(self, owner: str, repo: str, path: str, branch: str, content: str, message: str, sha: str = "") -> None:
        body = {
            "message": message,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            body["sha"] = sha
        self._request("PUT", f"/repos/{owner}/{repo}/contents/{path}", body)

    def create_pull_request(self, owner: str, repo: str, title: str, body: str, head: str, base: str) -> str:
        data = self._request(
            "POST",
            f"/repos/{owner}/{repo}/pulls",
            {"title": title, "body": body, "head": head, "base": base},
        )
        return data.get("html_url", "")
