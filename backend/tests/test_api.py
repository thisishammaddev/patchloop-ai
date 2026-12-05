from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_issue_to_human_approval_flow():
    created = client.post(
        "/runs",
        json={
            "repo": "owner/repo",
            "issue_title": "Login API returns 500 when password is incorrect",
            "issue_body": "Expected HTTP 401 without internal server details.",
        },
    )
    assert created.status_code == 200
    run = created.json()
    assert run["status"] == "awaiting_human_review"
    assert run["test_passed"] is True
    assert run["review_passed"] is True

    approved = client.post(f"/runs/{run['run_id']}/approve", json={"feedback": "Looks good"})
    assert approved.status_code == 200
    assert approved.json()["status"] == "ready_for_merge"
    assert "dry-run" in approved.json()["pr_url"]


def test_human_can_request_changes():
    created = client.post("/runs", json={"issue_title": "Bug", "issue_body": "Details"})
    run_id = created.json()["run_id"]
    changed = client.post(f"/runs/{run_id}/request-changes", json={"feedback": "Add a regression test"})
    assert changed.status_code == 200
    assert changed.json()["status"] == "awaiting_human_review"
    assert changed.json()["attempts"] >= 2
