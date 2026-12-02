"""Offline unit tests for Engineering Brain v0.8 (DuckDB store & MCP tools)."""

import asyncio
import json
from pathlib import Path

from sw_cad_ai.knowledge import EngineeringBrainStore
from sw_cad_ai.mcp_server import create_server


def test_consult_create_a_microphone_returns_detailed_anatomy_and_playbook(tmp_path: Path) -> None:
    db_file = tmp_path / "brain.duckdb"
    with EngineeringBrainStore(db_path=db_file) as brain:
        res = brain.consult("Create a microphone")

    assert res.matched_anatomy_id == "studio_microphone"
    assert res.anatomy_card is not None
    parts = {p["name"]: p for p in res.anatomy_card["parts"]}
    assert {
        "Mic_Base",
        "Mic_StandTube",
        "Mic_LockCollar",
        "Mic_Yoke",
        "Mic_Body",
        "Mic_GrilleCap",
    }.issubset(parts.keys())
    assert any("rubber-pad" in " ".join(parts["Mic_Base"]["features"]).lower() or "rubber" in parts["Mic_Base"]["role"].lower() for _ in [0])
    assert "shell" in " ".join(parts["Mic_Body"]["v070_actions"])
    assert "fillet" in " ".join(parts["Mic_GrilleCap"]["v070_actions"])
    assert res.solidworks_playbook["playbook_id"] == "solidworks_design_intent_playbook"
    assert any("GetConstrainedStatus == 3" in r for r in res.solidworks_playbook["rules"])
    assert res.needs_web_research is False


def test_consult_3d_print_microphone_returns_fdm_nozzle_tradeoffs_and_printer_lookup(tmp_path: Path) -> None:
    db_file = tmp_path / "brain.duckdb"
    with EngineeringBrainStore(db_path=db_file) as brain:
        res = brain.consult("3D print a microphone", nozzle_mm=0.6, material="PETG")
        assert res.matched_anatomy_id == "studio_microphone"
        assert res.manufacturing_process == "fdm_3d_printing"
        assert res.selected_nozzle_spec is not None
        assert res.selected_nozzle_spec["nozzle_mm"] == 0.6
        nozzle_sizes = [row["nozzle_mm"] for row in res.nozzle_tradeoff_table]
        assert nozzle_sizes == [0.2, 0.4, 0.6, 0.8]
        assert res.clarifying_questions

        # Unknown printer triggers needs_web_research + query; known printer resolves offline
        known = brain.consult("3D print a microphone", machine_name="Bambu Lab X1C")
        assert known.cached_machine_spec is not None
        assert known.needs_web_research is False

        unknown_printer = brain.consult("3D print a microphone", machine_name="HyperDelta X99 Custom")
        assert unknown_printer.needs_web_research is True
        assert any("HyperDelta X99 Custom" in q for q in unknown_printer.suggested_web_queries)

        # Bearing 6205 anatomy card works offline too
        bearing = brain.consult("design housing for 6205 ball bearing")
        assert bearing.matched_anatomy_id == "bearing_6205"
        assert bearing.anatomy_card["iso_dimensions_mm"]["bore_d"] == 25.0


