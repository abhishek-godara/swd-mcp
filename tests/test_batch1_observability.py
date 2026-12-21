"""Offline tests for MCP Batch 1: dialogs, health/RAM, enriched mates, tree, features, sketch, visuals & add-ins."""

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading

import pytest

from sw_cad_ai.bridge import (
    BridgeStatus,
    DotNetSolidWorksBridge,
    SolidWorksAssemblyMatesResult,
    SolidWorksBridge,
    SolidWorksInspectionResult,
)
from sw_cad_ai.mcp_server import create_server


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_dialogs_detected_not_dropped_by_pydantic() -> None:
    sample_dialog = {
        "handle": 123456,
        "title": "SOLIDWORKS",
        "process_id": 9999,
        "dismissed": False,
        "class_name": "#32770",
        "body_text": "Save changes to Bracket.SLDPRT?",
        "buttons": [
            {"handle": 1, "control_id": 6, "label": "Yes", "enabled": True},
            {"handle": 2, "control_id": 7, "label": "No", "enabled": True},
        ],
        "risk_level": "destructive",
        "crop_path": None,
    }
    insp = SolidWorksInspectionResult.model_validate(
        {
            "status": "ok",
            "sldworks_running": True,
            "connected": True,
            "dialogs_detected": [sample_dialog],
            "message": "ok",
        }
    )
    assert len(insp.dialogs_detected) == 1
    assert insp.dialogs_detected[0].body_text == "Save changes to Bracket.SLDPRT?"
    assert insp.dialogs_detected[0].risk_level == "destructive"
    assert [b.label for b in insp.dialogs_detected[0].buttons] == ["Yes", "No"]

    mates = SolidWorksAssemblyMatesResult.model_validate(
        {
            "status": "ok",
            "sldworks_running": True,
            "connected": True,
            "mates": [
                {
                    "name": "Concentric1",
                    "mate_type": "MateConcentric",
                    "components": ["Base-1", "Arm-1"],
                    "entities": [
                        {
                            "index": 0,
                            "component_name": "Base-1",
                            "reference_type_code": 4,
                            "reference_type": "swMateEntity2ReferenceType_Cylinder",
                            "point_mm": [0.0, 0.0, 0.0],
                            "vector": [0.0, 0.0, 1.0],
                            "radius1_mm": 4.0,
                        }
                    ],
                    "alignment": 0,
                    "flipped": False,
                    "suppressed": False,
                    "dimensions": [],
                    "error_code": 0,
                    "status": "ok",
                }
            ],
            "dialogs_detected": [sample_dialog],
            "message": "ok",
        }
    )
    assert len(mates.dialogs_detected) == 1
    assert mates.mates[0].entities[0].component_name == "Base-1"
    assert mates.mates[0].entities[0].radius1_mm == 4.0


def test_python_health_and_memory_fallback() -> None:
    report = SolidWorksBridge(process_checker=lambda: False).get_health_and_memory()
    assert report.status == BridgeStatus.OK
    assert report.backend == "python"
    assert report.sldworks_running is False
    assert report.max_visible_tabs == 2


