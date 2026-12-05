export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type Run = {
  run_id: string;
  repo?: string;
  issue_title?: string;
  status?: string;
  analysis?: string;
  plan?: string;
  investigation?: string;
  patch?: string;
  test_result?: string;
  review?: string;
  pr_url?: string;
  attempts?: number;
  events?: { agent: string; message: string }[];
};

export async function createRun(repo: string, issue_title: string, issue_body: string): Promise<Run> {
  const res = await fetch(`${API_URL}/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ repo, issue_title, issue_body }),
  });
  if (!res.ok) throw new Error("Failed to create run");
  return res.json();
}

export async function decide(runId: string, action: "approve" | "request-changes", feedback: string): Promise<Run> {
  const res = await fetch(`${API_URL}/runs/${runId}/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ feedback }),
  });
  if (!res.ok) throw new Error("Failed to submit decision");
  return res.json();
}
