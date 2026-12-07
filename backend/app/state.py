from typing import TypedDict


class PatchLoopState(TypedDict, total=False):
    run_id: str
    repo: str
    issue_title: str
    issue_body: str
    analysis: str
    plan: str
    investigation: str
    patch: str
    test_result: str
    test_passed: bool
    review: str
    review_passed: bool
    human_decision: str
    human_feedback: str
    status: str
    attempts: int
    pr_url: str
    pr_error: str
    fork_repo: str
    repo_files: list[dict]
    events: list[dict]
