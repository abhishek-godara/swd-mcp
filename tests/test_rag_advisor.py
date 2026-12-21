"""Tests for DuckDB RAG knowledge store, Senior SolidWorks Mentor, and MCP prompts/tools."""

import asyncio
import io
import json
from pathlib import Path
import urllib.error
import urllib.request

import pytest

from sw_cad_ai.advisor import (
    adjust_design_equations,
    consult_design_guide,
    finalize_design_plan,
)
from sw_cad_ai.knowledge import KnowledgeStore, resolve_gemini_api_key
from sw_cad_ai.mcp_server import create_server


def test_knowledge_store_ingests_starter_guides_offline_bm25(tmp_path: Path) -> None:
    db_file = tmp_path / "test_rag.duckdb"
    with KnowledgeStore(db_path=db_file, api_key="") as store:
        ingest1 = store.ingest_folder(use_embeddings=False)
        assert ingest1.files_scanned >= 4
        assert ingest1.files_ingested >= 4
        assert ingest1.chunks_total >= 10
        assert ingest1.embeddings_computed == 0

        # Idempotent second pass updates 0 chunks
        ingest2 = store.ingest_folder(use_embeddings=False)
        assert ingest2.chunks_updated == 0
        assert ingest2.chunks_total == ingest1.chunks_total

        hits_eq = store.search("Global Variables Tools Equations Scale_Factor", top_k=3, use_embeddings=False)
        assert hits_eq
        assert hits_eq[0].search_mode == "bm25_offline"
        assert "01_solidworks_parametric_equations" in hits_eq[0].source_path

        hits_dfm = store.search("Type III hardcoat anodize 130% corner radius", top_k=3, use_embeddings=False)
        assert hits_dfm
        assert any("03_dfm_across_processes" in h.source_path for h in hits_dfm)


def test_resolve_gemini_api_key_from_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text('# comment\nGEMINI_API_KEY="AIzaTestDummyKey123"\n', encoding="utf-8")
    assert resolve_gemini_api_key(env_file) == "AIzaTestDummyKey123"


def test_knowledge_store_hybrid_search_with_mock_gemini_and_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kdir = tmp_path / "docs"
    kdir.mkdir()
    (kdir / "guide.txt").write_text(
        "Section One\nSolidWorks Global Variables drive shaft diameters and fillets.\n",
        encoding="utf-8",
    )

    class _FakeResp:
        def __init__(self, payload: dict) -> None:
            self._buf = io.BytesIO(json.dumps(payload).encode("utf-8"))

        def read(self) -> bytes:
            return self._buf.read()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def fake_urlopen(req, timeout=15.0):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "embedContent" in url:
            return _FakeResp({"embedding": {"values": [0.8, 0.6, 0.0]}})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with KnowledgeStore(db_path=tmp_path / "hybrid.duckdb", api_key="fake-key") as store:
        ing = store.ingest_folder(kdir, use_embeddings=True)
        assert ing.embeddings_computed >= 1
        assert ing.embedding_model == "models/gemini-embedding-001"

        hits = store.search("shaft diameter equations", top_k=2, use_embeddings=True)
        assert hits
        assert hits[0].search_mode == "hybrid"
        assert hits[0].semantic_score is not None

        # Network outage falls back gracefully to offline BM25
        def broken_urlopen(_req, timeout=15.0):
            raise urllib.error.URLError("offline")

        monkeypatch.setattr(urllib.request, "urlopen", broken_urlopen)
        offline_hits = store.search("shaft diameter equations", top_k=2, use_embeddings=True)
        assert offline_hits
        assert offline_hits[0].search_mode == "bm25_offline"


