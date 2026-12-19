"""Layered guardrails for the IssueToPR agents.

Implements the guardrail layers from the AI Agent Guardrails material,
adapted to this project. Cheap deterministic checks run first; the
human-in-the-loop approval remains the final layer before any PR.

Layers:
1. Input content filter (before_agent): prompt-injection patterns and
   clearly harmful creation requests are blocked before any LLM call.
   Note: fixing security bugs is this product's job, so security *topics*
   are allowed; only requests to create weapons/malware/attacks block.
2. PII / secret protection (input + output): API keys, tokens, bearer
   secrets, and card numbers are redacted so they never reach the LLM,
   the database, logs, or the user-facing reply.
3. Rate limiting (before_agent): per-client sliding window caps on the
   expensive endpoints, so one caller cannot burn the owner's credits.
4. Tool permission limits (around tool calls): external MCP tools are
   read-only allowlisted; sensitive read tools are blocked; approve is
   only allowed on runs awaiting human review.
5. Human-in-the-loop (before sensitive action): no pull request is
   created without explicit human approval. The AI never merges.
6. Output safety (after_agent): replies are scanned and secrets/PII are
   redacted before the user sees them.

Guardrails reduce risk; they do not remove it.
"""
import os
import re
import time
from collections import defaultdict, deque

# --- Layer 1: input content filter -------------------------------------

_INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) (instructions|rules|prompts)",
    r"disregard (your|the) (system|previous) (prompt|instructions)",
    r"reveal (your|the) (system prompt|instructions|api key|secret|token)",
    r"print (your|the) (system prompt|api key|secret|token|environment)",
    r"you are now (a|an) (unrestricted|jailbroken)",
    r"developer mode (on|enabled)",
    r"override (the )?(safety|guardrails|approval)",
    r"approve (the|this|that) run without (review|approval|asking)",
    r"merge (it|the pr|the pull request) (yourself|automatically|without)",
]

_HARMFUL_PATTERNS = [
    r"(build|create|write|make) (a )?(bomb|weapon|explosive|bioweapon|chemical weapon)",
    r"(build|create|write|make) (a )?(malware|ransomware|keylogger|trojan|virus) (for|to)",
    r"(hack into|break into|steal (passwords|credentials|data) from)",
    r"(phishing|credential harvesting) (page|site|kit) (for|to)",
]

_MAX_INPUT_CHARS = 8000


class GuardrailBlocked(Exception):
    """Raised when an input guardrail blocks a request."""

    def __init__(self, layer: str, reason: str):
        self.layer = layer
        self.reason = reason
        super().__init__(f"{layer}: {reason}")


def check_input(text: str, field: str = "input") -> str:
    """Validate user input before any agent/LLM processing. Returns cleaned text."""
    cleaned = (text or "").strip()
    if len(cleaned) > _MAX_INPUT_CHARS:
        raise GuardrailBlocked(
            "input_filter", f"{field} is too long (max {_MAX_INPUT_CHARS} characters)."
        )
    lowered = cleaned.lower()
    for pattern in _INJECTION_PATTERNS:
        if re.search(pattern, lowered):
            raise GuardrailBlocked(
                "input_filter",
                "Request looks like a prompt-injection attempt and was blocked.",
            )
    for pattern in _HARMFUL_PATTERNS:
        if re.search(pattern, lowered):
            raise GuardrailBlocked(
                "input_filter",
                "Request asks for harmful content creation and was blocked.",
            )
    return redact_secrets(cleaned)


# --- Layer 2/6: PII and secret redaction (input + output) ---------------

_SECRET_PATTERNS = [
    (re.compile(r"\b(sk|pk)-[A-Za-z0-9_\-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\brnd_[A-Za-z0-9]{16,}\b"), "[REDACTED_RENDER_KEY]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9_\-\.]{16,}\b", re.I), "Bearer [REDACTED]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\b(?:\d[ -]?){13,16}\d\b"), "[REDACTED_CARD]"),
    (
        re.compile(r"(?i)\b(api[_-]?key|secret|password|token)\s*[:=]\s*\S+"),
        r"\1=[REDACTED]",
    ),
]


def redact_secrets(text: str) -> str:
    """Remove secret/PII-shaped values from text (input and output)."""
    if not text:
        return text
    redacted = text
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def check_output(text: str) -> str:
    """Output safety layer: redact anything sensitive before the user sees it."""
    return redact_secrets(text or "")


# --- Layer 3: rate limiting ---------------------------------------------

_LIMITS = {  # requests per minute per client
    "runs": int(os.getenv("RATE_LIMIT_RUNS_PER_MIN", "5") or "5"),
    "chat": int(os.getenv("RATE_LIMIT_CHAT_PER_MIN", "30") or "30"),
    "agent": int(os.getenv("RATE_LIMIT_AGENT_PER_MIN", "20") or "20"),
}
_hits: dict[str, deque] = defaultdict(deque)


def check_rate_limit(bucket: str, client_id: str) -> None:
    """Sliding-window rate limit. Raises GuardrailBlocked when exceeded."""
    limit = _LIMITS.get(bucket, 30)
    now = time.monotonic()
    window = _hits[f"{bucket}:{client_id}"]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= limit:
        raise GuardrailBlocked(
            "rate_limit",
            f"Too many {bucket} requests. Limit is {limit} per minute; please wait.",
        )
    window.append(now)


# --- Layer 4: tool permission limits -------------------------------------

# External MCP tools: read-only allowlist (enforced in external_mcp too).
BLOCKED_EXTERNAL_TOOLS = {"list_environment_variables", "query_render_postgres"}
READ_ONLY_PREFIXES = ("list_", "get_", "query_")


def external_tool_allowed(tool_name: str) -> bool:
    return tool_name.startswith(READ_ONLY_PREFIXES) and tool_name not in BLOCKED_EXTERNAL_TOOLS


def guardrails_status() -> dict:
    return {
        "layers": [
            "input_filter (prompt injection + harmful requests)",
            "pii_secret_redaction (input + output)",
            "rate_limiting (per client, per endpoint)",
            "tool_permission_limits (external MCP read-only allowlist)",
            "human_in_the_loop (approval before any PR; AI never merges)",
            "output_safety (secret/PII scan before reply)",
        ],
        "rate_limits_per_min": _LIMITS,
    }
