# IssueToPR AI

A multi-agent AI dev team that converts a GitHub bug issue into a tested, human-approved pull request, solving the hours developers waste on reproducing, debugging, and fixing bugs manually.

## How it works

GitHub Issue -> Issue Analyst -> Planner -> Code Investigator -> Developer -> Tester -> Code Reviewer -> Human Developer Review -> Draft Pull Request -> Ready for Merge

- Failed tests loop back to the Developer Agent.
- Failed reviews loop back to the Developer Agent.
- The graph pauses for human approval before any PR is created.
- The AI never merges its own code.

## Tech stack

- Frontend: Next.js + TypeScript
- Backend: Python + FastAPI
- Agents: LangGraph + LangChain-compatible LLM calls
- LLMs: OpenRouter, Groq, or Gemini (mock mode when no key is set)
- Database: PostgreSQL-ready, in-memory checkpointer by default
- GitHub: Webhooks + REST API (dry-run PRs unless explicitly enabled)
- Deployment: Render (backend), Vercel (frontend)

## Security

- No API keys in code, chat, or Git. Use `.env.example` locally and platform environment variables in production.
- `.env` files are gitignored.
- GitHub webhooks are HMAC-verified when `GITHUB_WEBHOOK_SECRET` is set.
- PR creation is dry-run unless `PATCHLOOP_ALLOW_PR_CREATION=true`.
- Issue text is treated as untrusted input.

## Local run

Backend:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

## API

- `GET /health`
- `POST /runs` — create a run from an issue
- `GET /runs` — list runs
- `GET /runs/{run_id}` — run detail and agent timeline
- `POST /runs/{run_id}/approve` — human approves, draft PR is prepared
- `POST /runs/{run_id}/request-changes` — human sends work back to the Developer Agent
- `POST /webhooks/github` — GitHub issue webhook receiver
- `POST /chat` — context-aware Assistant chatbot (can approve / request changes / start runs)

## MCP server

IssueToPR AI is also an [MCP](https://modelcontextprotocol.io) server, so any
MCP client (Claude Desktop, Cursor, VS Code, another agent) can drive the same
fix pipeline as the dashboard. Tools:

- `start_run(repo, issue_title, issue_body)` — agents analyze, fix, test, review, then pause for human approval
- `get_run(run_id)` / `list_runs()` — status, test/review verdicts, patch preview, PR link
- `approve_run(run_id, feedback)` — the human approval step; only then is a PR created
- `request_changes(run_id, feedback)` — send the fix back to the Developer agent
- `health()` — service and LLM mode

Local (stdio), e.g. Claude Desktop `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "issuetopr": {
      "command": "python",
      "args": ["-m", "app.mcp_server"],
      "cwd": "/path/to/patchloop-ai/backend"
    }
  }
}
```

Remote (streamable HTTP): the deployed backend serves MCP at `POST /mcp`.
It is bearer-token protected and only enabled when `MCP_API_KEY` is set in the
server environment; clients send `Authorization: Bearer <MCP_API_KEY>`.
The key lives only in platform environment settings — never in code or chat.

## LangSmith tracing

The LangGraph pipeline is connected to [LangSmith](https://smith.langchain.com).
Set these in the server environment (Render dashboard) to turn tracing on:

```bash
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=<your LangSmith key>
LANGSMITH_PROJECT=issuetopr-ai
```

Every run then appears in LangSmith as a trace named `issuetopr:<repo>`,
tagged with run id, repo, and issue title; each agent node is a step and each
LLM call is an `llm_generate` run. Without a key, tracing stays off and the
app runs exactly as before. `GET /health` reports
`"langsmith": {"enabled": ..., "project": ...}` (never the key).
Traces include prompts, which can contain repo code snippets — only enable
this with a LangSmith project you own.
