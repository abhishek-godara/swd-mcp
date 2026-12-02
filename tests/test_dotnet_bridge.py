"""Tests for the C#/.NET 8 SolidWorks COM sidecar and Python/DotNet backend toggle."""

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import subprocess
import threading
import time

import pytest

from sw_cad_ai.bridge import (
    BridgeStatus,
    DotNetSolidWorksBridge,
    ExecutionStatus,
    SolidWorksExecutor,
    capture_solidworks_visual,
    default_dotnet_exe_path,
    resolve_bridge_backend,
)
from sw_cad_ai.mcp_server import create_server


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_resolve_bridge_backend_and_release_exe_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SW_CAD_AI_BACKEND", raising=False)
    assert resolve_bridge_backend() == "python"

    monkeypatch.setenv("SW_CAD_AI_BACKEND", "dotnet")
    assert resolve_bridge_backend() == "dotnet"
    assert resolve_bridge_backend("python") == "python"

    with pytest.raises(ValueError, match="Unsupported SW_CAD_AI_BACKEND"):
        resolve_bridge_backend("invalid_backend")

    exe = default_dotnet_exe_path()
    assert exe is not None and exe.is_file(), "Release SwCadAi.DotNetBridge.exe must be built."


def test_live_dotnet_sidecar_exe_health_and_fail_closed() -> None:
    exe = default_dotnet_exe_path()
    assert exe is not None

    port = _free_port()
    prefix = f"http://127.0.0.1:{port}/"
    proc = subprocess.Popen(
        [str(exe), prefix],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        client = DotNetSolidWorksBridge(base_url=prefix, timeout_sec=2.0)
        health = {}
        for _ in range(30):
            if proc.poll() is not None:
                out, err = proc.communicate(timeout=2)
                raise AssertionError(
                    f"DotNet sidecar exited early (code={proc.returncode}): stdout={out!r}, stderr={err!r}"
                )
            health = client.health()
            if health.get("status") == "ok":
                break
            time.sleep(0.15)

        assert health.get("status") == "ok"
        assert health.get("backend") == "dotnet"
        assert "bound_pid" in health
        assert "bound_hwnd" in health
        assert "visible_sldworks_processes" in health

        # Never spawns duplicate hidden SolidWorks process when SLDWORKS.exe is already running or absent
        if not health.get("sldworks_running"):
            insp = client.inspect_active_document()
            assert insp.status == BridgeStatus.UNAVAILABLE
            assert insp.whats_wrong_count is None
            assert insp.bound_pid is None

            mates = client.inspect_assembly_mates()
            assert mates.status == BridgeStatus.UNAVAILABLE

            exec_res = SolidWorksExecutor(
                backend="dotnet",
                dotnet_bridge=client,
            ).execute("extrude_boss", {"depth_mm": 10.0})
            assert exec_res.status == ExecutionStatus.UNAVAILABLE
        else:
            # When SLDWORKS.exe IS running outside this isolated desktop, sidecar must fail closed
            # cleanly rather than spawning a hidden zombie process!
            before_count = len(health.get("running_pids", []))
            exec_res = SolidWorksExecutor(
                backend="dotnet",
                dotnet_bridge=client,
            ).execute("new_part", {})
            assert exec_res.status in {ExecutionStatus.OK, ExecutionStatus.UNAVAILABLE, ExecutionStatus.BLOCKED}
            after_health = client.health()
            assert len(after_health.get("running_pids", [])) == before_count
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_dotnet_backend_roundtrip_mock_http_and_mcp_toggle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_requests: list[tuple[str, str, dict | None]] = []
    shot_file = tmp_path / "Bracket_isometric.bmp"
    shot_file.write_bytes(b"BM_FAKE")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send_json(self, obj: dict) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            captured_requests.append(("GET", self.path, None))
            if self.path == "/inspect":
                self._send_json(
                    {
                        "status": "ok",
                        "sldworks_running": True,
                        "connected": True,
                        "title": "Bracket.SLDPRT",
                        "doc_type": "PART",
                        "units": "mm",
                        "whats_wrong_count": 0,
                        "whats_wrong_items": [],
                        "message": "Inspected via .NET",
                    }
                )
            elif self.path == "/inspect-mates":
                self._send_json(
                    {
                        "status": "ok",
                        "sldworks_running": True,
                        "connected": True,
                        "title": "Asm.SLDASM",
                        "component_count": 2,
                        "mate_count": 1,
                        "error_mate_count": 0,
                        "mates": [{"name": "Coincident1", "mate_type": "MateCoincident", "error_code": 0, "status": "ok"}],
                        "message": "Mates via .NET",
                    }
                )
            else:
                self._send_json({"status": "ok", "backend": "dotnet"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            captured_requests.append(("POST", self.path, body))
            if self.path == "/execute":
                self._send_json(
                    {
                        "status": "ok",
                        "action": body["action"],
                        "sldworks_running": True,
                        "connected": True,
                        "data": {"feature": body["action"]},
                        "whats_wrong_before": 0,
                        "whats_wrong_after": 0,
                        "new_whats_wrong_items": [],
                        "rolled_back": False,
                        "message": "Executed via .NET STA",
                    }
                )
            elif self.path == "/visual":
                self._send_json(
                    {
                        "status": "ok",
                        "sldworks_running": True,
                        "connected": True,
                        "title": "Bracket.SLDPRT",
                        "captured_views": [
                            {
                                "view_name": "isometric",
                                "image_path": str(shot_file),
                                "format": "bmp",
                                "width_px": 1280,
                                "height_px": 800,
                            }
                        ],
                        "whats_wrong_count": 0,
                        "whats_wrong_items": [],
                        "message": "Captured via .NET STA",
                    }
                )

    port = _free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{port}"
        monkeypatch.setenv("SW_CAD_AI_DOTNET_URL", url)
        monkeypatch.setenv("SW_CAD_AI_BACKEND", "dotnet")

        server = create_server()
        insp = asyncio.run(server.call_tool("inspect_solidworks_active", {}))
        insp_data = json.loads(insp.content[0].text)
        assert insp_data["status"] == "ok"
        assert insp_data["title"] == "Bracket.SLDPRT"

        exe = asyncio.run(
            server.call_tool(
                "execute_solidworks_action",
                {"action": "extrude_boss", "params": {"depth_mm": 12.0}},
            )
        )
        exe_data = json.loads(exe.content[0].text)
        assert exe_data["status"] == "ok"
        assert exe_data["message"] == "Executed via .NET STA"

        vis = capture_solidworks_visual(tmp_path, backend="dotnet")
        assert vis.status == BridgeStatus.OK
        assert len(vis.captured_views) == 1
        assert any(r[1] == "/execute" for r in captured_requests)
    finally:
        srv.shutdown()
        srv.server_close()


def test_dotnet_bridge_forwards_fourbar_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_posts: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            captured_posts.append(body)
            extra = {"constrained_status": 3, "is_fully_defined": True} if body["action"] == "sketch_defined_link" else {}
            payload = json.dumps(
                {
                    "status": "ok",
                    "action": body["action"],
                    "sldworks_running": True,
                    "connected": True,
                    "data": extra,
                    "whats_wrong_before": 0,
                    "whats_wrong_after": 0,
                    "new_whats_wrong_items": [],
                    "rolled_back": False,
                    "message": "ok",
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    port = _free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        dn = DotNetSolidWorksBridge(base_url=f"http://127.0.0.1:{port}")
        executor = SolidWorksExecutor(backend="dotnet", dotnet_bridge=dn)

        r1 = executor.execute("sketch_defined_link", {"L_mm": 120.0, "W_mm": 16.0, "hole_dia_mm": 8.0})
        assert r1.status == "ok"
        assert r1.data["constrained_status"] == 3

        r2 = executor.execute(
            "add_mate_by_ray",
            {
                "mate_type": "coincident",
                "ray1_pos_mm": [-40, 0, 2],
                "ray1_dir": [0, 0, 1],
                "ray2_pos_mm": [60, 0, 25],
                "ray2_dir": [0, 0, -1],
            },
        )
        assert r2.status == "ok"
        assert [p["action"] for p in captured_posts] == ["sketch_defined_link", "add_mate_by_ray"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_mcp_server_auto_routes_to_dotnet_when_health_is_reachable(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_paths: list[str] = []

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
            seen_paths.append(("GET", self.path))
            if self.path == "/health":
                self._send({"status": "ok", "backend": "dotnet", "bound_pid": 43004})
            elif self.path.startswith("/inspect"):
                self._send(
                    {
                        "status": "ok",
                        "sldworks_running": True,
                        "connected": True,
                        "title": "FourBar_CrankRocker.SLDASM",
                        "whats_wrong_count": 0,
                        "whats_wrong_items": [],
                        "message": "Auto-routed to .NET",
                    }
                )

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            seen_paths.append(("POST", self.path, body["action"]))
            self._send(
                {
                    "status": "ok",
                    "action": body["action"],
                    "sldworks_running": True,
                    "connected": True,
                    "data": {"auto": True},
                    "whats_wrong_before": 0,
                    "whats_wrong_after": 0,
                    "new_whats_wrong_items": [],
                    "rolled_back": False,
                    "message": "Auto-routed POST",
                }
            )

    port = _free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.delenv("SW_CAD_AI_BACKEND", raising=False)
        monkeypatch.setenv("SW_CAD_AI_DOTNET_URL", f"http://127.0.0.1:{port}")

        server = create_server()
        insp = asyncio.run(server.call_tool("inspect_solidworks_active", {}))
        insp_data = json.loads(insp.content[0].text)
        assert insp_data["title"] == "FourBar_CrankRocker.SLDASM"
        assert insp_data["message"] == "Auto-routed to .NET"

        exe = asyncio.run(server.call_tool("execute_solidworks_action", {"action": "list_open_docs", "params": {}}))
        exe_data = json.loads(exe.content[0].text)
        assert exe_data["data"]["auto"] is True
        assert ("GET", "/health") in seen_paths
        assert ("POST", "/execute", "list_open_docs") in seen_paths
    finally:
        srv.shutdown()
        srv.server_close()


def test_dotnet_bridge_forwards_v070_sketches_features_and_mates() -> None:
    posts: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            posts.append(body)
            act = body["action"]
            extra = (
                {"constrained_status": 3, "is_fully_defined": True}
                if act.startswith("sketch_defined_")
                else {"feature": act}
            )
            raw = json.dumps(
                {
                    "status": "ok",
                    "action": act,
                    "sldworks_running": True,
                    "connected": True,
                    "data": extra,
                    "whats_wrong_before": 0,
                    "whats_wrong_after": 0,
                    "new_whats_wrong_items": [],
                    "rolled_back": False,
                    "message": "ok",
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    port = _free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        dn = DotNetSolidWorksBridge(base_url=f"http://127.0.0.1:{port}")
        executor = SolidWorksExecutor(backend="dotnet", dotnet_bridge=dn)

        r_rect = executor.execute("sketch_defined_rectangle", {"width_mm": 60.0, "height_mm": 40.0, "centered": True})
        r_poly = executor.execute("sketch_defined_polygon", {"sides": 6, "inscribed_dia_mm": 22.0})
        r_prof = executor.execute(
            "sketch_defined_profile",
            {"points_mm": [[8, 0], [24, 0], [18, 45], [8, 45]], "revolve_axis_x_mm": 0.0},
        )
        assert r_rect.data["constrained_status"] == 3
        assert r_poly.data["constrained_status"] == 3
        assert r_prof.data["constrained_status"] == 3

        for act, params in [
            ("fillet", {"radius_mm": 2.0, "ray_origin_mm": [0, 20, 0], "ray_dir": [0, -1, 0]}),
            ("chamfer", {"distance_mm": 1.0, "angle_deg": 45.0}),
            ("hole_wizard", {"hole_type": "counterbore", "size": "M4", "through_all": True}),
            ("linear_pattern", {"count_1": 3, "spacing_1_mm": 15.0}),
            ("circular_pattern", {"count": 6, "total_angle_deg": 360.0}),
            ("mirror_feature", {"plane_name": "Right Plane", "feature_name": "Boss-Extrude1"}),
            ("sweep_boss", {"profile_name": "Sketch1", "path_name": "Sketch2"}),
            ("loft_boss", {"profile_names": ["Sketch1", "Sketch2"]}),
            ("create_ref_plane", {"base_plane": "Top Plane", "offset_mm": 25.0}),
            ("create_ref_axis", {"plane_1": "Front Plane", "plane_2": "Right Plane"}),
            ("add_mate_by_ray", {"mate_type": "screw", "ray1_origin_mm": [0, 0, 0], "ray1_dir": [1, 0, 0], "ray2_origin_mm": [10, 0, 0], "ray2_dir": [-1, 0, 0], "distance_mm": 2.0}),
            ("add_mate_by_ray", {"mate_type": "limit_angle", "ray1_origin_mm": [0, 0, 0], "ray1_dir": [0, 1, 0], "ray2_origin_mm": [0, 10, 0], "ray2_dir": [0, -1, 0], "min_angle_deg": 0.0, "max_angle_deg": 45.0}),
        ]:
            res = executor.execute(act, params)
            assert res.status == "ok"

        assert len(posts) == 15
    finally:
        srv.shutdown()
        srv.server_close()
