"""Tests for v1.1-fast-subassembly upgrades (Batch, Transform2, Flexible SubAsm, M2/M5 Actions)."""

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import socket
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from sw_cad_ai.assembly import plan_assembly_blueprint
from sw_cad_ai.bridge import (
    BridgeStatus,
    ExecutionStatus,
    SolidWorksBridge,
    SolidWorksExecutor,
    discover_solidworks_actions,
)
from sw_cad_ai.knowledge import EngineeringBrainStore
from sw_cad_ai.mcp_server import create_server


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_mock_sw_env(
    *,
    readonly_solving: bool = False,
) -> tuple[SolidWorksExecutor, list[tuple[str, Any]], Any]:
    calls: list[tuple[str, Any]] = []
    components: list[Any] = []

    class FakeTransform:
        def __init__(self, arr: list[float]) -> None:
            self.ArrayData = list(arr)

    class FakeComponent:
        def __init__(self, name: str, arr: list[float], solving: int = 0, fixed: bool = False) -> None:
            self.Name2 = name
            self.Transform2 = FakeTransform(arr)
            self._solving = solving
            self._fixed = fixed
            self.Visible = 1
            self.ReferencedConfiguration = "Default"
            self.ExcludeFromBOM = False

        @property
        def Solving(self) -> int:
            return self._solving

        @Solving.setter
        def Solving(self, val: int) -> None:
            if readonly_solving:
                raise AttributeError("Solving is read-only; use CompConfigProperties6")
            self._solving = int(val)
            calls.append(("set_solving_prop", (self.Name2, int(val))))

        def IsSuppressed(self) -> bool:
            return False

        def IsFixed(self) -> bool:
            return self._fixed

        def GetSuppression2(self) -> int:
            return 2

        def IsEnvelope(self) -> bool:
            return False

        def Select4(self, append: bool, _data: Any, _mark: bool = False) -> bool:
            calls.append(("comp_select", (self.Name2, append)))
            return True

    comp_base = FakeComponent(
        "ChassisSubAsm-1",
        [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.01, 0.02, 0.03, 1, 0, 0, 0],
        solving=0,
        fixed=True,
    )
    comp_arm = FakeComponent(
        "LinkageSubAsm-1",
        [0, 1, 0, -1, 0, 0, 0, 0, 1, 0.05, 0.0, 0.0, 1, 0, 0, 0],
        solving=1,
        fixed=False,
    )
    components.extend([comp_base, comp_arm])

    # Dimensions for list_dimensions & set_dimension
    class FakeDim:
        def __init__(self, full_name: str, name: str, sys_val: float, dim_type: int) -> None:
            self.FullName = full_name
            self.Name = name
            self.SystemValue = sys_val
            self._dim_type = dim_type

        def GetType(self) -> int:
            return self._dim_type

        def SetSystemValue3(self, new_val: float, _which: int, _cfgs: Any) -> None:
            calls.append(("SetSystemValue3", (self.FullName, new_val)))
            self.SystemValue = float(new_val)

    d1 = FakeDim("D1@Sketch1", "D1", 0.045, 0)  # 45 mm
    d2 = FakeDim("D2@Sketch1", "D2", math.radians(30.0), 1)  # 30 deg

    class FakeDispDim:
        def __init__(self, dim: FakeDim, nxt: Any = None) -> None:
            self._dim = dim
            self._nxt = nxt

        def GetDimension2(self, _idx: int = 0) -> FakeDim:
            return self._dim

    disp2 = FakeDispDim(d2, None)
    disp1 = FakeDispDim(d1, disp2)

    class FakeFeature:
        def __init__(self, name: str, feat_type: str, first_disp: Any = None) -> None:
            self.Name = name
            self._type = feat_type
            self._first_disp = first_disp

        def GetTypeName2(self) -> str:
            return self._type

        def GetFirstDisplayDimension(self) -> Any:
            return self._first_disp

        def GetNextDisplayDimension(self, cur: Any) -> Any:
            return getattr(cur, "_nxt", None)

        def GetFirstSubFeature(self) -> Any:
            return None

        def GetNextFeature(self) -> Any:
            return None

    sketch_feat = FakeFeature("Sketch1", "ProfileFeature", disp1)

    state: dict[str, Any] = {"material": ("", ""), "whats_wrong": ([], [], [])}

    class FakeDoc:
        def __init__(self) -> None:
            self.LengthUnit = 0
            self.Extension = SimpleNamespace(
                GetWhatsWrong=lambda: state["whats_wrong"],
                SelectByID2=lambda name, etype, *_args: calls.append(("SelectByID2", (name, etype))) or True,
                CreateMassProperty=lambda: SimpleNamespace(
                    Density=2700.0,
                    Mass=0.135,
                    Volume=5e-5,
                    SurfaceArea=0.012,
                    CenterOfMass=[0.01, 0.02, 0.005],
                ),
            )

        def GetTitle(self) -> str:
            return "TopAsm.SLDASM"

        def GetPathName(self) -> str:
            return r"D:\temp\TopAsm.SLDASM"

        def GetType(self) -> int:
            return 2

        def ForceRebuild3(self, top_only: bool) -> bool:
            calls.append(("ForceRebuild3", top_only))
            return True

        def ClearSelection2(self, all_sel: bool) -> None:
            calls.append(("ClearSelection2", all_sel))

        def GetComponents(self, _top_only: bool) -> list[Any]:
            return list(components)

        def AddComponent5(self, cpath: str, _cfg_opt: int, _cfg: str, _use_cfg: bool, _c: str, xm: float, ym: float, zm: float) -> Any:
            cname = f"Inserted-{len(components) + 1}"
            comp = FakeComponent(cname, [1, 0, 0, 0, 1, 0, 0, 0, 1, xm, ym, zm, 1, 0, 0, 0])
            components.append(comp)
            calls.append(("AddComponent5", (cpath, xm, ym, zm)))
            return comp

        def CompConfigProperties6(self, supp: int, solving: int, vis: bool, use_cfg: bool, cfg: str, excl: bool, is_env: bool, save_opt: int) -> bool:
            calls.append(("CompConfigProperties6", (supp, solving, vis, cfg)))
            for c in components:
                if calls[-2][0] == "comp_select" and calls[-2][1][0] == c.Name2:
                    c._solving = solving
            return True

        def FirstFeature(self) -> Any:
            return sketch_feat

        def Parameter(self, name: str) -> Any:
            for dim in (d1, d2):
                if name in (dim.FullName, dim.Name):
                    return dim
            return None

        def SetMaterialPropertyName2(self, cfg: str, db: str, mat: str) -> None:
            calls.append(("SetMaterialPropertyName2", (cfg, db, mat)))
            state["material"] = (mat, db or "SOLIDWORKS Materials")

        def GetMaterialPropertyName2(self, _cfg: str) -> tuple[str, str]:
            return state["material"]

        def AddMate5(
            self,
            mtype_id: int,
            align: int,
            flip: bool,
            dist_m: float,
            min_m: float,
            max_m: float,
            g_a: float,
            g_b: float,
            ang_rad: float,
            min_ang: float,
            max_ang: float,
            lock_rot: bool,
            for_pos: bool,
            mate_opt: int,
        ) -> Any:
            calls.append(("AddMate5", (mtype_id, align, flip, g_a, g_b)))
            return object()

    doc = FakeDoc()
    math_util = SimpleNamespace(
        CreateTransform=lambda arr: FakeTransform(list(arr)),
    )
    sw_app = SimpleNamespace(
        ActiveDoc=doc,
        OpenDoc6=lambda *args: calls.append(("OpenDoc6", args)),
        GetMathUtility=lambda: math_util,
    )
    bridge = SolidWorksBridge(
        process_checker=lambda: True,
        com_connector=lambda: sw_app,
    )
    return SolidWorksExecutor(bridge=bridge, backend="python"), calls, doc


