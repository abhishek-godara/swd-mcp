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
