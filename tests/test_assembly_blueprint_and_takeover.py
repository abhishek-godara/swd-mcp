"""Tests for multi-part assembly blueprint, STEP takeover, SW mates, and RAG dedup/budget."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import build123d as b3d
import pytest

from sw_cad_ai.assembly import (
    inspect_assembly_context,
    plan_assembly_blueprint,
    plan_assembly_change,
)
from sw_cad_ai.auditor import build_clean_assembly_step, build_flawed_assembly_step
from sw_cad_ai.bridge import BridgeStatus, SolidWorksBridge
from sw_cad_ai.knowledge import KnowledgeStore
from sw_cad_ai.mcp_server import create_server


def test_folding_chair_blueprint_bom_shared_equations_and_topological_order() -> None:
    bp = plan_assembly_blueprint(
        mechanism_request="Design a folding chair scissor linkage mechanism",
        variable_overrides={"D_Hinge_Pin": 10.0},
        use_embeddings=False,
    )
    assert bp.mechanism_archetype == "folding_chair"
    assert len(bp.custom_bom) >= 4
    assert len(bp.cots_hardware_bom) >= 4
    assert any(i.grounded for i in bp.custom_bom)

    var_map = {v.name: v.value for v in bp.shared_global_variables}
    assert var_map["D_Hinge_Pin"] == pytest.approx(10.0)
    assert var_map["OD_Bushing"] == pytest.approx(14.0)
    assert var_map["D_Bore_Clevis"] == pytest.approx(14.0)
    assert var_map["W_Boss_Min"] == pytest.approx(22.0)

    # Cross-part propagation map confirms D_Hinge_Pin drives OD_Bushing, D_Bore_Clevis, and parts
    prop = bp.cross_part_propagation_map["D_Hinge_Pin"]
    assert "OD_Bushing" in prop
    assert "D_Bore_Clevis" in prop
    assert any(entry.startswith("part:") for entry in prop)

    # Topological build order puts grounded frame before dependent scissor leg and pins after bushings
    order_index = {step.part_id: step.order for step in bp.topological_build_order}
    assert order_index["frame_front_u"] < order_index["rear_scissor_leg"]
    assert order_index["bushing_flanged"] < order_index["hinge_pin_clevis"]
    assert len(bp.mate_contracts) >= 4


def test_flapping_wing_blueprint_gear_center_distance_propagation() -> None:
    bp = plan_assembly_blueprint(
        mechanism_request="Festo SmartBird flapping-wing drive with 3:1 spur gearbox",
        variable_overrides={"Mod_Gear": 1.5, "Z_Pinion": 16.0, "Z_Gear": 48.0},
        use_embeddings=False,
    )
    assert bp.mechanism_archetype == "flapping_wing"
    var_map = {v.name: v.value for v in bp.shared_global_variables}
    # CD_Gear = 1.5 * (16 + 48) / 2 = 48.0 mm
    assert var_map["CD_Gear"] == pytest.approx(48.0)
    assert "fuselage_chassis" in [p.part_id for p in bp.custom_bom]
    assert any("gear" in c.mate_type.lower() for c in bp.mate_contracts)
    assert any("05_multi_part_mechanisms_and_skeletons" in c["source_path"] for c in bp.rag_citations)


def test_step_assembly_context_and_ripple_change_plan(tmp_path: Path) -> None:
    # 1. Clean assembly -> aligned coaxial interfaces & touching plates
    clean_step = build_clean_assembly_step(tmp_path / "clean_takeover.step")
    clean_ctx = inspect_assembly_context(clean_step)
    assert clean_ctx.solid_count == 4
    assert clean_ctx.interfering_pairs_count == 0
    assert any(e.relation == "TOUCHING" for e in clean_ctx.adjacency_graph)
    assert any(c.status == "ALIGNED" for c in clean_ctx.coaxial_interfaces)

    # 2. Custom assembly with 0.6 mm misaligned coaxial holes between touching plates
    with b3d.BuildPart() as plate_a_b:
        with b3d.Locations((0.0, 0.0, 4.0)):
            b3d.Box(60.0, 40.0, 8.0)
        with b3d.Locations((0.0, 0.0, 8.0)):
            b3d.Hole(radius=3.3, depth=8.0)
    plate_a = plate_a_b.part
    plate_a.label = "plate_a"

    with b3d.BuildPart() as plate_b_b:
        with b3d.Locations((0.0, 0.0, 12.0)):
            b3d.Box(60.0, 40.0, 8.0)
        # Shifted +0.6 mm in X -> misaligned coaxial interface
        with b3d.Locations((0.6, 0.0, 16.0)):
            b3d.Hole(radius=3.3, depth=8.0)
    plate_b = plate_b_b.part
    plate_b.label = "plate_b"

    mis_step = tmp_path / "misaligned.step"
    b3d.export_step(b3d.Compound(children=[plate_a, plate_b]), str(mis_step))

    mis_ctx = inspect_assembly_context(mis_step)
    assert mis_ctx.misaligned_interfaces_count >= 1
    assert any(c.status == "MISALIGNED" and c.axis_offset_mm == pytest.approx(0.6, abs=0.05) for c in mis_ctx.coaxial_interfaces)

    # 3. Flawed STEP with solid interference + change-impact ripple plan
    flawed_step = build_flawed_assembly_step(tmp_path / "flawed_takeover.step")
    flawed_ctx = inspect_assembly_context(flawed_step)
    assert flawed_ctx.interfering_pairs_count >= 1

    plan = plan_assembly_change(
        flawed_ctx,
        change_request="Resize M6 mounting bolt holes to M8 on solid_0 and fix overlap interference",
        target_solid_id="solid_0",
    )
    assert "solid_0" in plan.primary_affected_parts
    assert "solid_1" in plan.secondary_affected_parts
    assert plan.affected_coaxial_interfaces
    assert plan.existing_conflicts_to_resolve
    assert len(plan.ripple_steps) >= 3


def test_solidworks_bridge_inspect_assembly_mates_fail_closed_and_ok() -> None:
    # 1. Unavailable when SolidWorks is off
    res_off = SolidWorksBridge(process_checker=lambda: False).inspect_assembly_mates()
    assert res_off.status == BridgeStatus.UNAVAILABLE
    assert res_off.mate_count is None

    # 2. Blocked when active doc is a PART (GetType == 1)
    part_app = SimpleNamespace(
        ActiveDoc=SimpleNamespace(
            GetTitle=lambda: "Bracket.SLDPRT",
            GetType=lambda: 1,
        )
    )
    res_part = SolidWorksBridge(
        process_checker=lambda: True,
        com_connector=lambda: part_app,
    ).inspect_assembly_mates()
    assert res_part.status == BridgeStatus.BLOCKED
    assert "ASSEMBLY" in res_part.message

    # 3. OK on active ASSEMBLY with MateGroup traversal + conflict guidance
    class FakeMateSubFeat:
        def __init__(self, name, mtype, err_code, comp_names, nxt=None) -> None:
            self.Name = name
            self._mtype = mtype
            self._err = err_code
            self._comps = comp_names
            self._nxt = nxt

        def GetTypeName2(self) -> str:
            return self._mtype

        def GetErrorCode2(self) -> int:
            return self._err

        def GetSpecificFeature2(self):
            ents = [SimpleNamespace(ReferenceComponent=SimpleNamespace(Name2=c)) for c in self._comps]
            return SimpleNamespace(
                GetMateEntityCount=lambda: len(ents),
                MateEntity=lambda idx: ents[idx],
            )

        def GetNextSubFeature(self):
            return self._nxt

    class FakeFeature:
        def __init__(self, ftype, sub=None, nxt=None) -> None:
            self._ftype = ftype
            self._sub = sub
            self._nxt = nxt

        def GetTypeName2(self) -> str:
            return self._ftype

        def GetFirstSubFeature(self):
            return self._sub

        def GetNextFeature(self):
            return self._nxt

    m2 = FakeMateSubFeat("Concentric2", "MateConcentric", 512, ["Base-1", "Cover-1"], nxt=None)
    m1 = FakeMateSubFeat("Coincident1", "MateCoincident", 0, ["Base-1", "Cover-1"], nxt=m2)
    mate_group = FakeFeature("MateGroup", sub=m1, nxt=None)

    asm_doc = SimpleNamespace(
        GetTitle=lambda: "DriveAsm.SLDASM",
        GetType=lambda: 2,
        Extension=SimpleNamespace(GetWhatsWrong=lambda: ([SimpleNamespace(Name="Concentric2")], [512], [False])),
        GetComponents=lambda _top_only: [
            SimpleNamespace(Name2="Base-1", IsSuppressed=lambda: False, IsFixed=lambda: True, GetModelDoc2=lambda: SimpleNamespace(GetTitle=lambda: "Base.SLDPRT")),
            SimpleNamespace(Name2="Cover-1", IsSuppressed=lambda: False, IsFixed=lambda: False, GetModelDoc2=lambda: SimpleNamespace(GetTitle=lambda: "Cover.SLDPRT")),
        ],
        FirstFeature=lambda: mate_group,
    )
    res_ok = SolidWorksBridge(
        process_checker=lambda: True,
        com_connector=lambda: SimpleNamespace(ActiveDoc=asm_doc),
    ).inspect_assembly_mates()

    assert res_ok.status == BridgeStatus.OK
    assert res_ok.component_count == 2
    assert res_ok.components[0].fixed is True
    assert res_ok.mate_count == 2
    assert res_ok.error_mate_count == 1
    assert res_ok.mates[1].status == "overdefined"
    assert res_ok.conflict_resolutions


def test_knowledge_store_sha256_dedup_and_storage_budget(tmp_path: Path) -> None:
    kdir = tmp_path / "knowledge"
    kdir.mkdir()
    doc_text = "# Gear Design\nModule 1.0 gear center distance is (Z1 + Z2) / 2.\n"
    (kdir / "a_gears.md").write_text(doc_text, encoding="utf-8")
    (kdir / "b_gears_duplicate.md").write_text(doc_text, encoding="utf-8")

    db_file = tmp_path / "budget.duckdb"
    with KnowledgeStore(db_path=db_file, api_key="", max_storage_gb=25.0) as store:
        ing1 = store.ingest_folder(kdir, use_embeddings=False)
        assert ing1.files_scanned == 2
        assert ing1.files_ingested == 1
        assert ing1.files_deduplicated == 1
        assert ing1.max_storage_gb == 25.0
        assert ing1.corpus_bytes > 0

        # Unchanged second run skips without re-chunking
        ing2 = store.ingest_folder(kdir, use_embeddings=False)
        assert ing2.files_skipped_unchanged == 1
        assert ing2.chunks_updated == 0

        status = store.storage_status()
        assert status.tracked_files == 1
        assert status.budget_utilization_pct < 1.0

        # Exceeding tight storage budget logs warning and skips oversized file
        (kdir / "huge_manual.txt").write_text("X" * 5000, encoding="utf-8")
        ing3 = store.ingest_folder(kdir, use_embeddings=False, max_storage_gb=1e-7)
        assert any("Storage budget exceeded" in w for w in ing3.warnings)


def test_mcp_server_exposes_16_tools_and_v040_assembly_flow(tmp_path: Path) -> None:
    server = create_server()
    tools = asyncio.run(server.list_tools())
    assert len(tools) == 29
    tool_names = {t.name for t in tools}
    assert {
        "plan_assembly_blueprint",
        "inspect_assembly_context",
        "plan_assembly_change",
    }.issubset(tool_names)

    prompt_res = asyncio.run(
        server.get_prompt("senior_solidworks_mentor", {"goal": "folding chair", "mode": "engineering"})
    )
    prompt_text = prompt_res.messages[0].content.text
    assert "plan_assembly_blueprint" in prompt_text
    assert "inspect_assembly_context" in prompt_text
    assert "plan_assembly_change" in prompt_text

    # Call plan_assembly_blueprint via MCP
    bp_res = asyncio.run(
        server.call_tool(
            "plan_assembly_blueprint",
            {"mechanism_request": "Folding chair mechanism", "use_embeddings": False},
        )
    )
    assert not bp_res.is_error
    bp_data = json.loads(bp_res.content[0].text)
    assert bp_data["mechanism_archetype"] == "folding_chair"

    # Call inspect_assembly_context + plan_assembly_change via MCP
    step_path = build_clean_assembly_step(tmp_path / "clean_mcp.step")
    ctx_res = asyncio.run(
        server.call_tool(
            "inspect_assembly_context",
            {"step_path": str(step_path), "include_live_sw_mates": True},
        )
    )
    assert not ctx_res.is_error
    ctx_data = json.loads(ctx_res.content[0].text)
    assert ctx_data["solid_count"] == 4
    assert "live_solidworks_mates" in ctx_data

    chg_res = asyncio.run(
        server.call_tool(
            "plan_assembly_change",
            {
                "assembly_context_payload": {k: v for k, v in ctx_data.items() if k != "live_solidworks_mates"},
                "change_request": "Resize M6 holes to M8 across mating plates",
            },
        )
    )
    assert not chg_res.is_error
    chg_data = json.loads(chg_res.content[0].text)
    assert len(chg_data["ripple_steps"]) >= 3
