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
