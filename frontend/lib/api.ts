export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type RunEvent = { agent: string; message: string };

export type Run = {
  run_id: string;
  repo?: string;
  issue_title?: string;
  issue_body?: string;
  status?: string;
  analysis?: string;
  plan?: string;
  investigation?: string;
  patch?: string;
  repo_files?: { path: string; content: string }[];
  test_result?: string;
  test_passed?: boolean;
  review?: string;
  review_passed?: boolean;
  pr_url?: string;
  attempts?: number;
  events?: RunEvent[];
};

export type Health = {
  status: string;
  service: string;
  llm_mode: string;
  mcp?: { endpoint: string; http_enabled: boolean; tools: string[] };
  langsmith?: { enabled: boolean; project: string | null };
  database?: { type: string; runs_stored: number };
  external_mcp?: { server: string; url: string; configured: boolean; access: string };
};

export type ChatMessage = { role: "user" | "assistant"; content: string };

export type ChatResponse = {
  reply: string;
  action: { type: string; run_id?: string; repo?: string; issue_title?: string; issue_body?: string; feedback?: string } | null;
  action_result: { status: string; message: string; pr_url?: string; run_id?: string } | null;
  run_id: string | null;
  run: Run | null;
};

export async function sendChat(message: string, runId?: string | null, history?: ChatMessage[]): Promise<ChatResponse> {
  const res = await fetch(`${API_URL}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, run_id: runId || null, history: history || [] }),
  });
  if (!res.ok) throw new Error("Failed to send chat message");
  return res.json();
}

export async function getHealth(): Promise<Health> {
  const res = await fetch(`${API_URL}/health`);
  if (!res.ok) throw new Error("Failed to check backend health");
  return res.json();
}

export async function createRun(repo: string, issue_title: string, issue_body: string): Promise<Run> {
  const res = await fetch(`${API_URL}/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ repo, issue_title, issue_body }),
  });
  if (!res.ok) throw new Error("Failed to create run");
  return res.json();
}

export async function listRuns(): Promise<Run[]> {
  const res = await fetch(`${API_URL}/runs`);
  if (!res.ok) throw new Error("Failed to list runs");
  const data = await res.json();
  return data.runs || [];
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