def test_dc_motor_dont_know_to_loose_anchors_defaults_and_equation_scaling(tmp_path: Path) -> None:
    with KnowledgeStore(db_path=tmp_path / "mentor.duckdb", api_key="") as store:
        store.ingest_folder(use_embeddings=False)

        # 1. User says "I don't know" -> explain simply + reframe using loose relatable anchors
        uncertain_res = consult_design_guide(
            topic="Design a brushed or brushless DC motor assembly",
            user_context="I don't know what size or specs I need, no idea yet.",
            mode="engineering",
            store=store,
            use_llm=False,
        )
        assert uncertain_res.archetype == "dc_motor"
        assert uncertain_res.user_uncertain is True
        assert uncertain_res.delegated_to_mentor is False
        assert uncertain_res.reframings
        anchors = uncertain_res.reframings[0].loose_anchors
        assert len(anchors) == 3
        anchor_text = " ".join(f"{a.label} {a.approx_envelope}" for a in anchors).lower()
        assert "25" in anchor_text
        assert "45" in anchor_text
        assert "100" in anchor_text
        assert uncertain_res.rag_citations

        # 2. User delegates ("you decide") -> proceeds immediately without blocking
        delegated_res = consult_design_guide(
            topic="DC motor assembly",
            user_context="Still not sure, you decide and go ahead with sensible defaults.",
            mode="engineering",
            store=store,
            use_llm=False,
        )
        assert delegated_res.delegated_to_mentor is True
        assert delegated_res.ready_to_finalize is True
        assert "OD_Stator" in delegated_res.suggested_defaults

        # 3. finalize_design_plan outputs Equation-Driven SolidWorks Build Blueprint
        blueprint = finalize_design_plan(
            design_name="dc_motor_assembly",
            requirements_summary="General robotics DC motor with assumed defaults",
            mode="engineering",
            store=store,
            use_llm=False,
        )
        assert blueprint.archetype == "dc_motor"
        assert blueprint.scale_factor == 1.0
        var_map = {v.name: v for v in blueprint.global_variables}
        assert var_map["OD_Stator"].value == pytest.approx(45.0)
        assert var_map["L_Body"].value == pytest.approx(62.0)
        assert var_map["D_Shaft"].value == pytest.approx(6.0)
        assert '"OD_Stator" =' in blueprint.solidworks_equations_text
        assert any("assumed_default" in note for note in blueprint.assumptions_log)
        assert blueprint.feature_tree_steps[0].solidworks_feature_type == "Equations"

        # 4. adjust_design_equations scales 1.5x without rebuilding from scratch
        scaled = adjust_design_equations(
            blueprint,
            adjustment_instruction="Looks too small, scale 1.5x please",
        )
        scaled_vars = {v.name: v.value for v in scaled.blueprint.global_variables}
        assert scaled.blueprint.scale_factor == pytest.approx(1.5)
        assert scaled_vars["Scale_Factor"] == pytest.approx(1.5)
        assert scaled_vars["OD_Stator"] == pytest.approx(67.5)
        assert scaled_vars["L_Body"] == pytest.approx(93.0)
        assert scaled_vars["D_Shaft"] == pytest.approx(9.0)
        assert "OD_Stator" in scaled.changed_variables
        assert scaled.snapped_standard_notes

        # 5. Direct Global Variable override propagates downstream equations (ID_Housing, T_Wall)
        tweaked = adjust_design_equations(
            scaled.blueprint,
            adjustment_instruction="Set stator OD to 80 mm",
            variable_overrides={"OD_Stator": 80.0},
        )
        tweaked_vars = {v.name: v.value for v in tweaked.blueprint.global_variables}
        assert tweaked_vars["OD_Stator"] == pytest.approx(80.0)
        assert tweaked_vars["T_Wall"] == pytest.approx(6.4)
        assert tweaked_vars["ID_Housing"] == pytest.approx(80.0 - 2.0 * 6.4)


