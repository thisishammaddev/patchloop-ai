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

## MCP server — use IssueToPR from your editor

IssueToPR AI is also an [MCP](https://modelcontextprotocol.io) server.
MCP (Model Context Protocol) is like a USB port for AI: any MCP client —
VS Code Copilot, Codex, Cursor, Claude Desktop, another agent — can plug in
and drive the same multi-agent fix pipeline as the dashboard, without opening
the website.

### The 6 tools

| Tool | What it does |
|---|---|
| `start_run(repo, issue_title, issue_body)` | Agents analyze the issue, investigate the code, write a fix, test it, review it, then pause for human approval |
| `get_run(run_id)` | One run: status, test/review verdicts, patch preview, PR link |
| `list_runs()` | All runs known to the server |
| `approve_run(run_id, feedback)` | The human approval step. Only then is a pull request created |
| `request_changes(run_id, feedback)` | Send the fix back to the Developer agent with feedback |
| `health()` | Service status and LLM mode |

Safety rule, same as the dashboard: **the AI never merges.** Approval creates
the pull request; a human merges it.

### How it works, in 30 seconds

1. You ask your editor AI: "Use issuetopr to fix this bug in my repo."
2. The editor sends a message to the MCP endpoint with your secret key:
   "call `start_run` with this repo and issue."
3. The agents run on the server: Analyst → Planner → Investigator →
   Developer → Tester → Reviewer.
4. The editor shows the result: fix ready, tests passed, waiting for approval.
5. You say "approve it" → the editor calls `approve_run` → a real PR is
   created on GitHub → you merge it yourself.

### Before you start: the secret key

The remote MCP endpoint is locked with a secret key (`MCP_API_KEY` on the
server). Every client must send it as a bearer token:

```text
Authorization: Bearer <your MCP secret>
```

Rules:

- The secret lives only in platform environment settings and your own
  machine's environment variables. Never in code, Git, chat, or screenshots.
- Only give the secret to people you fully trust. Whoever has it can start
  runs and approve PRs using the server owner's GitHub token and LLM credits.
- If a secret is ever shown in a screenshot or message, rotate it: set a new
  `MCP_API_KEY` on the server and update your local copy.

There are two ways to use the server:

- **Option A — connect to a deployed server** (fastest): someone already
  deployed IssueToPR and gave you the MCP URL + secret. Skip to
  [Connect your editor](#connect-your-editor).
- **Option B — deploy your own server**: clone this repo, deploy the backend,
  set your own keys. See [Deploy your own](#deploy-your-own-server) below.

### Deploy your own server

1. Clone the repo and deploy the backend (Render free tier works; the
   `backend/Dockerfile` is ready). Deploy the frontend too if you want the
   dashboard.
2. In the backend's environment settings, set:

```bash
OPENROUTER_API_KEY=<your LLM key>          # or GROQ_API_KEY / GEMINI_API_KEY
GITHUB_TOKEN=<your GitHub token>           # repo scope, for branches + PRs
PATCHLOOP_ALLOW_PR_CREATION=true           # allow real PRs after approval
MCP_API_KEY=<invent a long random secret>  # unlocks the MCP endpoint
CORS_ORIGINS=https://your-frontend-domain
```

Generate a strong MCP secret in PowerShell:

```powershell
[guid]::NewGuid().ToString() + [guid]::NewGuid().ToString()
```

3. Wait for the deploy to go live, then check health:

```powershell
Invoke-RestMethod https://your-backend-domain/health
```

You should see `"mcp": {"endpoint": "/mcp", "http_enabled": true, ...}`.
If `http_enabled` is `false`, `MCP_API_KEY` is not set on the server yet.

Your MCP endpoint is now: `https://your-backend-domain/mcp`

> Opening the MCP URL in a browser shows a friendly explanation message.
> That is correct — MCP is POST-only for AI clients, not a web page.
> A POST without the secret returns `{"error":"Unauthorized"}`: the lock works.

### Connect your editor

#### VS Code (GitHub Copilot)

1. In your project folder, create `.vscode/mcp.json`:

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "issuetopr-key",
      "description": "IssueToPR MCP secret",
      "password": true
    }
  ],
  "servers": {
    "issuetopr": {
      "type": "http",
      "url": "https://your-backend-domain/mcp",
      "headers": {
        "Authorization": "Bearer ${input:issuetopr-key}"
      }
    }
  }
}
```

The `inputs` block makes VS Code ask for the secret and store it securely —
the secret itself is never written into the file, so the file is safe to commit.

2. Save the file. Click **Start** above the `"issuetopr"` line.
3. Paste your MCP secret when asked.
4. Check the Output panel: `Connection state: Running` and
   `Discovered 6 tools`.
5. Open Copilot Chat, keep the mode on **Interactive** (step-by-step, asks
   permission before tool calls). Avoid Autopilot.
6. Pick a real model (GPT-5, Claude Sonnet, ...). Auto-routing modes like
   "Copilot Fusion" may pick small models that cannot see MCP tools.
7. Start a **new chat** (old chats started before the server was running do
   not pick up the tools) and send the prompt from
   [First fix through MCP](#first-fix-through-mcp).

#### Codex (VS Code extension / CLI)

Codex does not read VS Code's `mcp.json`. It has its own config file.

1. Save your secret as a Windows environment variable (PowerShell):

```powershell
setx ISSUETOPR_MCP_KEY "your-mcp-secret"
```

Wait for `SUCCESS: Specified value was saved.`

2. Open Codex's config file:

```powershell
mkdir $env:USERPROFILE\.codex -Force
notepad $env:USERPROFILE\.codex\config.toml
```

3. Add this block at the **very end** of the file and save (Ctrl+S):

```toml
[mcp_servers.issuetopr]
url = "https://your-backend-domain/mcp"
bearer_token_env_var = "ISSUETOPR_MCP_KEY"
```

⚠️ `bearer_token_env_var` must contain the **name** of the variable
(`"ISSUETOPR_MCP_KEY"`), **not** the secret itself. This is the most common
mistake: with the secret pasted there, Codex looks for a variable with that
crazy name, finds nothing, and the tools never appear.

4. **Fully close VS Code** (all windows) and open it again. Environment
   variables only load into new programs; reloading the window is not enough.
   If the variable still shows empty, launch VS Code from PowerShell so it
   inherits the secret:

```powershell
$env:ISSUETOPR_MCP_KEY = (Get-ItemProperty HKCU:\Environment).ISSUETOPR_MCP_KEY
code D:\path\to\your-project
```

5. Verify Codex loaded the server:

```powershell
codex mcp list
```

You should see a line like:

```text
issuetopr  https://your-backend-domain/mcp  ISSUETOPR_MCP_KEY  enabled  Bearer token
```

(If `codex` is not in your PATH, Codex is extension-only; the in-editor
checks below still work.)

6. In Codex, start a **new chat** and ask:

```text
List only the tools from the issuetopr MCP server. Do not edit any files.
```

Pass = it names `start_run`, `get_run`, `list_runs`, `approve_run`,
`request_changes`, `health`.

#### Cursor

Create `.cursor/mcp.json` in your project (or edit the global MCP settings):

```json
{
  "mcpServers": {
    "issuetopr": {
      "url": "https://your-backend-domain/mcp",
      "headers": {
        "Authorization": "Bearer your-mcp-secret"
      }
    }
  }
}
```

Keep this file out of Git if it contains the real secret (add it to
`.gitignore`), then restart Cursor and check Settings → MCP shows
`issuetopr` connected with 6 tools.

#### Claude Desktop (local stdio)

Claude Desktop can run the server locally from a clone of this repo.
Edit `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "issuetopr": {
      "command": "python",
      "args": ["-m", "app.mcp_server"],
      "cwd": "/path/to/patchloop-ai/backend",
      "env": {
        "OPENROUTER_API_KEY": "your LLM key",
        "GITHUB_TOKEN": "your GitHub token",
        "PATCHLOOP_ALLOW_PR_CREATION": "true"
      }
    }
  }
}
```

Install backend dependencies first (`pip install -r backend/requirements.txt`),
then restart Claude Desktop. The same stdio entrypoint works for any local
MCP client:

```bash
cd backend
python -m app.mcp_server
```

### First fix through MCP

Send this prompt to your editor AI (replace repo/title/body with your bug).
The first lines matter: without them, some editor AIs try to fix the code
themselves locally instead of calling your tool.

```text
IMPORTANT: Do not edit any files yourself. Do not fix the code in this
workspace. You must call the MCP tool named start_run from the issuetopr
MCP server. If that tool is not available to you, stop and tell me, do
not do the work yourself.