def test_unknown_product_triggers_web_research_and_cache_persists_across_reopen(tmp_path: Path) -> None:
    db_file = tmp_path / "brain_persist.duckdb"

    # 1. Unknown product sets needs_web_research=True with concrete queries
    with EngineeringBrainStore(db_path=db_file) as brain:
        miss = brain.consult("Design a cryogenic Stirling cryo-cooler displacer", manufacturing_process="cnc_3axis")
        assert miss.matched_anatomy_id is None
        assert miss.needs_web_research is True
        assert miss.manufacturing_process == "cnc_3axis"
        assert miss.suggested_web_queries

        # 2. Cache learned anatomy card, printer spec, and verified recipe
        w_anat = brain.cache_knowledge(
            "anatomy",
            "stirling_cryocooler",
            {
                "title": "Cryogenic Stirling Cryo-Cooler Displacer",
                "category": "thermal_machinery",
                "keywords": ["cryogenic", "stirling", "cryocooler", "displacer", "regenerator"],
                "parts": [{"name": "Displacer_Piston", "dimensions_mm": {"od": 24.0, "length": 85.0}}],
            },
            source_url="https://example.org/stirling-anatomy",
        )
        assert w_anat.table == "anatomy_cards"

        w_printer = brain.cache_knowledge(
            "printer",
            "HyperDelta X99 Custom",
            {
                "title": "HyperDelta X99 Custom",
                "build_volume_mm": [320, 320, 400],
                "default_nozzle_mm": 0.4,
            },
            source_url="https://example.org/hyperdelta-x99",
        )
        assert w_printer.table == "verified_recipes"

        w_rec = brain.cache_knowledge(
            "verified_recipe",
            "studio_mic_verified_stress_v070",
            {
                "title": "StudioMic StressTest 5-Part Verified Build",
                "keywords": ["microphone", "studio", "verified", "stirling", "assembly"],
                "mate_count": 9,
                "error_mate_count": 0,
            },
            source_url="samples/studio_mic_stress/stress_test_report.json",
        )
        assert w_rec.table == "verified_recipes"

    # 3. Re-open persistent DuckDB from disk -> cached records must survive cleanly
    with EngineeringBrainStore(db_path=db_file) as brain2:
        hit = brain2.consult("Design a cryogenic Stirling cryo-cooler displacer")
        assert hit.matched_anatomy_id == "stirling_cryocooler"
        assert hit.needs_web_research is False
        assert hit.anatomy_card["parts"][0]["name"] == "Displacer_Piston"

        hit_p = brain2.consult("3D print a microphone", machine_name="HyperDelta X99 Custom")
        assert hit_p.needs_web_research is False
        assert hit_p.cached_machine_spec is not None
        assert hit_p.cached_machine_spec["build_volume_mm"] == [320, 320, 400]
        assert any(r.get("mate_count") == 9 for r in hit_p.verified_recipes)


def test_mcp_server_exposes_engineering_brain_tools_and_mentor_prompt(tmp_path: Path) -> None:
    db_file = tmp_path / "mcp_brain.duckdb"
    server = create_server()
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert "consult_engineering_brain" in names
    assert "cache_engineering_knowledge" in names

    prompt_res = asyncio.run(
        server.get_prompt("senior_solidworks_mentor", {"goal": "create a microphone", "mode": "engineering"})
    )
    prompt_text = prompt_res.messages[0].content.text
    assert "consult_engineering_brain" in prompt_text
    assert "cache_engineering_knowledge" in prompt_text

    # Call MCP tools end-to-end against temp DuckDB
    cache_res = asyncio.run(
        server.call_tool(
            "cache_engineering_knowledge",
            {
                "kind": "recipe",
                "key": "mic_petg_04mm",
                "payload": {"title": "Microphone PETG 0.4mm Verified Recipe", "keywords": ["microphone", "petg"]},
                "source_url": "local://verified",
                "db_path": str(db_file),
            },
        )
    )
    assert not cache_res.is_error
    cache_data = json.loads(cache_res.content[0].text)
    assert cache_data["status"] == "ok"

    cons_res = asyncio.run(
        server.call_tool(
            "consult_engineering_brain",
            {
                "request": "3D print a microphone",
                "nozzle_mm": 0.4,
                "material": "PETG",
                "db_path": str(db_file),
            },
        )
    )
    assert not cons_res.is_error
    cons_data = json.loads(cons_res.content[0].text)
    assert cons_data["matched_anatomy_id"] == "studio_microphone"
    assert cons_data["selected_nozzle_spec"]["nozzle_mm"] == 0.4
    assert any(r["title"] == "Microphone PETG 0.4mm Verified Recipe" for r in cons_data["verified_recipes"])