def test_quick_mode_and_gemini_flash_optional_synthesis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Quick mode with concrete topic jumps straight to ready_to_finalize
    with KnowledgeStore(db_path=tmp_path / "quick.duckdb", api_key="") as store:
        store.ingest_folder(use_embeddings=False)
        quick_res = consult_design_guide(
            topic="3D printed electronics enclosure for Raspberry Pi",
            user_context="Make a bench box in PETG",
            mode="quick",
            store=store,
            use_llm=False,
        )
        assert quick_res.mode == "quick"
        assert quick_res.archetype == "enclosure"
        assert quick_res.ready_to_finalize is True

    # Mock Gemini Flash synthesis when GEMINI_API_KEY is present
    monkeypatch.setenv("GEMINI_API_KEY", "fake-flash-key")

    class _FlashResp:
        def read(self) -> bytes:
            return json.dumps(
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": "Start with a datum-first Master Sketch and Global Variables for your enclosure."
                                    }
                                ]
                            }
                        }
                    ]
                }
            ).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda _req, timeout=15.0: _FlashResp())

    with KnowledgeStore(db_path=tmp_path / "flash.duckdb", api_key="") as store:
        store.ingest_folder(use_embeddings=False)
        res = consult_design_guide(
            topic="Electronics enclosure",
            user_context="I don't know the dimensions yet",
            mode="engineering",
            store=store,
            use_llm=True,
        )
        assert res.synthesis_source == "gemini_flash"
        assert "Global Variables" in res.mentor_guidance


def test_mcp_server_exposes_16_tools_and_senior_mentor_prompt(tmp_path: Path) -> None:
    server = create_server()
    tools = asyncio.run(server.list_tools())
    tool_names = {t.name for t in tools}
    assert len(tool_names) == 40
    assert {
        "ingest_knowledge_folder",
        "consult_design_guide",
        "finalize_design_plan",
        "adjust_design_equations",
        "plan_assembly_blueprint",
        "inspect_assembly_context",
        "plan_assembly_change",
    }.issubset(tool_names)

    prompts = asyncio.run(server.list_prompts())
    prompt_names = {p.name for p in prompts}
    assert "senior_solidworks_mentor" in prompt_names

    prompt_res = asyncio.run(
        server.get_prompt("senior_solidworks_mentor", {"goal": "DC motor", "mode": "quick"})
    )
    prompt_text = prompt_res.messages[0].content.text
    assert "consult_design_guide" in prompt_text
    assert "finalize_design_plan" in prompt_text
    assert "adjust_design_equations" in prompt_text

    # Call new MCP tools end-to-end
    db_file = tmp_path / "mcp_rag.duckdb"
    ing_res = asyncio.run(
        server.call_tool(
            "ingest_knowledge_folder",
            {"db_path": str(db_file), "use_embeddings": False},
        )
    )
    assert not ing_res.is_error
    ing_data = json.loads(ing_res.content[0].text)
    assert ing_data["files_ingested"] >= 4

    consult_res = asyncio.run(
        server.call_tool(
            "consult_design_guide",
            {
                "topic": "DC motor",
                "user_context": "no idea what size",
                "mode": "engineering",
                "db_path": str(db_file),
                "use_llm": False,
            },
        )
    )
    assert not consult_res.is_error
    consult_data = json.loads(consult_res.content[0].text)
    assert consult_data["user_uncertain"] is True

    fin_res = asyncio.run(
        server.call_tool(
            "finalize_design_plan",
            {
                "design_name": "dc_motor",
                "mode": "quick",
                "db_path": str(db_file),
                "use_llm": False,
            },
        )
    )
    assert not fin_res.is_error
    bp_data = json.loads(fin_res.content[0].text)

    adj_res = asyncio.run(
        server.call_tool(
            "adjust_design_equations",
            {
                "blueprint_payload": bp_data,
                "adjustment_instruction": "scale 1.5x",
            },
        )
    )
    assert not adj_res.is_error
    adj_data = json.loads(adj_res.content[0].text)
    assert adj_data["blueprint"]["scale_factor"] == pytest.approx(1.5)
    assert adj_data["changed_variables"]["OD_Stator"]["new"] == pytest.approx(67.5)