Call start_run with repo: owner/repo
Issue title: Short bug title
Issue body: What is broken, what should happen instead, and how to reproduce.
```

1. Allow the `start_run` tool call when asked.
2. Wait ~40 seconds while the agents work.
3. Pass = status `awaiting_human_review`, `test_passed: true`,
   `review_passed: true`, and a `run_id`. No PR exists yet — correct.
4. Read the patch summary. If it looks wrong, ask for changes instead:

```text
Request changes on that run using the issuetopr request_changes tool:
<your feedback>. Do not edit any files yourself.
```

5. If it looks right, approve:

```text
Approve that run using the issuetopr approve_run tool.
Do not edit any files yourself.
```

6. Pass = status `ready_for_merge` and a `pr_url`. Open the PR, review the
   diff on GitHub, and merge it yourself.
7. Pull the fix locally and run your tests:

```powershell
git pull
npm test
```

### Test the MCP endpoint from PowerShell (no editor needed)

These commands prove the server works before you debug any editor.

List the tools:

```powershell
$key = "your-mcp-secret"
Invoke-RestMethod -Method Post -Uri "https://your-backend-domain/mcp" -Headers @{Authorization="Bearer $key"; Accept="application/json, text/event-stream"} -ContentType "application/json" -Body '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'
```

Pass = the output contains the 6 tool names.

Call `health`:

```powershell
Invoke-RestMethod -Method Post -Uri "https://your-backend-domain/mcp" -Headers @{Authorization="Bearer $key"; Accept="application/json, text/event-stream"} -ContentType "application/json" -Body '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"health","arguments":{}}}'
```

Pass = `"status": "ok"` with your LLM mode.

Start a fix run:

```powershell
Invoke-RestMethod -Method Post -Uri "https://your-backend-domain/mcp" -Headers @{Authorization="Bearer $key"; Accept="application/json, text/event-stream"} -ContentType "application/json" -Body '{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"start_run","arguments":{"repo":"owner/repo","issue_title":"Short bug title","issue_body":"What is broken and what should happen instead."}}}'
```

Pass = `"status": "awaiting_human_review"` with a `run_id`. Copy the `run_id`.

Approve it (creates the PR):

```powershell
Invoke-RestMethod -Method Post -Uri "https://your-backend-domain/mcp" -Headers @{Authorization="Bearer $key"; Accept="application/json, text/event-stream"} -ContentType "application/json" -Body '{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"approve_run","arguments":{"run_id":"PASTE-RUN-ID-HERE"}}}'
```

Pass = `"status": "ready_for_merge"` with a `pr_url`.

### Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Browser shows `{"error":"Unauthorized"}` or an explanation message | Normal. MCP is POST-only and needs the secret | Test with the PowerShell commands above |
| PowerShell returns `Unauthorized` | Key in PowerShell ≠ `MCP_API_KEY` on the server | Use the exact secret saved on the server; if you rotated it, update your local copy |
| `/health` shows `"http_enabled": false` | `MCP_API_KEY` not set on the server | Set it in the backend environment settings and redeploy |
| VS Code: server Running, 6 tools discovered, but Copilot says tool not available | Chat started before the server, or auto-routed small model | New chat + pick a real model (GPT-5 / Claude Sonnet), not Copilot Fusion |
| Copilot/Codex tries to fix code itself locally | Prompt did not force tool use | Use the exact prompt from [First fix through MCP](#first-fix-through-mcp); stop it and undo local edits with `git checkout -- .` |
| Codex does not see issuetopr tools | `bearer_token_env_var` contains the secret instead of the variable name, or VS Code started before `setx` | Set `bearer_token_env_var = "ISSUETOPR_MCP_KEY"`, fully close VS Code, reopen (launch from PowerShell with the variable loaded if needed), new Codex chat |
| `$env:ISSUETOPR_MCP_KEY` prints nothing / `EMPTY` | Current program started before `setx` | Check it is saved: `if ((Get-ItemProperty HKCU:\Environment).ISSUETOPR_MCP_KEY) { "SAVED" } else { "NOT SAVED" }`, then launch VS Code from PowerShell as shown in the Codex steps |
| `codex` command not recognized in PowerShell | Codex is installed as a VS Code extension only | Use the in-editor checks; the server itself is unaffected |
| Run finishes but no PR | Run is still `awaiting_human_review`, or `PATCHLOOP_ALLOW_PR_CREATION` is not `true` on the server | Approve the run; check the server env var |
| First request is very slow | Free-tier backend waking from sleep | Wait ~1 minute and retry |

## Custom + External MCP servers (agent integration)

The project integrates **both** kinds of MCP server, and the built-in agent
uses tools from both at runtime, choosing per user query:

```text
User query
   │
   ▼
