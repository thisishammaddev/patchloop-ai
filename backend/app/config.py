import os


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


MAX_FIX_ATTEMPTS = int(env("MAX_FIX_ATTEMPTS", "3") or "3")
ALLOW_PR_CREATION = env("PATCHLOOP_ALLOW_PR_CREATION", "false").lower() == "true"
GITHUB_TOKEN = env("GITHUB_TOKEN")
CORS_ORIGINS = [o.strip() for o in env("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
