"""Shared utilities for the Remote SolidWorks Lab Worker Kit."""

from __future__ import annotations

import hashlib
import hmac
import os
from pathlib import Path
from typing import Callable

try:
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request
    from starlette.responses import JSONResponse, Response
except ImportError:  # pragma: no cover - allows non-HTTP scripts to import _lab_common
    BaseHTTPMiddleware = object  # type: ignore
    Request = object  # type: ignore
    JSONResponse = object  # type: ignore
    Response = object  # type: ignore

KIT_DIR = Path(__file__).resolve().parent
REPO_ROOT = KIT_DIR.parent
LOGS_DIR = KIT_DIR / "logs"


def ensure_logs_dir() -> Path:
    """Ensure the lab_worker_kit/logs directory exists and return it."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    return LOGS_DIR


def load_env_file(env_path: Path | None = None) -> dict[str, str]:
    """Load key=value pairs from .env into os.environ (without overwriting existing vars).

    Uses python-dotenv if installed, with a pure-stdlib fallback.
    """
    target = env_path or (KIT_DIR / ".env")
    if not target.exists():
        # Also check repo root .env as secondary fallback
        alt = REPO_ROOT / ".env"
        if alt.exists():
            target = alt
        else:
            return {}

    try:
        from dotenv import dotenv_values  # type: ignore

        values = {k: v for k, v in dotenv_values(target).items() if v is not None}
    except ImportError:
        values = {}
        for raw_line in target.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                values[key] = val

    for k, v in values.items():
        os.environ.setdefault(k, v)
    return values


def hash_pin(pin: str) -> str:
    """Return a salted SHA-256 hash string for a curtain PIN."""
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def verify_pin(pin: str, stored_hash: str) -> bool:
    """Verify a plaintext PIN against a stored pbkdf2_sha256 or plain sha256 hash."""
    if not stored_hash:
        return False
    if stored_hash.startswith("pbkdf2_sha256$"):
        parts = stored_hash.split("$", 2)
        if len(parts) != 3:
            return False
        _, salt, expected = parts
        actual = hashlib.pbkdf2_hmac(
            "sha256", pin.encode("utf-8"), salt.encode("utf-8"), 100_000
        ).hex()
        return hmac.compare_digest(actual, expected)
    if stored_hash.startswith("sha256$"):
        expected = stored_hash.split("$", 1)[1]
        actual = hashlib.sha256(pin.encode("utf-8")).hexdigest()
        return hmac.compare_digest(actual, expected)
    # Fallback: plain hex sha256
    actual = hashlib.sha256(pin.encode("utf-8")).hexdigest()
    return hmac.compare_digest(actual, stored_hash)


class BearerAuthMiddleware(BaseHTTPMiddleware):
    """Strict Bearer token authentication middleware for Starlette/MCP HTTP servers."""

    def __init__(self, app, token_getter: Callable[[], str], realm: str = "sw-lab-worker") -> None:
        super().__init__(app)
        self._token_getter = token_getter
        self._realm = realm

    async def dispatch(self, request: Request, call_next) -> Response:
        expected = self._token_getter().strip()
        if not expected:
            return JSONResponse(
                {"error": "Server misconfigured: bearer token is not set"},
                status_code=503,
            )

        auth_header = request.headers.get("authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(
                {"error": "Unauthorized: missing Bearer token"},
                status_code=401,
                headers={"WWW-Authenticate": f'Bearer realm="{self._realm}"'},
            )

        provided = auth_header[7:].strip()
        if not hmac.compare_digest(provided, expected):
            return JSONResponse(
                {"error": "Unauthorized: invalid Bearer token"},
                status_code=401,
                headers={"WWW-Authenticate": f'Bearer realm="{self._realm}"'},
            )

        return await call_next(request)
