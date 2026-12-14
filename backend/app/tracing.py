"""LangSmith tracing for the LangGraph pipeline and LLM calls.

Tracing turns on only when a LangSmith API key is present in the environment
(LANGSMITH_API_KEY, or the older LANGCHAIN_API_KEY name) and tracing is not
explicitly switched off. The key is read from the environment only; it is
never logged, returned by the API, or written to disk.

When enabled, every graph run is traced in LangSmith (each agent node as a
step, tagged with run id / repo / issue title) and each LLM call is traced
as an "llm_generate" run. Traces include prompts, which can contain repo
code snippets — only enable this with a LangSmith project you own.
"""
import os

_FALSE = {"0", "false", "no", "off"}
DEFAULT_PROJECT = "issuetopr-ai"


def _key(env) -> str:
    return (env.get("LANGSMITH_API_KEY") or env.get("LANGCHAIN_API_KEY") or "").strip()


def _project(env) -> str:
    return (env.get("LANGSMITH_PROJECT") or env.get("LANGCHAIN_PROJECT") or DEFAULT_PROJECT).strip()


def langsmith_enabled(environ=None) -> bool:
    env = os.environ if environ is None else environ
    flag = (env.get("LANGSMITH_TRACING") or env.get("LANGCHAIN_TRACING_V2") or "").strip().lower()
    return bool(_key(env)) and flag not in _FALSE


def configure_langsmith(environ=None) -> dict:
    """Normalize LangSmith env vars so LangGraph/LangChain tracing picks them up.

    Supports both the current LANGSMITH_* names and the older LANGCHAIN_*
    names by mirroring whichever the user set. Returns a status dict that is
    safe to expose (no key material).
    """
    env = os.environ if environ is None else environ
    enabled = langsmith_enabled(env)
    if enabled:
        key, project = _key(env), _project(env)
        env["LANGSMITH_TRACING"] = "true"
        env["LANGCHAIN_TRACING_V2"] = "true"
        env["LANGSMITH_API_KEY"] = key
        env["LANGCHAIN_API_KEY"] = key
        env["LANGSMITH_PROJECT"] = project
        env["LANGCHAIN_PROJECT"] = project
        return {"enabled": True, "project": project}
    return {"enabled": False, "project": None}


def langsmith_status() -> dict:
    return configure_langsmith()