def test_batch1_mcp_tools_against_mock_dotnet_sidecar(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, payload: dict) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/health":
                self._send(
                    {
                        "status": "ok",
                        "backend": "dotnet",
                        "sldworks_running": True,
                        "running_pids": [4242],
                        "bound_pid": 4242,
                        "bound_hwnd": 888,
                        "visible_tab_count": 1,
                        "loaded_ref_doc_count": 5,
                        "max_visible_tabs": 2,
                        "sw_ram_mb": 1420.5,
                        "sys_total_ram_mb": 16384.0,
                        "sys_free_ram_mb": 7200.0,
                        "sys_used_pct": 56.0,
                        "is_hung": False,
                        "ram_warning": False,
                        "active_dialogs_count": 1,
                        "dialogs_detected": [
                            {"handle": 55, "title": "Mate Error", "process_id": 4242, "dismissed": False, "body_text": "Overdefined", "buttons": [], "risk_level": "warning"}
                        ],
                    }
                )
            elif path == "/dialogs":
                self._send(
                    {
                        "status": "ok",
                        "sldworks_running": True,
                        "running_pids": [4242],
                        "dialog_count": 1,
                        "dialogs": [
                            {
                                "handle": 55,
                                "title": "Mate Error",
                                "process_id": 4242,
                                "dismissed": False,
                                "body_text": "Cannot solve Concentric1",
                                "buttons": [{"handle": 56, "control_id": 1, "label": "Close", "enabled": True}],
                                "risk_level": "warning",
                            }
                        ],
                        "message": "Detected 1 dialog.",
                    }
                )
            elif path == "/inspect-tree":
                self._send({"status": "ok", "root_component_count": 2, "tree": [], "visible_tab_count": 1, "loaded_ref_doc_count": 2, "message": "ok"})
            elif path == "/inspect-features":
                self._send({"status": "ok", "feature_count": 3, "features": [], "message": "ok"})
            elif path == "/inspect-sketch":
                self._send({"status": "ok", "sketch_name": "Sketch1", "is_fully_defined": False, "unconstrained_point_count": 2, "message": "ok"})
            elif path == "/inspect-mates":
                self._send({"status": "ok", "sldworks_running": True, "connected": True, "mate_count": 1, "mates": [], "message": "ok"})
            elif path == "/addins":
                self._send({"status": "ok", "sw_revision": "34.0.0", "addin_count": 1, "addins": [{"guid": "{1}", "title": "SOLIDWORKS Motion", "description": "", "startup_enabled": True}], "message": "ok"})
            else:
                self._send({"status": "ok"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            if self.path == "/dialogs/respond":
                self._send(
                    {
                        "status": "ok",
                        "handle": body["handle"],
                        "action_taken": "button_click",
                        "button_label": body.get("button_label"),
                        "control_id": 1,
                        "dialog_still_open": False,
                        "message": "Clicked Close.",
                    }
                )
            elif self.path == "/mate-focus":
                self._send({"status": "ok", "mate_name": body["mate_name"], "captured_views": [], "entities": [], "message": "ok"})
            elif self.path == "/labeled-overview":
                self._send({"status": "ok", "captured_views": [], "color_legend": [], "message": "ok"})
            else:
                self._send({"status": "ok"})

    port = _free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        monkeypatch.setenv("SW_CAD_AI_DOTNET_URL", f"http://127.0.0.1:{port}")
        monkeypatch.setenv("SW_CAD_AI_BACKEND", "dotnet")
        server = create_server()

        health = json.loads(asyncio.run(server.call_tool("get_sw_health_and_memory", {})).content[0].text)
        assert health["sw_ram_mb"] == 1420.5
        assert health["loaded_ref_doc_count"] == 5
        assert health["active_dialogs_count"] == 1

        dlgs = json.loads(asyncio.run(server.call_tool("list_sw_dialogs", {})).content[0].text)
        assert dlgs["dialog_count"] == 1
        assert dlgs["dialogs"][0]["buttons"][0]["label"] == "Close"

        resp = json.loads(asyncio.run(server.call_tool("respond_sw_dialog", {"handle": 55, "button_label": "Close"})).content[0].text)
        assert resp["status"] == "ok"
        assert resp["dialog_still_open"] is False

        tree = json.loads(asyncio.run(server.call_tool("inspect_assembly_tree", {})).content[0].text)
        assert tree["root_component_count"] == 2

        feats = json.loads(asyncio.run(server.call_tool("inspect_component_features", {"component_name": "Arm-1"})).content[0].text)
        assert feats["feature_count"] == 3

        sk = json.loads(asyncio.run(server.call_tool("inspect_sketch_status", {"sketch_name": "Sketch1"})).content[0].text)
        assert sk["is_fully_defined"] is False
        assert sk["unconstrained_point_count"] == 2

        mates = json.loads(asyncio.run(server.call_tool("inspect_assembly_mates", {})).content[0].text)
        assert mates["status"] == "ok"

        focus = json.loads(asyncio.run(server.call_tool("capture_mate_focus", {"mate_name": "Concentric1", "output_dir": str(tmp_path)})).content[0].text)
        assert focus["mate_name"] == "Concentric1"

        ov = json.loads(asyncio.run(server.call_tool("capture_labeled_overview", {"output_dir": str(tmp_path)})).content[0].text)
        assert ov["status"] == "ok"

        addins = json.loads(asyncio.run(server.call_tool("list_installed_addins", {})).content[0].text)
        assert addins["addin_count"] == 1
    finally:
        srv.shutdown()
        srv.server_close()
