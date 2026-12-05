"use client";

import { useEffect, useMemo, useState } from "react";
import { createRun, decide, listRuns, type Run } from "../lib/api";

type DiffLine = { kind: "add" | "del" | "ctx" | "meta"; text: string };

function parseDiff(patch?: string): { file: string; adds: number; dels: number; lines: DiffLine[] } {
  const raw = (patch || "").split("\n");
  let file = "patch.diff";
  let adds = 0;
  let dels = 0;
  const lines: DiffLine[] = [];
  for (const line of raw) {
    if (line.startsWith("+++ b/")) file = line.slice(6).trim();
    if (line.startsWith("+") && !line.startsWith("+++")) { adds += 1; lines.push({ kind: "add", text: line }); }
    else if (line.startsWith("-") && !line.startsWith("---")) { dels += 1; lines.push({ kind: "del", text: line }); }
    else if (line.startsWith("@@") || line.startsWith("---") || line.startsWith("+++")) lines.push({ kind: "meta", text: line });
    else if (line.trim()) lines.push({ kind: "ctx", text: line });
  }
  return { file, adds, dels, lines };
}

function stageClass(done: boolean, active: boolean): string {
  return done ? "stage done" : active ? "stage active" : "stage";
}

export default function Home() {
  const [repo, setRepo] = useState("thisishammaddev/patchloop-ai");
  const [title, setTitle] = useState("Login API returns 500 when password is incorrect");
  const [body, setBody] = useState("Expected HTTP 401 with a generic error message and no internal server details.");
  const [feedback, setFeedback] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [query, setQuery] = useState("");
  const [showForm, setShowForm] = useState(true);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  useEffect(() => {
    listRuns().then(setRuns).catch(() => undefined);
  }, []);

  const diff = useMemo(() => parseDiff(run?.patch), [run]);
  const visibleRuns = runs.filter((r) => (r.issue_title || "").toLowerCase().includes(query.toLowerCase()));
  const actionNeeded = visibleRuns.filter((r) => r.status === "awaiting_human_review");
  const done = visibleRuns.filter((r) => r.status === "ready_for_merge");
  const others = visibleRuns.filter((r) => r.status !== "awaiting_human_review" && r.status !== "ready_for_merge");

  async function refreshRuns(next?: Run) {
    try {
      const all = await listRuns();
      setRuns(next ? [next, ...all.filter((r) => r.run_id !== next.run_id)] : all);
    } catch { if (next) setRuns((prev) => [next, ...prev.filter((r) => r.run_id !== next.run_id)]); }
  }

  async function start() {
    setLoading(true); setError("");
    try {
      const created = await createRun(repo, title, body);
      setRun(created); setShowForm(false); await refreshRuns(created);
    } catch { setError("Backend is not reachable yet. Check the API status and try again."); }
    finally { setLoading(false); }
  }

  async function act(action: "approve" | "request-changes") {
    if (!run) return;
    setLoading(true); setError("");
    try {
      const updated = await decide(run.run_id, action, feedback);
      setRun(updated); await refreshRuns(updated);
    } catch { setError("Could not submit the human decision."); }
    finally { setLoading(false); }
  }

  function taskButton(r: Run) {
    return (
      <button key={r.run_id} className={run?.run_id === r.run_id ? "task selected" : "task"} onClick={() => { setRun(r); setShowForm(false); setSidebarOpen(false); }}>
        <span className="t">{r.issue_title || "Untitled issue"}</span>
        <span className="s">{r.status || "pending"} · attempts {r.attempts ?? 0}</span>
      </button>
    );
  }

  const stages = [
    { name: "Plan", detail: "Analyzing issue and requirements", done: Boolean(run?.plan), active: loading && !run?.plan },
    { name: "Scope", detail: "Mapping affected code", done: Boolean(run?.investigation), active: Boolean(run?.plan) && !run?.investigation },
    { name: "Edit", detail: "Developer agent patch", done: Boolean(run?.patch), active: Boolean(run?.investigation) && !run?.patch },
    { name: "Validate", detail: "Tests and review checks", done: Boolean(run?.test_passed && run?.review_passed), active: run?.status === "awaiting_human_review" },
    { name: "PR", detail: "Draft pull request", done: run?.status === "ready_for_merge", active: run?.status === "awaiting_human_review" },
  ];

  return (
    <div className="shell">
      <header className="topbar">
        <button className="menu-btn" aria-label="Toggle task sidebar" aria-expanded={sidebarOpen} onClick={() => setSidebarOpen((open) => !open)}>☰</button>
        <div className="logo">Patch<span>Loop</span> AI</div>
        <div className="repo-crumb">{run?.repo || repo} · issue-to-PR pipeline</div>
        <span className="live">Live</span>
        <button className="btn ghost hide-sm" disabled title="PR creation stays dry-run until explicitly enabled">Apply Changes Locally</button>
        <a href="#human-review"><button className="btn">Review</button></a>
      </header>

      <div className="layout">
        {sidebarOpen && <button className="backdrop" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)} />}
        <aside className={sidebarOpen ? "sidebar open" : "sidebar"}>
          <div className="navitem active">◈ Orchestration</div>
          <div className="navitem">◎ Agents</div>
          <div className="navitem">▷ Runs</div>
          <div className="navitem">▦ Tasks</div>
          <div className="navitem">▤ Files</div>
          <div className="navitem">⚙ Settings</div>
          <input className="search" placeholder="Search tasks" value={query} onChange={(e) => setQuery(e.target.value)} />
          <button className="btn" onClick={() => { setShowForm(true); setSidebarOpen(false); }}>+ New Task</button>
          <div className="group-label">Action Needed</div>
          {actionNeeded.length ? actionNeeded.map(taskButton) : <p className="muted">No runs waiting for review.</p>}
          <div className="group-label">Running</div>
          {loading ? <p className="muted">Agents working…</p> : others.length ? others.map(taskButton) : <p className="muted">Nothing running.</p>}
          <div className="group-label">Done</div>
          {done.length ? done.map(taskButton) : <p className="muted">No completed runs yet.</p>}
        </aside>

        <main className="center">
          {showForm || !run ? (
            <section className="card">
              <h1>New issue run</h1>
              <p className="muted">A multi-agent AI dev team turns a GitHub bug issue into a tested, human-approved pull request.</p>
              <label className="field">Repository<input value={repo} onChange={(e) => setRepo(e.target.value)} /></label>
              <label className="field">Issue title<input value={title} onChange={(e) => setTitle(e.target.value)} /></label>
              <label className="field">Issue body<textarea rows={4} value={body} onChange={(e) => setBody(e.target.value)} /></label>
              <button className="btn" onClick={start} disabled={loading}>{loading ? "Running…" : "Start agents"}</button>
              {error && <p className="error">{error}</p>}
            </section>
          ) : (
            <>
              <h1>{run.issue_title}</h1>
              <div className="row"><span className="badge">{run.status}</span><span className="muted">Run {run.run_id} · attempts {run.attempts ?? 0}</span></div>
              <div className="pipeline">
                {stages.map((s) => <div key={s.name} className={stageClass(s.done, s.active)}><b>{s.done ? "✓ " : ""}{s.name}</b>{s.detail}</div>)}
              </div>

              <section className="card">
                <h2>Agent work</h2>
                {run.analysis && <div className="msg"><div className="who">Issue Analyst</div><p>{run.analysis}</p></div>}
                {run.plan && <div className="msg"><div className="who">Planner</div><p>{run.plan}</p></div>}
                {run.investigation && <div className="msg"><div className="who">Code Investigator</div><p>{run.investigation}</p><span className="chip">{diff.file}</span></div>}
                {run.patch && <div className="msg"><div className="who">Developer Agent</div><p>Patch proposed and sent to testing and review.</p><span className="chip">{diff.file} <span className="adds">+{diff.adds}</span> <span className="dels">-{diff.dels}</span></span></div>}
                <div className="summary">
                  <b>Summary</b><br />
                  {run.test_result || "Tests pending."}<br />
                  {run.review || "Review pending."}
                  {run.pr_url && <><br />Draft PR: {run.pr_url}</>}
                </div>
                <h3>Output</h3>
                <div className="console">{`> Running test suite...
> ${run.test_result || "Waiting for tests"}
> ${run.review || "Waiting for review"}
> ${run.status === "ready_for_merge" ? "Ready for PR" : "Waiting for human approval"}`}</div>
                {error && <p className="error">{error}</p>}
              </section>

              {run.status === "awaiting_human_review" && (
                <section className="followup" id="human-review">
                  <textarea placeholder="Follow-up on this task… add feedback for the agents" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
                  <div className="row">
                    <button className="btn green" onClick={() => act("approve")} disabled={loading}>Approve</button>
                    <button className="btn ghost" onClick={() => act("request-changes")} disabled={loading}>Request changes</button>
                    <span className="muted">Human-in-the-loop: nothing merges without your approval.</span>
                  </div>
                </section>
              )}
            </>
          )}
        </main>

        <section className="diffpanel">
          <div className="stats">
            <div className="stat">Attempts<b>{run?.attempts ?? 0}</b></div>
            <div className="stat">Tests<b>{run?.test_passed ? "Passed" : "—"}</b></div>
            <div className="stat">Review<b>{run?.review_passed ? "Passed" : "—"}</b></div>
            <div className="stat">Status<b>{run?.status || "idle"}</b></div>
          </div>
          <div className="diffhead"><span>Unified Diff</span><span><span className="adds">+{diff.adds}</span> <span className="dels">-{diff.dels}</span></span></div>
          <div className="filehead"><span>{diff.file}</span><span>src</span></div>
          <div className="diff">
            {diff.lines.length ? diff.lines.map((line, i) => <div key={i} className={`line ${line.kind}`}>{line.text}</div>) : <div className="line ctx">Start a run to see the generated diff here.</div>}
          </div>
          <div className="activity">
            <h2>Activity</h2>
            {(run?.events || []).length ? (run?.events || []).map((event, i) => (
              <div className="event" key={i}><span className="dot" /><div><b>{event.agent}</b><span>{event.message}</span></div></div>
            )) : <p className="muted">Agent activity will appear here.</p>}
          </div>
        </section>
      </div>
    </div>
  );
}
