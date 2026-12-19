"use client";

import { useEffect, useState } from "react";
import { getHealth, type Health } from "../lib/api";

const AGENTS = [
  ["01", "Issue Analyst", "Reads the bug report and extracts what is actually broken, expected behaviour, and severity."],
  ["02", "Planner", "Turns the analysis into a concrete fix plan with files to inspect and tests to satisfy."],
  ["03", "Code Investigator", "Fetches the real repository files from GitHub and finds the root cause in context."],
  ["04", "Developer", "Writes the fix as a complete, reviewable file change — never a blind snippet."],
  ["05", "Tester", "Validates the patch. Failures loop back to the Developer automatically, up to three attempts."],
  ["06", "Code Reviewer", "Reviews the diff for correctness and risk before a human ever sees it."],
] as const;

const GUARDRAILS = [
  ["Input filter", "Prompt-injection and harmful requests are blocked before any model call."],
  ["Secret & PII redaction", "API keys, tokens, and card numbers are stripped from inputs and outputs."],
  ["Rate limiting", "Per-client caps on run, chat, and agent endpoints protect credits and abuse."],
  ["Tool permission limits", "External MCP tools are read-only allowlisted; sensitive tools are blocked."],
  ["Human-in-the-loop", "No pull request exists until a human approves. The AI never merges."],
  ["Output safety", "Every reply is scanned for leaked secrets before it reaches you."],
] as const;

