"""Local SQLite database for run history.

The custom MCP server exposes this database through its tools
(search_runs, run_stats), so agent clients can query past runs even
after the backend restarts and the in-memory graph state is gone.

Path comes from DATABASE_PATH (default: ./data/issuetopr.db relative to
the backend working directory). On free-tier hosts the filesystem is
ephemeral, so history survives restarts of the process only as long as
the instance disk does; point DATABASE_PATH at a persistent disk or swap
this module for Postgres in production.
"""
import os
import sqlite3
import threading
from datetime import datetime, timezone

_lock = threading.Lock()


def _path() -> str:
    return os.getenv("DATABASE_PATH", "").strip() or os.path.join("data", "issuetopr.db")


def _connect() -> sqlite3.Connection:
    path = _path()
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY,
            repo TEXT,
            issue_title TEXT,
            status TEXT,
            attempts INTEGER,
            test_passed INTEGER,
            review_passed INTEGER,
            pr_url TEXT,
            pr_error TEXT,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    return conn


def save_run(run: dict) -> None:
    """Insert or update one run summary. Never raises into the pipeline."""
    try:
        now = datetime.now(timezone.utc).isoformat()
        with _lock, _connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (run_id, repo, issue_title, status, attempts,
                                  test_passed, review_passed, pr_url, pr_error,
                                  created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    repo=excluded.repo, issue_title=excluded.issue_title,
                    status=excluded.status, attempts=excluded.attempts,
                    test_passed=excluded.test_passed,
                    review_passed=excluded.review_passed,
                    pr_url=excluded.pr_url, pr_error=excluded.pr_error,
                    updated_at=excluded.updated_at
                """,
                (
                    run.get("run_id"),
                    run.get("repo"),
                    run.get("issue_title"),
                    run.get("status"),
                    run.get("attempts"),
                    None if run.get("test_passed") is None else int(bool(run["test_passed"])),
                    None if run.get("review_passed") is None else int(bool(run["review_passed"])),
                    run.get("pr_url") or None,
                    run.get("pr_error") or None,
                    now,
                    now,
                ),
            )
    except Exception:
        pass  # history is best-effort; the fix pipeline must not fail on it


def _row_to_run(row: sqlite3.Row) -> dict:
    run = dict(row)
    for field in ("test_passed", "review_passed"):
        run[field] = None if run[field] is None else bool(run[field])
    return run


def search_runs(query: str = "", limit: int = 20) -> list[dict]:
    """Search run history by repo, issue title, status, or run id."""
    limit = max(1, min(int(limit or 20), 100))
    with _lock, _connect() as conn:
        if query.strip():
            like = f"%{query.strip()}%"
            rows = conn.execute(
                """
                SELECT * FROM runs
                WHERE repo LIKE ? OR issue_title LIKE ? OR status LIKE ? OR run_id LIKE ?
                ORDER BY updated_at DESC LIMIT ?
                """,
                (like, like, like, like, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
    return [_row_to_run(row) for row in rows]


def run_stats() -> dict:
    """Aggregate counts over the local run-history database."""
    with _lock, _connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        by_status = {
            row[0]: row[1]
            for row in conn.execute(
                "SELECT status, COUNT(*) FROM runs GROUP BY status"
            ).fetchall()
        }
        prs = conn.execute(
            "SELECT COUNT(*) FROM runs WHERE pr_url IS NOT NULL AND pr_url != ''"
        ).fetchone()[0]
        repos = conn.execute("SELECT COUNT(DISTINCT repo) FROM runs").fetchone()[0]
    return {
        "total_runs": total,
        "by_status": by_status,
        "pull_requests_created": prs,
        "distinct_repos": repos,
    }