def test_execute_batch_report_python_and_stop_on_error() -> None:
    executor, calls, _doc = _make_mock_sw_env()

    report = executor.execute_batch_report(
        actions=[
            {
                "action": "add_component",
                "params": {
                    "component_path": r"D:\parts\GearA.SLDPRT",
                    "x_mm": 25.0,
                    "rotation_deg": [0.0, 0.0, 90.0],
                },
            },
            {
                "action": "set_component_solving",
                "params": {"component_name": "ChassisSubAsm-1", "flexible": True},
            },
            {
                "action": "add_mate_by_entity_name",
                "params": {
                    "mate_type": "gear",
                    "entity1_name": "PitchAxis@GearA-1",
                    "entity2_name": "PitchAxis@GearB-1",
                    "ratio_num": 16,
                    "ratio_den": 48,
                    "reverse": True,
                },
            },
        ],
        stop_on_error=True,
        rollback_on_error=True,
    )
    assert report.status == ExecutionStatus.OK
    assert report.total_steps == 3
    assert report.executed_steps == 3
    assert report.succeeded_steps == 3
    assert report.failed_step_index is None
    assert report.whats_wrong_count == 0
    assert report.results[0].data["transform_applied"] is True
    assert report.results[1].data["solving_mode"] == "flexible"
    assert report.results[2].data["mate_type_id"] == 10
    assert report.results[2].data["ratio_num"] == 16.0
    assert report.results[2].data["ratio_den"] == 48.0
    assert report.results[2].data["reverse"] is True
    assert any(c[0] == "AddMate5" and c[1] == (10, 0, True, 16.0, 48.0) for c in calls)

    # stop_on_error=True halts on step index 1 when step 1 is unknown/blocked
    fail_report = executor.execute_batch_report(
        actions=[
            {"action": "list_dimensions", "params": {}},
            {"action": "nonexistent_action", "params": {}},
            {"action": "list_dimensions", "params": {}},
        ],
        stop_on_error=True,
    )
    assert fail_report.status == ExecutionStatus.BLOCKED
    assert fail_report.executed_steps == 2
    assert fail_report.succeeded_steps == 1
    assert fail_report.failed_step_index == 1


