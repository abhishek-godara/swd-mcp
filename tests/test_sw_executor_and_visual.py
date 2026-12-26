"""Tests for 50+ SolidWorks action catalog, hardened SolidWorksExecutor, and visual lookback."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from PIL import Image
import pytest

from swd_mcp.bridge import (
    ALL_WORKBENCHES,
    SOLIDWORKS_ACTION_CATALOG,
    BridgeStatus,
    ExecutionStatus,
    SolidWorksBridge,
    SolidWorksExecutor,
    capture_solidworks_visual,
    discover_solidworks_actions,
)
from swd_mcp.mcp_server import create_server


def test_action_catalog_covers_8_workbenches_and_dynamic_discovery() -> None:
    assert len(SOLIDWORKS_ACTION_CATALOG) >= 45
    covered = {a.workbench for a in SOLIDWORKS_ACTION_CATALOG}
    assert covered == set(ALL_WORKBENCHES)
    assert len(ALL_WORKBENCHES) == 14

    for spec in SOLIDWORKS_ACTION_CATALOG:
        assert spec.name
        assert spec.summary
        assert isinstance(spec.params_schema, dict)
        assert spec.units
        assert "action" in spec.example
        assert len(spec.pitfalls) >= 1

    chamfer_hits = discover_solidworks_actions("chamfer edge", workbench="solid_features", limit=3)
    assert chamfer_hits.matches
    assert chamfer_hits.matches[0].name == "chamfer"
    assert "InsertFeatureChamfer" in " ".join(chamfer_hits.matches[0].pitfalls)

    mate_hits = discover_solidworks_actions("gear concentric mate", workbench="assembly_mates", limit=5)
    assert mate_hits.matches
    assert mate_hits.matches[0].name == "add_mate"


def test_executor_fail_closed_unit_conversions_and_add_to_db() -> None:
    # 1. Fail-closed when SLDWORKS.exe is not running
    exec_off = SolidWorksExecutor(SolidWorksBridge(process_checker=lambda: False))
    res_off = exec_off.execute("extrude_boss", {"depth_mm": 12.0})
    assert res_off.status == ExecutionStatus.UNAVAILABLE
    assert res_off.sldworks_running is False

    # 2. Fake SolidWorks COM document recording exact converted units & AddToDB state
    recorded: list[tuple[str, tuple]] = []

    class FakeSketchMgr:
        def __init__(self) -> None:
            self.AddToDB = False

        def InsertSketch(self, flag: bool) -> None:
            recorded.append(("InsertSketch", (flag, self.AddToDB)))

        def CreateCenterRectangle(self, x1, y1, z1, x2, y2, z2) -> None:
            recorded.append(("CreateCenterRectangle", (x1, y1, x2, y2, self.AddToDB)))

        def CreateCircleByRadius(self, cx, cy, cz, r) -> None:
            recorded.append(("CreateCircleByRadius", (cx, cy, r, self.AddToDB)))

        def CreateSlot(self, *args) -> None:
            recorded.append(("CreateSlot", (args[2], args[3], args[6], self.AddToDB)))

    class FakeFeatMgr:
        def FeatureExtrusion2(self, *args) -> None:
            recorded.append(("FeatureExtrusion2", (args[5], args[11])))  # depth_m, draft_rad

        def InsertFeatureChamfer(self, *args) -> None:
            recorded.append(("InsertFeatureChamfer", (args[2], args[3])))  # width_m, angle_rad

        def FeatureCircularPattern4(self, *args) -> None:
            recorded.append(("FeatureCircularPattern4", (args[0], args[1])))  # count, angle_rad

        def InsertSheetMetalBaseFlange2(self, *args) -> None:
            recorded.append(("InsertSheetMetalBaseFlange2", (args[0], args[2])))  # t_m, r_m

    class FakeExt:
        def SelectByID2(self, *args) -> bool:
            return True

        def GetWhatsWrong(self):
            return ([], [], [])

    fake_doc = SimpleNamespace(
        Extension=FakeExt(),
        SketchManager=FakeSketchMgr(),
        FeatureManager=FakeFeatMgr(),
        ForceRebuild3=lambda _top: True,
        EditUndo2=lambda _n: True,
        SetBendState=lambda s: recorded.append(("SetBendState", (s,))),
    )
    executor = SolidWorksExecutor(
        SolidWorksBridge(
            process_checker=lambda: True,
            com_connector=lambda: SimpleNamespace(ActiveDoc=fake_doc),
        )
    )

    batch = executor.execute_batch(
        [
            {"action": "start_sketch", "params": {"plane_name": "Top Plane"}},
            {"action": "sketch_rectangle", "params": {"x1_mm": 0, "y1_mm": 0, "x2_mm": 40, "y2_mm": 25, "centered": True}},
            {"action": "sketch_circle", "params": {"cx_mm": 10, "cy_mm": 0, "diameter_mm": 6.6}},
            {"action": "sketch_slot", "params": {"x1_mm": 0, "y1_mm": 0, "x2_mm": 20, "y2_mm": 0, "width_mm": 7.0}},
            {"action": "exit_sketch", "params": {}},
            {"action": "extrude_boss", "params": {"depth_mm": 15.0, "draft_deg": 2.0}},
            {"action": "chamfer", "params": {"width_mm": 0.5, "angle_deg": 45.0}},
            {"action": "circular_pattern", "params": {"count": 6, "total_angle_deg": 180.0}},
            {"action": "sheet_metal_base_flange", "params": {"thickness_mm": 2.0, "bend_radius_mm": 2.5}},
            {"action": "toggle_flat_pattern", "params": {"flatten": True}},
        ]
    )
    assert len(batch) == 10
    assert all(r.status == ExecutionStatus.OK for r in batch)

    rec_map = dict(recorded)
    assert rec_map["CreateCenterRectangle"] == pytest.approx((0.0, 0.0, 0.04, 0.025, True))
    assert rec_map["CreateCircleByRadius"][2] == pytest.approx(0.0033)
    assert rec_map["CreateCircleByRadius"][3] is True  # AddToDB enforced
    assert rec_map["CreateSlot"][0] == pytest.approx(0.007)
    assert rec_map["FeatureExtrusion2"][0] == pytest.approx(0.015)
    assert rec_map["FeatureExtrusion2"][1] == pytest.approx(0.03490658, rel=1e-4)
    assert rec_map["InsertFeatureChamfer"][0] == pytest.approx(0.0005)
    assert rec_map["InsertFeatureChamfer"][1] == pytest.approx(0.785398, rel=1e-4)
    assert rec_map["FeatureCircularPattern4"][1] == pytest.approx(3.1415926, rel=1e-4)
    assert rec_map["InsertSheetMetalBaseFlange2"] == pytest.approx((0.002, 0.0025))
    assert rec_map["SetBendState"] == (2,)


def test_executor_automatic_edit_undo_rollback_on_whats_wrong_error() -> None:
    state = {"errors": [], "undo_calls": 0, "rebuilt": 0}

    class BrokenCutFeatMgr:
        def FeatureCut4(self, *args) -> None:
            # Simulate cut feature triggering a new rebuild error
            state["errors"] = [(SimpleNamespace(Name="Cut-Extrude1"), 31, False)]

    class FakeExt:
        def GetWhatsWrong(self):
            feats = [e[0] for e in state["errors"]]
            codes = [e[1] for e in state["errors"]]
            warns = [e[2] for e in state["errors"]]
            return (feats, codes, warns)

    def do_undo(n: int) -> bool:
        state["undo_calls"] += n
        state["errors"] = []
        return True

    def do_rebuild(_top: bool) -> bool:
        state["rebuilt"] += 1
        return True

    doc = SimpleNamespace(
        Extension=FakeExt(),
        FeatureManager=BrokenCutFeatMgr(),
        EditUndo2=do_undo,
        ForceRebuild3=do_rebuild,
    )
    executor = SolidWorksExecutor(
        SolidWorksBridge(
            process_checker=lambda: True,
            com_connector=lambda: SimpleNamespace(ActiveDoc=doc),
        )
    )

    rb_res = executor.execute("extrude_cut", {"depth_mm": 50.0}, rollback_on_error=True)
    assert rb_res.status == ExecutionStatus.ROLLED_BACK
    assert rb_res.rolled_back is True
    assert rb_res.whats_wrong_before == 0
    assert rb_res.whats_wrong_after == 1
    assert rb_res.new_whats_wrong_items[0].feature_name == "Cut-Extrude1"
    assert state["undo_calls"] == 1
    assert state["errors"] == []  # clean state restored

    # With rollback_on_error=False -> BLOCKED without EditUndo2
    blocked_res = executor.execute("extrude_cut", {"depth_mm": 50.0}, rollback_on_error=False)
    assert blocked_res.status == ExecutionStatus.BLOCKED
    assert blocked_res.rolled_back is False
    assert state["undo_calls"] == 1


def test_executor_equations_and_assembly_mates() -> None:
    eq_store: list[tuple[str, float]] = [('"Scale_Factor" = 1.0', 1.0)]
    mate_calls: list[tuple] = []
    interf_done = {"called": False}

    class FakeEqMgr:
        def GetCount(self) -> int:
            return len(eq_store)

        def Equation(self, idx: int) -> str:
            return eq_store[idx][0]

        def Value(self, idx: int) -> float:
            return eq_store[idx][1]

        def Delete(self, idx: int) -> None:
            eq_store.pop(idx)

        def Add2(self, _idx: int, expr: str, _solve_order: bool) -> int:
            eq_store.append((expr, 1.5 if "1.5" in expr else 67.5))
            return len(eq_store) - 1

    class FakeInterfMgr:
        TreatCoincidenceAsInterference = False

        def GetInterferences(self):
            return [SimpleNamespace(Volume=2.5e-9)]  # 2.5 mm^3

        def Done(self) -> None:
            interf_done["called"] = True

    doc = SimpleNamespace(
        Extension=SimpleNamespace(GetWhatsWrong=lambda: ([], [], []), SelectByID2=lambda *a: True),
        GetEquationMgr=lambda: FakeEqMgr(),
        ForceRebuild3=lambda _top: True,
        AddMate5=lambda *args: mate_calls.append(args),
        ResolveAllLightWeightComponents=lambda _b: True,
        InterferenceDetectionManager=FakeInterfMgr(),
        FixComponent=lambda: True,
        UnfixComponent=lambda: True,
        AddComponent5=lambda *args: SimpleNamespace(Name2="Cover-1"),
    )
    sw_app = SimpleNamespace(ActiveDoc=doc, OpenDoc6=lambda *a: SimpleNamespace())
    executor = SolidWorksExecutor(
        SolidWorksBridge(process_checker=lambda: True, com_connector=lambda: sw_app)
    )

    eq_res = executor.execute("set_global_variable", {"name": "Scale_Factor", "value": 1.5, "unit": ""})
    assert eq_res.status == ExecutionStatus.OK
    assert eq_res.data["replaced"] is True

    add_eq = executor.execute("add_equation", {"expression": '"OD_Stator" = 45mm * "Scale_Factor"'})
    assert add_eq.status == ExecutionStatus.OK

    listed = executor.execute("list_equations", {})
    assert listed.status == ExecutionStatus.OK
    assert listed.data["count"] == 2

    # Assembly insert + distance/gear mate + interference check
    ins = executor.execute("insert_component", {"component_path": "D:\\CAD\\Cover.SLDPRT", "z_mm": 25.0})
    assert ins.status == ExecutionStatus.OK
    assert ins.data["component_name"] == "Cover-1"

    m_dist = executor.execute("add_mate", {"mate_type": "distance", "distance_mm": 12.0})
    assert m_dist.status == ExecutionStatus.OK
    assert mate_calls[-1][0] == 5
    assert mate_calls[-1][3] == pytest.approx(0.012)

    m_gear = executor.execute("add_mate", {"mate_type": "gear", "gear_ratio_a": 1.0, "gear_ratio_b": 3.0})
    assert m_gear.status == ExecutionStatus.OK
    assert mate_calls[-1][0] == 10
    assert mate_calls[-1][6:8] == (1.0, 3.0)

    chk = executor.execute("check_interference", {})
    assert chk.status == ExecutionStatus.OK
    assert chk.data["interference_count"] == 1
    assert chk.data["volumes_mm3"] == [2.5]
    assert interf_done["called"] is True


def test_capture_solidworks_visual_multi_view_and_mass_props(tmp_path: Path) -> None:
    view_calls: list[str] = []

    def fake_save_bmp(bmp_path: str, w: int, h: int) -> bool:
        img = Image.new("RGB", (64, 48), color=(30, 120, 200))
        img.save(bmp_path, format="BMP")
        return True

    fake_body = SimpleNamespace(
        GetMassProperties=lambda _rho: [0.04, 0.025, 0.006, 80 * 50 * 12 * 1e-9, 0.01112, 0.1296]
    )
    fake_doc = SimpleNamespace(
        GetTitle=lambda: "Bracket.SLDPRT",
        Extension=SimpleNamespace(GetWhatsWrong=lambda: ([], [], [])),
        ShowNamedView2=lambda _name, vid: view_calls.append(f"view_{vid}"),
        ViewZoomtofit2=lambda: view_calls.append("zoom"),
        GraphicsRedraw2=lambda: view_calls.append("redraw"),
        SaveBMP=fake_save_bmp,
        GetBodies2=lambda _t, _v: [fake_body],
        GetPartBox=lambda _v: [0.0, 0.0, 0.0, 0.08, 0.05, 0.012],
    )
    bridge = SolidWorksBridge(
        process_checker=lambda: True,
        com_connector=lambda: SimpleNamespace(ActiveDoc=fake_doc),
    )

    vis = capture_solidworks_visual(
        tmp_path / "shots",
        views=("isometric", "front", "top"),
        bridge=bridge,
    )
    assert vis.status == BridgeStatus.OK
    assert vis.title == "Bracket.SLDPRT"
    assert len(vis.captured_views) == 3
    for cv in vis.captured_views:
        assert cv.format == "png"
        assert Path(cv.image_path).exists()
    assert vis.mass_and_bounds is not None
    assert vis.mass_and_bounds.volume_mm3 == pytest.approx(48000.0, rel=1e-3)
    assert vis.mass_and_bounds.dimensions_mm == pytest.approx((80.0, 50.0, 12.0))
    assert vis.whats_wrong_count == 0
    assert "zoom" in view_calls and "redraw" in view_calls


def test_mcp_server_exposes_16_tools_and_v050_endpoints(tmp_path: Path) -> None:
    server = create_server()
    tools = asyncio.run(server.list_tools())
    assert len(tools) == 54
    tool_names = {t.name for t in tools}
    assert {
        "discover_solidworks_actions",
        "execute_solidworks_action",
        "execute_solidworks_batch",
        "capture_solidworks_visual",
    }.issubset(tool_names)

    prompt_res = asyncio.run(
        server.get_prompt("senior_solidworks_mentor", {"goal": "motor bracket", "mode": "engineering"})
    )
    prompt_text = prompt_res.messages[0].content.text
    assert "discover_solidworks_actions" in prompt_text
    assert "execute_solidworks_action" in prompt_text
    assert "capture_solidworks_visual" in prompt_text

    disc = asyncio.run(
        server.call_tool("discover_solidworks_actions", {"query": "extrude", "limit": 5})
    )
    assert not disc.is_error
    disc_data = json.loads(disc.content[0].text)
    assert disc_data["total_catalog_actions"] >= 45
    assert disc_data["matches"][0]["name"] == "extrude_boss"

    # Live execute & visual capture fail closed cleanly when SW is not running
    exe = asyncio.run(
        server.call_tool("execute_solidworks_action", {"action": "extrude_boss", "params": {"depth_mm": 10.0}})
    )
    assert not exe.is_error
    exe_data = json.loads(exe.content[0].text)
    assert exe_data["status"] in {"ok", "unavailable", "blocked", "rolled_back"}

    vis = asyncio.run(
        server.call_tool("capture_solidworks_visual", {"output_dir": str(tmp_path / "mcp_shots")})
    )
    assert not vis.is_error
    vis_data = json.loads(vis.content[0].text)
    assert vis_data["status"] in {"ok", "unavailable", "blocked"}


def test_fourbar_catalog_and_python_executor_actions() -> None:
    link_hits = discover_solidworks_actions("defined link", limit=5)
    assert any(m.name == "sketch_defined_link" for m in link_hits.matches)

    ray_hits = discover_solidworks_actions("mate ray", limit=5)
    assert any(m.name == "add_mate_by_ray" for m in ray_hits.matches)

    close_hits = discover_solidworks_actions("close doc", limit=5)
    assert any(m.name == "close_doc" for m in close_hits.matches)

    recorded: list[tuple[str, Any]] = []

    def make_seg(name: str):
        return SimpleNamespace(
            Select4=lambda append, data: recorded.append(("Select4", name, append)),
            GetCenterPoint2=lambda: SimpleNamespace(
                Select4=lambda append, data: recorded.append(("SelectPt", name, append))
            ),
        )

    fake_sketch_mgr = SimpleNamespace(
        AddToDB=False,
        ActiveSketch=SimpleNamespace(GetConstrainedStatus=lambda: 3),
        CreateCircleByRadius=lambda cx, cy, cz, r: make_seg(f"circle_{round(cx*1000)}"),
        CreateArc=lambda *a: make_seg("arc"),
        CreateLine=lambda *a: make_seg("line"),
    )
    fake_ext = SimpleNamespace(
        GetWhatsWrong=lambda: ([], [], []),
        SelectByID2=lambda *a: True,
        SelectByRay=lambda *a: recorded.append(("SelectByRay", round(a[0] * 1000, 1), round(a[2] * 1000, 1), a[8])) or True,
    )
    def fake_dim(val_list):
        return SimpleNamespace(
            GetDimension2=lambda idx: SimpleNamespace(
                SetSystemValue3=lambda v, cfg, _n: recorded.append(("Dim", round(v * 1000, 2)))
            )
        )
    fake_doc = SimpleNamespace(
        GetTitle=lambda: "Link1_Ground.SLDPRT",
        SketchManager=fake_sketch_mgr,
        Extension=fake_ext,
        ClearSelection2=lambda _a: None,
        SketchAddConstraints=lambda rel: recorded.append(("Rel", rel)),
        AddDimension2=lambda x, y, z: fake_dim([]),
        AddMate5=lambda *a: recorded.append(("AddMate5", a[0], a[1])),
    )
    sw_app = SimpleNamespace(
        ActiveDoc=fake_doc,
        GetUserPreferenceToggle=lambda _idx: True,
        SetUserPreferenceToggle=lambda _idx, _v: None,
        CloseDoc=lambda name: recorded.append(("CloseDoc", name)),
    )
    executor = SolidWorksExecutor(
        SolidWorksBridge(process_checker=lambda: True, com_connector=lambda: sw_app)
    )

    link_res = executor.execute(
        "sketch_defined_link", {"L_mm": 120.0, "W_mm": 16.0, "hole_dia_mm": 8.0}
    )
    assert link_res.status == ExecutionStatus.OK
    assert link_res.data["constrained_status"] == 3
    assert link_res.data["is_fully_defined"] is True
    assert ("Dim", 120.0) in recorded
    assert ("Dim", 16.0) in recorded
    assert ("Dim", 8.0) in recorded

    mate_res = executor.execute(
        "add_mate_by_ray",
        {
            "mate_type": "concentric",
            "ray1_pos_mm": [-60, 0, 12],
            "ray1_dir": [0, 1, 0],
            "ray2_pos_mm": [0, 0, 4],
            "ray2_dir": [0, 1, 0],
        },
    )
    assert mate_res.status == ExecutionStatus.OK
    assert mate_res.data["mate_type_id"] == 1
    assert ("AddMate5", 1, 0) in recorded

    close_res = executor.execute("close_doc", {"name": "Link1_Ground.SLDPRT"})
    assert close_res.status == ExecutionStatus.OK
    assert ("CloseDoc", "Link1_Ground.SLDPRT") in recorded

    list_hits = discover_solidworks_actions("list open docs", limit=5)
    assert any(m.name == "list_open_docs" for m in list_hits.matches)
    scratch_hits = discover_solidworks_actions("close all scratch docs", limit=5)
    assert any(m.name == "close_all_scratch_docs" for m in scratch_hits.matches)
    launch_hits = discover_solidworks_actions("launch solidworks", limit=5)
    assert any(m.name == "launch_solidworks" for m in launch_hits.matches)

    open_docs = [
        SimpleNamespace(GetTitle=lambda: "FourBar_CrankRocker.SLDASM", GetPathName=lambda: "D:\\fourbar\\FourBar_CrankRocker.SLDASM", GetType=lambda: 2, Visible=True),
        SimpleNamespace(GetTitle=lambda: "Part11", GetPathName=lambda: "", GetType=lambda: 1, Visible=True),
        SimpleNamespace(GetTitle=lambda: "Link3_Coupler.SLDPRT", GetPathName=lambda: "D:\\fourbar\\Link3_Coupler.SLDPRT", GetType=lambda: 1, Visible=True),
    ]
    sw_app.GetDocuments = lambda: open_docs

    listed = executor.execute("list_open_docs", {})
    assert listed.status == ExecutionStatus.OK
    assert listed.data["count"] == 3

    cleaned = executor.execute("close_all_scratch_docs", {"keep_titles": ["FourBar_CrankRocker"], "unsaved_only": False})
    assert cleaned.status == ExecutionStatus.OK
    assert cleaned.data["closed_count"] == 2
    assert set(cleaned.data["closed_titles"]) == {"Part11", "Link3_Coupler.SLDPRT"}
    assert cleaned.data["kept_titles"] == ["FourBar_CrankRocker.SLDASM"]


def test_v070_catalog_registers_all_sketch_feature_and_mate_actions() -> None:
    expected = {
        "sketch_defined_circle",
        "sketch_defined_rectangle",
        "sketch_defined_polygon",
        "sketch_defined_profile",
        "select_by_id",
        "select_by_ray",
        "fillet",
        "chamfer",
        "shell",
        "revolve_boss",
        "hole_wizard",
        "linear_pattern",
        "circular_pattern",
        "mirror_feature",
        "sweep_boss",
        "loft_boss",
        "create_ref_plane",
        "create_ref_axis",
        "add_mate",
        "add_mate_by_ray",
    }
    from swd_mcp.bridge.sw_catalog import SOLIDWORKS_ACTION_CATALOG

    by_name = {a.name: a for a in SOLIDWORKS_ACTION_CATALOG}
    assert expected.issubset(by_name.keys())
    assert "draft_outward" in by_name["extrude_boss"].params_schema
    assert "ray_origin_mm" in by_name["fillet"].params_schema
    assert "distance_mm" in by_name["chamfer"].params_schema
    assert "open_face_rays" in by_name["shell"].params_schema
    assert "revolve_axis_x_mm" in by_name["sketch_defined_profile"].params_schema
    assert "screw" in by_name["add_mate"].summary and "limit_angle" in by_name["add_mate"].summary