export default function HomePage() {
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null));
  }, []);

  const live = health?.status === "ok";

  return (
    <main className="home">
      <header className="home-nav">
        <a className="home-logo" href="/">IssueToPR <span>AI</span></a>
        <nav className="home-nav-links" aria-label="Homepage">
          <a href="#problem">Problem</a>
          <a href="#how">How it works</a>
          <a href="#agents">Agents</a>
          <a href="#mcp">MCP</a>
          <a href="#guardrails">Guardrails</a>
          <a href="https://github.com/thisishammaddev/patchloop-ai" target="_blank" rel="noreferrer">GitHub</a>
        </nav>
        <a className="home-cta small" href="/app">Open IssueToPR <span aria-hidden>→</span></a>
      </header>

      <section className="home-hero">
        <p className="home-eyebrow">
          <span className={live ? "dot live-dot" : "dot"} aria-hidden />
          {live
            ? `Live system · ${health?.mcp?.tools.length ?? 8} custom MCP tools · Render MCP ${health?.external_mcp?.configured ? "connected" : "ready"}`
            : "Multi-agent system · LangGraph · MCP · LangSmith"}
        </p>
        <h1>
          A bug report goes in.
          <br />
          A <em>tested pull request</em> comes out.
        </h1>
        <p className="home-lede">
          IssueToPR AI is a team of six specialised agents that read a GitHub issue,
          investigate the real code, write the fix, test it, and review it — then stop
          and wait for a human. You approve. Only then does a pull request exist.
        </p>
        <div className="home-actions">
          <a className="home-cta" href="/app">Open IssueToPR <span aria-hidden>→</span></a>
          <a className="home-cta ghost" href="https://github.com/thisishammaddev/patchloop-test-app" target="_blank" rel="noreferrer">
            Try the test repo
          </a>
        </div>
        <dl className="home-stats">
          <div><dt>6</dt><dd>agents + human reviewer</dd></div>
          <div><dt>2</dt><dd>MCP servers, custom + external</dd></div>
          <div><dt>6</dt><dd>guardrail layers</dd></div>
          <div><dt>0</dt><dd>merges without approval</dd></div>
        </dl>
      </section>

      <section className="home-section" id="problem">
        <p className="home-kicker">The problem</p>
        <div className="home-split">
          <h2>Fixing small bugs eats senior time.</h2>
          <div className="home-copy">
            <p>
              Every backlog has them: login edge cases, validation holes, role leaks.
              Each one needs someone to read the report, find the right file, understand
              the context, write the fix, and prove it works. The work is mechanical;
              the judgement is not.
            </p>
            <p>
              Generic AI chatbots make it worse — they guess without reading your repo,
              invent files, and hand you code nobody tested. IssueToPR is built the
              opposite way: grounded in your actual repository, verified by a tester and
              reviewer agent, and gated by human approval before anything touches GitHub.
            </p>
          </div>
        </div>
      </section>

      <section className="home-section" id="how">
        <p className="home-kicker">How it works</p>
        <ol className="home-steps">
          <li>
            <span>Step 1</span>
            <h3>Paste a repo and a bug</h3>
            <p>Any public GitHub repository, a short title, and a plain description. Your own repo is fixed directly; someone else&apos;s is fixed through an automatic fork.</p>
          </li>
          <li>
            <span>Step 2</span>
            <h3>Agents do the work</h3>
            <p>Analyst, Planner, Investigator, Developer, Tester, Reviewer — a LangGraph pipeline with shared state, conditional routing, and automatic retry loops when tests fail.</p>
          </li>
          <li>
            <span>Step 3</span>
            <h3>You approve, PR appears</h3>
            <p>Read the diff, the test verdict, and the review. Approve and a real pull request is created for you to merge. Request changes and the Developer revises.</p>
          </li>
        </ol>
      </section>

      <section className="home-section" id="agents">
        <p className="home-kicker">The team</p>
        <h2 className="home-h2">Six agents. One human in charge.</h2>
        <div className="home-agents">
          {AGENTS.map(([num, name, text]) => (
            <article key={num}>
              <span>{num}</span>
              <h3>{name}</h3>
              <p>{text}</p>
            </article>
          ))}
          <article className="human">
            <span>H</span>
            <h3>You</h3>
            <p>The final reviewer. Approval creates the pull request; merging is always a human decision.</p>
          </article>
        </div>
      </section>

      <section className="home-section" id="mcp">
        <p className="home-kicker">Model Context Protocol</p>
        <div className="home-split">
          <h2>Two MCP servers. One agent that uses both.</h2>
          <div className="home-copy">
            <p>
              <strong>Custom MCP server.</strong> IssueToPR exposes itself over MCP with
              eight tools — start runs, approve fixes, and query a local SQLite
              run-history database. Connect VS Code Copilot, Codex, Cursor, or Claude
              Desktop and drive the whole pipeline from your editor.
            </p>
            <p>
              <strong>External MCP server.</strong> The built-in agent also connects to
              Render&apos;s official MCP server, discovering its live tools at runtime —
              services, deploys, logs — restricted to a read-only allowlist. Ask one
              question and it can answer from your fix history <em>and</em> your live
              deployment in a single response.
            </p>
            <p className="home-note">
              Every agent step and LLM call is traced in LangSmith, so the whole
              pipeline is observable, debuggable, and auditable.
            </p>
          </div>
        </div>
      </section>

      <section className="home-section" id="guardrails">
        <p className="home-kicker">Guardrails</p>
        <h2 className="home-h2">Safe by layers, not by hope.</h2>
        <div className="home-guardrails">
          {GUARDRAILS.map(([name, text]) => (
            <article key={name}>
              <h3>{name}</h3>
              <p>{text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="home-final">
        <h2>Give it a bug. Keep the final say.</h2>
        <p>Open the tool, paste a repository and an issue, and watch the team work.</p>
        <a className="home-cta" href="/app">Open IssueToPR <span aria-hidden>→</span></a>
      </section>

      <footer className="home-footer">
        <span>IssueToPR AI — GitHub Issue → Tested PR</span>
        <nav aria-label="Footer">
          <a href="/app">Tool</a>
          <a href="https://github.com/thisishammaddev/patchloop-ai" target="_blank" rel="noreferrer">Repository</a>
          <a href="https://patchloop-api.onrender.com/health" target="_blank" rel="noreferrer">API health</a>
        </nav>
      </footer>
    </main>
  );
}