def test_mcp_execute_solidworks_batch_dotnet_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    posted: list[tuple[str, dict]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            raw = json.dumps({"status": "ok", "backend": "dotnet"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            posted.append((self.path, body))
            resp = {
                "status": "ok",
                "total_steps": len(body["actions"]),
                "executed_steps": len(body["actions"]),
                "succeeded_steps": len(body["actions"]),
                "failed_step_index": None,
                "stop_on_error": body["stop_on_error"],
                "rollback_on_error": body["rollback_on_error"],
                "results": [
                    {
                        "status": "ok",
                        "action": item["action"],
                        "sldworks_running": True,
                        "connected": True,
                        "data": {"step": i},
                        "whats_wrong_before": 0,
                        "whats_wrong_after": 0,
                        "new_whats_wrong_items": [],
                        "rolled_back": False,
                        "message": "ok",
                    }
                    for i, item in enumerate(body["actions"])
                ],
                "whats_wrong_count": 0,
                "whats_wrong_items": [],
                "message": "Batch executed 2/2 step(s) successfully.",
            }
            raw = json.dumps(resp).encode("utf-8")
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
        monkeypatch.setenv("SW_CAD_AI_DOTNET_URL", f"http://127.0.0.1:{port}")
        monkeypatch.setenv("SW_CAD_AI_BACKEND", "dotnet")
        server = create_server()
        res = asyncio.run(
            server.call_tool(
                "execute_solidworks_batch",
                {
                    "actions": [
                        {"action": "add_component", "params": {"component_path": "PartA.SLDPRT", "rotation_deg": [0, 0, 90]}},
                        {"action": "set_component_solving", "params": {"component_name": "PartA-1", "flexible": True}},
                    ],
                    "stop_on_error": True,
                    "rollback_on_error": True,
                },
            )
        )
        assert not res.is_error
        data = json.loads(res.content[0].text)
        assert data["status"] == "ok"
        assert data["succeeded_steps"] == 2
        assert data["whats_wrong_count"] == 0
        assert posted[0][0] == "/execute_batch"
        assert len(posted[0][1]["actions"]) == 2
    finally:
        srv.shutdown()
        srv.server_close()


def test_transform2_add_component_and_inspect_transforms() -> None:
    executor, _calls, doc = _make_mock_sw_env()

    # 1. inspect_assembly_mates includes transform_matrix, position_mm, rotation_matrix, solving
    insp = executor._bridge.inspect_assembly_mates()
    assert insp.status == BridgeStatus.OK
    assert len(insp.components) == 2
    c0, c1 = insp.components[0], insp.components[1]
    assert c0.solving == "rigid"
    assert c0.position_mm == pytest.approx([10.0, 20.0, 30.0])
    assert c0.transform_matrix is not None and len(c0.transform_matrix) == 16
    assert c1.solving == "flexible"
    assert c1.rotation_matrix == [[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]

    # 2. inspect_assembly_transforms action returns same transforms cleanly
    xf_res = executor.execute("inspect_assembly_transforms", {})
    assert xf_res.status == ExecutionStatus.OK
    assert xf_res.data["component_count"] == 2
    assert xf_res.data["components"][1]["position_mm"] == pytest.approx([50.0, 0.0, 0.0])

    # 3. add_component with explicit 16-float transform_matrix & rotation_deg
    custom_xform = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.02, 0.03, 0.04, 1.0, 0.0, 0.0, 0.0]
    add_res = executor.execute(
        "add_component",
        {"component_path": r"D:\parts\Wheel.SLDPRT", "transform_matrix": custom_xform},
    )
    assert add_res.status == ExecutionStatus.OK
    assert add_res.data["transform_applied"] is True
    assert doc.GetComponents(False)[-1].Transform2.ArrayData == pytest.approx(custom_xform)

    rot_res = executor.execute(
        "insert_component",
        {"component_path": r"D:\parts\Arm.SLDPRT", "x_mm": 100.0, "rotation_deg": [0.0, 0.0, 90.0]},
    )
    assert rot_res.status == ExecutionStatus.OK
    mat = doc.GetComponents(False)[-1].Transform2.ArrayData
    assert mat[0] == pytest.approx(0.0, abs=1e-9)
    assert mat[1] == pytest.approx(1.0, abs=1e-9)
    assert mat[3] == pytest.approx(-1.0, abs=1e-9)
    assert mat[4] == pytest.approx(0.0, abs=1e-9)
    assert mat[9] == pytest.approx(0.1, abs=1e-9)


def test_set_component_solving_and_m2_m5_actions_and_catalog() -> None:
    executor, _calls, _doc = _make_mock_sw_env(readonly_solving=True)

    # Fallback through CompConfigProperties6 when Solving is read-only
    solv_res = executor.execute(
        "set_component_solving",
        {"component_name": "ChassisSubAsm-1", "flexible": True},
    )
    assert solv_res.status == ExecutionStatus.OK
    assert solv_res.data["solving_mode"] == "flexible"

    # list_dimensions & set_dimension (mm & deg)
    dims_res = executor.execute("list_dimensions", {})
    assert dims_res.status == ExecutionStatus.OK
    assert dims_res.data["count"] == 2
    assert dims_res.data["dimensions"][0]["value"] == pytest.approx(45.0)
    assert dims_res.data["dimensions"][0]["unit"] == "mm"
    assert dims_res.data["dimensions"][1]["value"] == pytest.approx(30.0)
    assert dims_res.data["dimensions"][1]["unit"] == "deg"

    set_lin = executor.execute("set_dimension", {"name": "D1@Sketch1", "value_mm": 62.5})
    assert set_lin.status == ExecutionStatus.OK
    assert set_lin.data["old_value"] == pytest.approx(45.0)
    assert set_lin.data["new_value"] == pytest.approx(62.5)
    assert set_lin.data["rebuilt"] is True

    set_ang = executor.execute("set_dimension", {"name": "D2@Sketch1", "value_deg": 45.0})
    assert set_ang.status == ExecutionStatus.OK
    assert set_ang.data["unit"] == "deg"
    assert set_ang.data["new_value"] == pytest.approx(45.0)

    # set_material
    mat_res = executor.execute("set_material", {"material_name": "6061 Alloy", "database": "SOLIDWORKS Materials"})
    assert mat_res.status == ExecutionStatus.OK
    assert mat_res.data["material_name"] == "6061 Alloy"
    assert mat_res.data["mass_properties"]["density_kg_m3"] == 2700.0
    assert mat_res.data["mass_properties"]["mass_g"] == pytest.approx(135.0)

    # Catalog discovery checks
    all_actions = {a.name: a for a in discover_solidworks_actions(query="", limit=100).matches}
    for expected in (
        "add_component",
        "inspect_assembly_transforms",
        "set_component_solving",
        "list_dimensions",
        "set_dimension",
        "set_material",
    ):
        assert expected in all_actions
    assert "ratio_num" in all_actions["add_mate_by_entity_name"].params_schema
    assert "ratio_den" in all_actions["add_mate_by_entity_name"].params_schema
    assert "reverse" in all_actions["add_mate_by_entity_name"].params_schema
    assert "transform_matrix" in all_actions["add_component"].params_schema
    assert "rotation_deg" in all_actions["add_component"].params_schema


def test_mandatory_subassembly_rule_in_mentor_brain_and_blueprint() -> None:
    server = create_server()
    prompt_res = asyncio.run(
        server.get_prompt("senior_solidworks_mentor", {"goal": "robot rover chassis", "mode": "engineering"})
    )
    prompt_text = prompt_res.messages[0].content.text
    assert "MANDATORY SUB-ASSEMBLY DECOMPOSITION" in prompt_text
    assert "execute_solidworks_batch" in prompt_text
    assert "Transform2" in prompt_text
    assert "set_component_solving(flexible=True)" in prompt_text

    with EngineeringBrainStore(db_path=":memory:") as brain:
        consult = brain.consult("flapping wing mechanism 1:1 CNC aluminum functional")
        assert consult.solidworks_playbook["version"] == "0.9.5"
        assert any("MANDATORY SUB-ASSEMBLY DECOMPOSITION" in r for r in consult.solidworks_playbook["rules"])
        assert "mandatory_subassembly_decomposition" in consult.dual_gate_protocol
        assert "set_component_solving(flexible=True)" in consult.dual_gate_protocol["mandatory_subassembly_decomposition"]

    bp = plan_assembly_blueprint(
        "SmartBird-style flapping wing drive and articulated wing linkage",
        use_embeddings=False,
    )
    assert bp.subassembly_rule_enforced is True
    assert "execute_solidworks_batch" in bp.subassembly_policy
    assert "set_component_solving(flexible=True)" in bp.subassembly_policy
    assert len(bp.subassembly_decomposition_plan) >= 2
    assert any(step["solving_mode"] == "flexible" for step in bp.subassembly_decomposition_plan)