def test_understand_before_cad_gate_and_nuanced_joint_classification(tmp_path: Path) -> None:
    db_file = tmp_path / "gate_joints.duckdb"
    with EngineeringBrainStore(db_path=db_file) as brain:
        # Unknown mechanism -> research required gate + empty joint table
        unknown = brain.consult("Design a harmonograph pendulum drawing machine")
        assert unknown.needs_web_research is True
        assert unknown.understand_before_cad_gate["gate_required"] is True
        assert unknown.understand_before_cad_gate["status"] == "web_research_required"
        assert "joint_and_dof_table" in unknown.understand_before_cad_gate["must_declare_before_cad"]
        assert "capture_section_view" in unknown.understand_before_cad_gate["mandatory_signoff_views"]
        assert "capture_exploded_view" in unknown.understand_before_cad_gate["mandatory_signoff_views"]

        # Known studio_microphone -> neutral process (no FDM assumption) + classified Joint & DOF Table
        mic = brain.consult("Create a microphone")
        assert mic.manufacturing_process is None
        assert mic.process_manufacturability_flags["process_specified"] is False
        assert mic.process_manufacturability_flags["process_assumed"] is False
        assert mic.understand_before_cad_gate["status"] == "ready_from_brain"
        assert mic.understand_before_cad_gate["joint_table_populated"] is True

        joints_by_pair = {row["joint_pair"]: row for row in mic.joint_and_dof_table}
        assert joints_by_pair["Mic_Base <-> Bottom Rubber Pad"]["joint_class"] == "fixed_bonded"
        assert joints_by_pair["Mic_Body <-> Front Emblem Badge"]["joint_class"] == "fixed_bonded"
        assert joints_by_pair["Mic_StandTube <-> Mic_Base"]["joint_class"] == "fastened_threaded"
        assert "create_thread" in joints_by_pair["Mic_StandTube <-> Mic_Base"]["required_hardware"]
        yoke_body = joints_by_pair["Mic_Body <-> Mic_Yoke"]
        assert yoke_body["joint_class"] == "kinematic_moving"
        assert yoke_body["free_dofs"] == 1
        assert "no parallel lock" in yoke_body["solidworks_mates"].lower()

        rules_joined = " ".join(mic.solidworks_playbook["rules"])
        assert "UNDERSTAND-BEFORE-CAD" in rules_joined
        assert "fixed_bonded" in rules_joined
        assert "fastened_threaded" in rules_joined
        assert "kinematic_moving" in rules_joined
        assert "capture_section_view" in rules_joined
        assert "capture_exploded_view" in rules_joined