POST /agent ──► discovers tools at runtime from BOTH servers
   │                ├─ Custom MCP server: issuetopr (this project)
   │                │    start_run, get_run, list_runs, approve_run,
   │                │    request_changes, search_runs, run_stats, health
   │                │    backed by the agent pipeline + local SQLite DB
   │                └─ External MCP server: Render (official, hosted)
   │                     list_services, get_service, list_deploys, logs...
   │                     read-only subset only (list_*, get_*, query_*)
   ▼
LLM picks tool(s) ──► agent executes them on the owning server ──► answer
                      + trace of which server/tool was used
```

### 1. Custom MCP server (ours, with local database)

- Code: `backend/app/mcp_server.py`, database: `backend/app/db.py`
  (SQLite, path from `DATABASE_PATH`, default `data/issuetopr.db`).
- Every run is saved to the local database, so history survives restarts.
- Database tools: `search_runs(query, limit)` searches past runs by repo,
  title, status, or id; `run_stats()` returns totals by status, PR count,
  and distinct repos.
- The other tools drive the multi-agent fix pipeline (see the MCP guide
  above for connecting editors).

### 2. External MCP server (Render, official)

Why Render: this backend is deployed on Render, so Render's MCP server is
the natural external system — the agent can answer "is my service healthy?",
"what was the last deploy?", and "show recent logs" with live data.

- Code: `backend/app/external_mcp.py` (MCP client over streamable HTTP).
- Endpoint: `https://mcp.render.com/mcp`, auth: `Authorization: Bearer
  <RENDER_API_KEY>`.
- Safety: only read-only tools (`list_*`, `get_*`, `query_*`) are exposed to
  the agent. Write tools (create service, change env vars, trigger deploy)
  are filtered out, so the agent can observe the deployment, never change it.
- Setup: create a **read-only** API key in Render Dashboard → Account
  Settings → API Keys, then set it in the backend environment:

```bash
RENDER_API_KEY=rnd_...        # read-only key recommended
# optional override:
RENDER_MCP_URL=https://mcp.render.com/mcp
```

The key lives only in environment settings — never in code, Git, or chat.

### 3. The agent endpoint

`POST /agent` with `{"message": "..."}`. Bearer-protected with
`MCP_API_KEY` when that secret is set. For each query it:

1. Discovers tools from both MCP servers at runtime (nothing hardcoded).
2. Gives the combined, namespaced tool list (`issuetopr__*`, `render__*`)
   to the LLM.
3. Executes the tool(s) the LLM chooses, on the owning server, looping
   until the LLM answers (max 5 tool steps).
4. Returns `{reply, tools_used, servers, llm_mode}` — `tools_used` is the
   trace showing which server and tool answered, and `servers` lists what
   was discovered from each MCP server.

In mock mode (no LLM key) a deterministic keyword router picks tools
instead, so the integration still works offline: stats/history questions go
to the custom database tools, Render/deploy/service questions go to the
external Render tools.

Try it (PowerShell):

```powershell
$key = "your-mcp-secret"
$headers = @{Authorization="Bearer $key"; "Content-Type"="application/json"}

