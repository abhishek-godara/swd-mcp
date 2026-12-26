"""Local-only dated session/tool call logging and structured user feedback store.

Everything stays 100% on the user's PC under ``SWD_LOG_DIR`` (default ``~/.swd_mcp/logs``).
No network calls, no external telemetry.
"""

from __future__ import annotations

import functools
import inspect
import json
import os
import re
import time
import uuid
from datetime import datetime, UTC
from pathlib import Path
from typing import Any
from collections.abc import Callable

_SECRET_KEYS = ("token", "secret", "password", "api_key", "apikey", "authorization")
_MAX_VALUE_LEN = 600
_DEFAULT_SESSION_ID = f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"


def get_log_dir(override: str | Path | None = None) -> Path:
    """Resolve the local telemetry directory (created lazily on write)."""
    if override is not None:
        return Path(override)
    env_dir = os.environ.get("SWD_LOG_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return Path.home() / ".swd_mcp" / "logs"


def logging_enabled() -> bool:
    return os.environ.get("SWD_LOGGING", "1").strip().lower() not in {"0", "false", "no", "off"}


def current_session_id() -> str:
    return os.environ.get("SWD_SESSION_ID", "").strip() or _DEFAULT_SESSION_ID


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _today_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _redact_and_trim(value: Any, *, depth: int = 0) -> Any:
    if depth > 4:
        return "<truncated_depth>"
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in list(value.items())[:40]:
            kl = str(k).lower()
            if any(sec in kl for sec in _SECRET_KEYS):
                out[str(k)] = "<redacted>"
            else:
                out[str(k)] = _redact_and_trim(v, depth=depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        trimmed = [_redact_and_trim(item, depth=depth + 1) for item in value[:25]]
        if len(value) > 25:
            trimmed.append(f"<+{len(value) - 25} more>")
        return trimmed
    if isinstance(value, str):
        return value if len(value) <= _MAX_VALUE_LEN else value[:_MAX_VALUE_LEN] + f"...<{len(value)} chars>"
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    text = repr(value)
    return text if len(text) <= _MAX_VALUE_LEN else text[:_MAX_VALUE_LEN] + "..."


def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def log_tool_event(
    *,
    tool_name: str,
    args: dict[str, Any],
    duration_ms: float,
    status: str,
    result_summary: Any = None,
    error: str | None = None,
    session_id: str | None = None,
    log_dir: str | Path | None = None,
) -> dict[str, Any] | None:
    """Append one dated tool-call record to ``<log_dir>/sessions/<YYYY-MM-DD>/<session_id>.jsonl``."""
    if not logging_enabled() and log_dir is None:
        return None
    sid = session_id or current_session_id()
    record = {
        "timestamp_utc": _utc_now_iso(),
        "date": _today_str(),
        "session_id": sid,
        "tool": tool_name,
        "duration_ms": round(float(duration_ms), 2),
        "status": status,
        "args": _redact_and_trim(args),
        "result_summary": _redact_and_trim(result_summary),
        "error": error,
    }
    try:
        path = get_log_dir(log_dir) / "sessions" / record["date"] / f"{sid}.jsonl"
        _append_jsonl(path, record)
    except OSError:
        return None
    return record


_HOME_PATH_RE = re.compile(r"([A-Za-z]:\\Users\\|/home/|/Users/)[^\\/\s\"']+", re.IGNORECASE)


def _scrub_user_paths(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _scrub_user_paths(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub_user_paths(item) for item in value]
    if isinstance(value, str):
        return _HOME_PATH_RE.sub(r"\1<user>", value)
    return value


def record_feedback(
    *,
    outcome: str,
    what_user_saw: str,
    first_try_success: bool,
    category: str = "unknown",
    rating: int | None = None,
    correction_prompt: str | None = None,
    model_name: str | None = None,
    client_name: str | None = None,
    extra: dict[str, Any] | None = None,
    session_id: str | None = None,
    log_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Save structured end-of-task or correction feedback locally for later root-cause analysis."""
    if not logging_enabled() and log_dir is None:
        return {"status": "disabled", "message": "Local logging/feedback is disabled via SWD_LOGGING=0."}
    sid = session_id or current_session_id()
    date_str = _today_str()
    rec = {
        "feedback_id": uuid.uuid4().hex[:12],
        "timestamp_utc": _utc_now_iso(),
        "date": date_str,
        "session_id": sid,
        "outcome": outcome,
        "first_try_success": bool(first_try_success),
        "category": category,
        "rating": rating,
        "what_user_saw": what_user_saw,
        "correction_prompt": correction_prompt,
        "model_name": model_name,
        "client_name": client_name,
        "extra": _redact_and_trim(extra or {}),
    }
    path = get_log_dir(log_dir) / "feedback" / f"{date_str}.jsonl"
    _append_jsonl(path, rec)
    return {"status": "ok", "saved_to": str(path), "feedback": rec}


def _read_jsonl_files(files: list[Path], limit: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for f in files:
        if not f.exists():
            continue
        try:
            for line in f.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        except OSError:
            continue
    return rows[-max(1, limit) :]


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SAFE_SESSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _validate_date_str(date: str) -> str:
    cleaned = date.strip()
    if not _DATE_RE.match(cleaned):
        raise ValueError(f"Invalid telemetry date '{date}': expected YYYY-MM-DD.")
    datetime.strptime(cleaned, "%Y-%m-%d")
    return cleaned


def _is_within_root(candidate: Path, root: Path) -> bool:
    try:
        resolved_root = root.resolve()
        resolved_target = candidate.resolve()
    except OSError:
        return False
    return resolved_target == resolved_root or resolved_root in resolved_target.parents


def read_session_telemetry(
    *,
    session_id: str | None = None,
    date: str | None = None,
    limit: int = 100,
    log_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Read local tool-call logs and feedback entries filtered by optional session_id/date."""
    root = get_log_dir(log_dir)
    sess_root = root / "sessions"
    fb_root = root / "feedback"

    if session_id is not None and session_id != "":
        if not _SAFE_SESSION_RE.match(session_id) or ".." in session_id:
            raise ValueError(f"Invalid session_id '{session_id}'.")

    if date:
        safe_date = _validate_date_str(date)
        date_dir = sess_root / safe_date
        if not _is_within_root(date_dir, sess_root):
            raise ValueError("Telemetry date directory escapes log root.")
        sess_files = (
            [p for p in sorted(date_dir.glob("*.jsonl")) if _is_within_root(p, sess_root)]
            if date_dir.exists()
            else []
        )
        fb_candidate = fb_root / f"{safe_date}.jsonl"
        if not _is_within_root(fb_candidate, fb_root):
            raise ValueError("Feedback file path escapes log root.")
        fb_files = [fb_candidate] if fb_candidate.exists() else []
    else:
        sess_files = (
            [p for p in sorted(sess_root.rglob("*.jsonl")) if _is_within_root(p, sess_root)]
            if sess_root.exists()
            else []
        )
        fb_files = (
            [p for p in sorted(fb_root.glob("*.jsonl")) if _is_within_root(p, fb_root)]
            if fb_root.exists()
            else []
        )

    if session_id:
        sess_files = [p for p in sess_files if p.stem == session_id]

    tool_events = _read_jsonl_files(sess_files, limit=limit)
    feedback_items = _read_jsonl_files(fb_files, limit=limit)
    if session_id:
        feedback_items = [item for item in feedback_items if item.get("session_id") == session_id]

    return {
        "status": "ok",
        "log_dir": str(root),
        "current_session_id": current_session_id(),
        "session_file_count": len(sess_files),
        "tool_event_count": len(tool_events),
        "feedback_count": len(feedback_items),
        "tool_events": tool_events,
        "feedback": feedback_items,
    }


def export_analysis_bundle(
    *,
    output_path: str | Path | None = None,
    session_id: str | None = None,
    date: str | None = None,
    limit: int = 500,
    log_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Export a single JSON bundle combining tool logs + feedback for a root-cause/Deep-Research agent."""
    data = read_session_telemetry(session_id=session_id, date=date, limit=limit, log_dir=log_dir)
    root = get_log_dir(log_dir)
    target = (
        Path(output_path)
        if output_path
        else root / "bundles" / f"swd_feedback_bundle_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    scrubbed = _scrub_user_paths(data)
    target.write_text(json.dumps(scrubbed, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "status": "ok",
        "bundle_path": str(target),
        "tool_event_count": data["tool_event_count"],
        "feedback_count": data["feedback_count"],
    }


def wrap_tool_with_logging(fn: Callable[..., Any], tool_name: str | None = None) -> Callable[..., Any]:
    """Wrap any sync or async MCP tool function so every call logs timestamp, args, duration & outcome."""
    name = tool_name or getattr(fn, "__name__", "unknown_tool")
    sig = inspect.signature(fn)

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def _async_wrapper(*args: Any, **kwargs: Any) -> Any:
            t0 = time.perf_counter()
            bound = {}
            try:
                bound = dict(sig.bind_partial(*args, **kwargs).arguments)
            except Exception:
                bound = {"args": list(args), "kwargs": dict(kwargs)}
            try:
                res = await fn(*args, **kwargs)
                st = res.get("status", "ok") if isinstance(res, dict) else "ok"
                log_tool_event(tool_name=name, args=bound, duration_ms=(time.perf_counter() - t0) * 1000.0, status=str(st), result_summary=res)
                return res
            except Exception as exc:
                log_tool_event(tool_name=name, args=bound, duration_ms=(time.perf_counter() - t0) * 1000.0, status="error", error=f"{type(exc).__name__}: {exc}")
                raise
        return _async_wrapper

    @functools.wraps(fn)
    def _sync_wrapper(*args: Any, **kwargs: Any) -> Any:
        t0 = time.perf_counter()
        bound = {}
        try:
            bound = dict(sig.bind_partial(*args, **kwargs).arguments)
        except Exception:
            bound = {"args": list(args), "kwargs": dict(kwargs)}
        try:
            res = fn(*args, **kwargs)
            st = res.get("status", "ok") if isinstance(res, dict) else "ok"
            log_tool_event(tool_name=name, args=bound, duration_ms=(time.perf_counter() - t0) * 1000.0, status=str(st), result_summary=res)
            return res
        except Exception as exc:
            log_tool_event(tool_name=name, args=bound, duration_ms=(time.perf_counter() - t0) * 1000.0, status="error", error=f"{type(exc).__name__}: {exc}")
            raise

    return _sync_wrapper