def test_process_aware_dfm_filtering_and_brep_fail_closed(tmp_path: Path, monkeypatch) -> None:
    from sw_cad_ai.auditor import Severity, audit_step_file, build_flawed_assembly_step

    db_file = tmp_path / "proc_dfm.duckdb"
    with EngineeringBrainStore(db_path=db_file) as brain:
        fdm = brain.consult("Create a microphone", manufacturing_process="fdm_3d_printing", nozzle_mm=0.4)
        flags = fdm.process_manufacturability_flags
        assert flags["process_specified"] is True
        assert flags["active_process"] == "fdm_3d_printing"
        assert flags["skip_cnc_endmill_corner_checks"] is True
        assert flags["brep_watertight_fail_closed"] is True
        assert flags["recommended_audit_kwargs"]["manufacturing_process"] == "fdm_3d_printing"
        assert flags["recommended_audit_kwargs"]["min_wall_mm"] == 1.2
        non_proc_text = " ".join(p["reason"] for p in flags["non_process_parts"]).lower()
        assert "wire" in non_proc_text or "mesh" in non_proc_text
        assert "screw" in non_proc_text or "fastener" in non_proc_text

    # Compare CNC default vs FDM filtering on the exact same flawed STEP fixture
    flawed = build_flawed_assembly_step(tmp_path / "flawed.step")
    cnc_rep = audit_step_file(flawed, tool_diameter_mm=6.0, min_wall_mm=1.0)
    cnc_red = {f.rule_id for f in cnc_rep.findings if f.severity == Severity.RED}
    assert "DFM-CORNER-001" in cnc_red

    fdm_rep = audit_step_file(flawed, tool_diameter_mm=6.0, min_wall_mm=1.2, manufacturing_process="fdm_3d_printing")
    fdm_red = {f.rule_id for f in fdm_rep.findings if f.severity == Severity.RED}
    fdm_green = {f.rule_id for f in fdm_rep.findings if f.severity == Severity.GREEN}
    assert "DFM-CORNER-001" not in fdm_red
    assert "DFM-CORNER-130" not in fdm_red
    assert "DFM-PROCESS-001" in fdm_green
    assert "DFM-WALL-001" in fdm_red
    assert fdm_rep.metadata["manufacturing_process"] == "fdm_3d_printing"

    # Non-watertight BREP-001 must STILL fail closed even under FDM process
    import sw_cad_ai.auditor.step_auditor as sa_mod

    class _BadTrimesh:
        def __init__(self, **_kwargs):
            self.is_watertight = False
            self.volume = 0.0

    monkeypatch.setattr(sa_mod.trimesh, "Trimesh", _BadTrimesh)
    bad_brep_rep = audit_step_file(flawed, manufacturing_process="fdm_3d_printing")
    assert bad_brep_rep.passed is False
    assert any(f.rule_id == "BREP-001" and f.severity == Severity.RED for f in bad_brep_rep.findings)


def test_new_v085_catalog_actions_registered_and_discoverable() -> None:
    from sw_cad_ai.bridge.sw_catalog import SOLIDWORKS_ACTION_CATALOG, discover_solidworks_actions

    by_name = {spec.name: spec for spec in SOLIDWORKS_ACTION_CATALOG}
    for action_name in ("create_thread", "capture_section_view", "capture_exploded_view"):
        assert action_name in by_name

    assert by_name["create_thread"].workbench == "solid_features"
    assert "diameter_mm" in by_name["create_thread"].params_schema
    assert "pitch_mm" in by_name["create_thread"].params_schema
    assert "length_mm" in by_name["create_thread"].params_schema

    assert by_name["capture_section_view"].workbench == "visual_and_analysis"
    assert "plane_name" in by_name["capture_section_view"].params_schema
    assert "output_path" in by_name["capture_section_view"].params_schema

    assert by_name["capture_exploded_view"].workbench == "visual_and_analysis"
    assert "output_path" in by_name["capture_exploded_view"].params_schema

    assert discover_solidworks_actions("cosmetic physical thread").matches[0].name == "create_thread"
    assert discover_solidworks_actions("section view plane").matches[0].name == "capture_section_view"
    assert discover_solidworks_actions("exploded view assembly").matches[0].name == "capture_exploded_view"


def test_v090_named_face_mating_actions_registered_and_discoverable() -> None:
    from sw_cad_ai.bridge.sw_catalog import SOLIDWORKS_ACTION_CATALOG, discover_solidworks_actions

    by_name = {spec.name: spec for spec in SOLIDWORKS_ACTION_CATALOG}
    for action_name in ("name_face_by_ray", "add_mate_by_entity_name"):
        assert action_name in by_name
        assert by_name[action_name].workbench == "assembly_mates"

    assert "entity_name" in by_name["name_face_by_ray"].params_schema
    for key in (
        "mate_type",
        "comp1_name",
        "entity1_name",
        "entity1_type",
        "comp2_name",
        "entity2_name",
        "entity2_type",
        "alignment",
        "distance_mm",
        "angle_deg",
    ):
        assert key in by_name["add_mate_by_entity_name"].params_schema

    assert discover_solidworks_actions("name face by ray SetEntityName").matches[0].name == "name_face_by_ray"
    assert discover_solidworks_actions("add mate by entity name PivotBore").matches[0].name == "add_mate_by_entity_name"


