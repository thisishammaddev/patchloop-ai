"use client";

import { useState } from "react";
import { createRun, decide, type Run } from "../lib/api";

export default function Home() {
  const [repo, setRepo] = useState("owner/repo");
  const [title, setTitle] = useState("Login API returns 500 when password is incorrect");
  const [body, setBody] = useState("Expected HTTP 401 with a generic error message and no internal server details.");
  const [feedback, setFeedback] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function start() {
    setLoading(true); setError("");
    try { setRun(await createRun(repo, title, body)); }
    catch { setError("Backend is not reachable yet. Check NEXT_PUBLIC_API_URL and that the API is running."); }
    finally { setLoading(false); }
  }

  async function act(action: "approve" | "request-changes") {
    if (!run) return;
    setLoading(true); setError("");
    try { setRun(await decide(run.run_id, action, feedback)); }
    catch { setError("Could not submit the human decision."); }
    finally { setLoading(false); }
  }

  return (
    <main>
      <h1>PatchLoop AI</h1>
      <p>A multi-agent AI dev team that turns a GitHub bug issue into a tested, human-approved pull request.</p>
      <section className="card">
        <h2>Create issue run</h2>
        <label>Repository<input value={repo} onChange={(e) => setRepo(e.target.value)} /></label>
        <label>Issue title<input value={title} onChange={(e) => setTitle(e.target.value)} /></label>
        <label>Issue body<textarea rows={4} value={body} onChange={(e) => setBody(e.target.value)} /></label>
        <button onClick={start} disabled={loading}>{loading ? "Agents working..." : "Start agents"}</button>
        {error && <p>{error}</p>}
      </section>
      {run && (
        <section className="card">
          <h2>Run {run.run_id} <span className="badge">{run.status}</span></h2>
          <p><strong>Attempts:</strong> {run.attempts ?? 0}</p>
          <h3>Agent timeline</h3>
          <ul>{(run.events || []).map((event, i) => <li key={i}><strong>{event.agent}:</strong> {event.message}</li>)}</ul>
          <h3>Patch</h3><pre>{run.patch}</pre>
          <h3>Tests</h3><pre>{run.test_result}</pre>
          <h3>Review</h3><pre>{run.review}</pre>
          {run.pr_url && <p><strong>Draft PR:</strong> {run.pr_url}</p>}
          {run.status === "awaiting_human_review" && (
            <>
              <h3>Human-in-the-loop</h3>
              <textarea rows={3} placeholder="Feedback for the agents" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
              <button onClick={() => act("approve")} disabled={loading}>Approve</button>
              <button className="secondary" onClick={() => act("request-changes")} disabled={loading}>Request changes</button>
            </>
          )}
        </section>
      )}
    </main>
  );
}
