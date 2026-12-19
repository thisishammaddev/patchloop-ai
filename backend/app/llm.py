"""LLM access with a safe mock fallback.

Keys are read only from environment variables. They are never logged,
returned by the API, or written to disk by this application.
"""
import os

import httpx


def _provider() -> tuple[str, str, str, str] | None:
    if os.getenv("OPENROUTER_API_KEY"):
        return (
            "openrouter",
            "https://openrouter.ai/api/v1",
            os.environ["OPENROUTER_API_KEY"],
            os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
        )
    if os.getenv("GROQ_API_KEY"):
        return (
            "groq",
            "https://api.groq.com/openai/v1",
            os.environ["GROQ_API_KEY"],
            os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
        )
    if os.getenv("GEMINI_API_KEY"):
        return (
            "gemini",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            os.environ["GEMINI_API_KEY"],
            os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
        )
    return None


def llm_mode() -> str:
    provider = _provider()
    return provider[0] if provider else "mock"


def generate(system: str, user: str) -> str | None:
    """Return model text, or None so callers can use deterministic mock output.

    When LangSmith tracing is enabled, the call is traced as an
    "llm_generate" run nested under the graph run that triggered it.
    """
    from .tracing import langsmith_enabled

    if langsmith_enabled():
        global _traced_generate
        if _traced_generate is None:
            from langsmith import traceable

            _traced_generate = traceable(name="llm_generate", run_type="llm")(_generate)
        return _traced_generate(system, user)
    return _generate(system, user)


_traced_generate = None


def _generate(system: str, user: str) -> str | None:
    provider = _provider()
    if provider is None:
        return None
    _name, base_url, api_key, model = provider
    timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "30") or "30")
    try:
        response = httpx.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": 0.2,
            },
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return None


def chat_with_tools(messages: list[dict], tools: list[dict]) -> dict | None:
    """One chat-completions call with function/tool calling.

    Returns the assistant message dict (content and/or tool_calls), or
    None in mock mode / on error so the agent can use its fallback router.
    """
    provider = _provider()
    if provider is None:
        return None
    _name, base_url, api_key, model = provider
    timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "30") or "30")
    try:
        response = httpx.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": messages,
                "tools": tools,
                "tool_choice": "auto",
                "temperature": 0.2,
            },
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]
    except Exception:
        return None