def test_v090_zero_prompt_dual_gate_brain_and_mentor_prompt(tmp_path: Path) -> None:
    from sw_cad_ai.knowledge.brain_store import EngineeringBrainStore
    from sw_cad_ai.mcp_server.server import create_server

    store = EngineeringBrainStore(tmp_path / "brain_v090.duckdb")
    result = store.consult("Build this")

    assert result.solidworks_playbook["version"] in ("0.9.0", "0.9.5")
    assert "outer_aesthetic_envelope_and_internal_core" in result.dual_gate_protocol
    assert "mandatory_named_face_mating" in result.dual_gate_protocol
    assert "dual_score_acceptance_gate" in result.dual_gate_protocol
    assert "recommended_named_faces" in result.dual_gate_protocol

    mcp = create_server()
    prompt_res = asyncio.run(
        mcp.get_prompt("senior_solidworks_mentor", {"goal": "Build this", "mode": "engineering"})
    )
    mentor_text = prompt_res.messages[0].content.text
    for token in (
        "Build this",
        "name_face_by_ray",
        "add_mate_by_entity_name",
        "3.5 mm",
        "capture_section_view",
        "capture_exploded_view",
    ):
        assert token in mentor_text


def test_v095_import_step_component_registered_and_discoverable() -> None:
    from sw_cad_ai.bridge.sw_catalog import SOLIDWORKS_ACTION_CATALOG, discover_solidworks_actions

    by_name = {spec.name: spec for spec in SOLIDWORKS_ACTION_CATALOG}
    assert "import_step_component" in by_name
    spec = by_name["import_step_component"]
    assert spec.workbench == "document"
    assert spec.params_schema["step_path"]["required"] is True
    assert "save_sldprt_path" in spec.params_schema
    assert discover_solidworks_actions("import step component LoadFile4 SLDPRT").matches[0].name == "import_step_component"


def test_v095_zero_bias_autonomy_must_clarify_native_mcp_and_web_research(tmp_path: Path) -> None:
    from sw_cad_ai.knowledge.brain_store import (
        MUST_CLARIFY_INSTRUCTION,
        NATIVE_MCP_ONLY_DIRECTIVE,
        EngineeringBrainStore,
    )
    from sw_cad_ai.mcp_server.server import create_server

    with EngineeringBrainStore(tmp_path / "brain_v095.duckdb") as store:
        minimal = store.consult("Design this in SolidWorks")
        assert minimal.must_clarify_first is True
        assert 2 <= len(minimal.clarifying_questions) <= 3
        assert minimal.must_clarify_instruction == MUST_CLARIFY_INSTRUCTION
        assert "STOP and ask the user" in minimal.must_clarify_instruction
        assert minimal.needs_web_research is True
        assert "cache_engineering_knowledge" in minimal.web_research_instruction
        assert minimal.native_mcp_only == NATIVE_MCP_ONLY_DIRECTIVE
        assert "do NOT write or run standalone Python build scripts!" in minimal.native_mcp_only

        specified = store.consult(
            "3D print a functional 180mm PETG studio microphone",
            manufacturing_process="fdm_3d_printing",
            nozzle_mm=0.4,
            material="PETG",
        )
        assert specified.must_clarify_first is False
        assert specified.manufacturing_process == "fdm_3d_printing"
        assert specified.native_mcp_only == NATIVE_MCP_ONLY_DIRECTIVE

    mcp = create_server()
    prompt_res = asyncio.run(
        mcp.get_prompt("senior_solidworks_mentor", {"goal": "Design this in SolidWorks", "mode": "engineering"})
    )
    mentor_text = prompt_res.messages[0].content.text
    for token in (
        "STOP and ask the user",
        "must_clarify_first=True",
        NATIVE_MCP_ONLY_DIRECTIVE,
        "import_step_component",
        "cache_engineering_knowledge",
    ):
        assert token in mentor_text