# Custom MCP server + local database:
Invoke-RestMethod -Method Post -Uri "https://your-backend-domain/agent" -Headers $headers -Body '{"message":"How many runs in total and how many PRs were created?"}'
Invoke-RestMethod -Method Post -Uri "https://your-backend-domain/agent" -Headers $headers -Body '{"message":"Search past runs about login bugs"}'

# External Render MCP server:
Invoke-RestMethod -Method Post -Uri "https://your-backend-domain/agent" -Headers $headers -Body '{"message":"List my Render services and their status"}'
Invoke-RestMethod -Method Post -Uri "https://your-backend-domain/agent" -Headers $headers -Body '{"message":"What was the last deploy of patchloop-api?"}'

# Both servers in one question:
Invoke-RestMethod -Method Post -Uri "https://your-backend-domain/agent" -Headers $headers -Body '{"message":"How many fix runs have I done, and is my Render backend service healthy?"}'
```

Check integration status any time via `GET /health`: it reports the custom
MCP tools, `database.runs_stored`, and `external_mcp.configured`.

## Guardrails

Layered guardrails (`backend/app/guardrails.py`) wrap the agents, following
the standard layered model: cheap deterministic checks first, human
approval last. Guardrails reduce risk; they do not remove it.

| Layer | Where it runs | What it does |
|---|---|---|
| Input filter | Before any agent/LLM call | Blocks prompt-injection attempts and harmful creation requests. Fixing security bugs is allowed — that is the product. |
| Secret & PII redaction | Input and output | API keys, GitHub/Render tokens, bearer secrets, and card numbers are stripped before reaching the LLM, database, or reply. |
| Rate limiting | Before expensive endpoints | Per-client caps: runs 5/min, chat 30/min, agent 20/min (env-tunable). |
| Tool permission limits | Around MCP tool calls | External Render MCP tools are read-only allowlisted; `list_environment_variables` and `query_render_postgres` are blocked; approve only works on runs awaiting review. |
| Human-in-the-loop | Before the sensitive action | No pull request is created without explicit human approval. The AI never merges. |
| Output safety | After the agent finishes | Replies are scanned and secrets/PII redacted before the user sees them. |

`GET /health` reports the active guardrail layers and rate limits.
Blocked inputs return a clear "Blocked by guardrails: ..." message
(HTTP 400 on `/runs`, 429 when rate-limited).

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
