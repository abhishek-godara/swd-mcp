"""Tests for local dated MCP tool-call logging and structured user feedback (v3.1)."""

from __future__ import annotations

import json
from pathlib import Path

from sw_cad_ai.telemetry import (
    export_analysis_bundle,
    log_tool_event,
    read_session_telemetry,
    record_feedback,
    wrap_tool_with_logging,
)


def test_local_dated_logging_redacts_secrets_and_reads_back(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SWD_LOG_DIR", str(tmp_path))
    monkeypatch.setenv("SWD_LOGGING", "1")
    monkeypatch.setenv("SWD_SESSION_ID", "sess_test_1")

    def sample_tool(part_name: str, api_token: str = "secret123") -> dict:
        return {"status": "ok", "part_name": part_name, "len": 42}

    wrapped = wrap_tool_with_logging(sample_tool)
    res = wrapped("BracketA", api_token="top-secret-xyz")
    assert res["status"] == "ok"

    fb = record_feedback(
        outcome="partial",
        what_user_saw="Hole looked too close to edge",
        first_try_success=False,
        category="user_correction",
        rating=3,
        correction_prompt="Move hole 5 mm inward",
        model_name="gemini-helium",
    )
    assert fb["status"] == "ok"
    assert Path(fb["saved_to"]).exists()

    tel = read_session_telemetry(session_id="sess_test_1")
    assert tel["tool_event_count"] == 1
    assert tel["feedback_count"] == 1
    ev = tel["tool_events"][0]
    assert ev["tool"] == "sample_tool"
    assert ev["args"]["api_token"] == "<redacted>"
    assert ev["duration_ms"] >= 0.0
    assert tel["feedback"][0]["first_try_success"] is False

    bundle = export_analysis_bundle(session_id="sess_test_1")
    bp = Path(bundle["bundle_path"])
    assert bp.exists()
    data = json.loads(bp.read_text(encoding="utf-8"))
    assert data["tool_event_count"] == 1
    assert data["feedback_count"] == 1


def test_log_tool_event_respects_disable_flag(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SWD_LOG_DIR", str(tmp_path))
    monkeypatch.setenv("SWD_LOGGING", "0")
    assert log_tool_event(tool_name="noop", args={}, duration_ms=1.0, status="ok") is None
