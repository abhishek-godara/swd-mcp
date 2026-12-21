"""Offline unit tests for MCP Batch 2 (v1.2): editing catalog, hints, diff, and working_copy."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from sw_cad_ai.bridge.sw_batch2 import (
    AssemblySnapshot,
    compute_assembly_diff,
    create_working_copy_file,
    execute_batch2_action,
    suggest_action_and_params,
)
from sw_cad_ai.bridge.sw_catalog import SOLIDWORKS_ACTION_CATALOG, discover_solidworks_actions


def test_batch2_catalog_contains_all_16_new_actions() -> None:
    names = {act.name for act in SOLIDWORKS_ACTION_CATALOG}
    assert len(SOLIDWORKS_ACTION_CATALOG) >= 94
    expected_new = {
        "edit_mate",
        "suppress_mate",
        "delete_mate",
        "swap_mate_entity",
        "flip_mate_alignment",
        "set_mate_limits",
        "edit_feature",
        "suppress_feature",
        "delete_feature",
        "rename_feature",
        "reorder_feature",
        "set_rollback_bar",
        "fully_define_sketch",
        "repair_sketch",
        "create_working_copy",
        "assembly_diff",
    }
    assert expected_new.issubset(names)
    res = discover_solidworks_actions(query="suppress_mate")
    assert res.matches and res.matches[0].name == "suppress_mate"


def test_suggest_action_and_params_typos_and_missing() -> None:
    typo = suggest_action_and_params("suppres_mate")
    assert "suppress_mate" in typo["did_you_mean"]

    missing = suggest_action_and_params("rename_feature", {"nam": "Boss-Extrude1"})
    assert "name" in missing["missing_required"]
    assert "new_name" in missing["missing_required"]
    assert missing["param_suggestions"]["nam"][0] == "name"


def test_compute_assembly_diff_detects_drift_mates_and_warnings() -> None:
    before = AssemblySnapshot(
        title="Arm.SLDASM",
        whats_wrong_count=0,
        components={
            "Base-1": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.0, 1, 0, 0, 0],
            "Link-1": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.01, 0.0, 0.0, 1, 0, 0, 0],
        },
        mates={"Coincident1": {"type": "coincident", "suppressed": False, "error": False}},
    )
    after = AssemblySnapshot(
        title="Arm.SLDASM",
        whats_wrong_count=1,
        components={
            "Base-1": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.0, 1, 0, 0, 0],
            "Link-1": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.015, 0.0, 0.0, 1, 0, 0, 0],
            "Pin-1": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.0, 1, 0, 0, 0],
        },
        mates={"Coincident1": {"type": "coincident", "suppressed": True, "error": False}},
    )
    diff = compute_assembly_diff(before, after, pos_tol_mm=0.01)
    assert diff.components_added == ["Pin-1"]
    assert diff.components_removed == []
    assert len(diff.components_moved) == 1
    assert diff.components_moved[0]["name"] == "Link-1"
    assert diff.components_moved[0]["drift_mm"] == pytest.approx(5.0, abs=0.01)
    assert len(diff.mates_changed) == 1
    assert diff.whats_wrong_delta == 1
    assert diff.is_clean is False


def test_create_working_copy_is_non_destructive(tmp_path: Path) -> None:
    src = tmp_path / "Bracket.SLDPRT"
    src.write_bytes(b"solidworks-bytes")
    dst = create_working_copy_file(src, suffix="_v2")
    assert dst.name == "Bracket_v2.SLDPRT"
    assert dst.read_bytes() == b"solidworks-bytes"
    with pytest.raises(FileExistsError):
        create_working_copy_file(src, suffix="_v2", overwrite=False)


def test_execute_batch2_actions_on_mock_doc() -> None:
    mate_def = SimpleNamespace(MateAlignment=0)

    class FakeFeat:
        def __init__(self, name: str) -> None:
            self.Name = name
            self.suppression: int | None = None

        def SetSuppression2(self, state: int, _opt: int, _cfgs) -> bool:
            self.suppression = state
            return True

        def Select2(self, _append: bool, _mark: int) -> bool:
            return True

        def GetDefinition(self):
            return mate_def

        def ModifyDefinition(self, _def, _doc, _comp) -> bool:
            return True

    feat = FakeFeat("Coincident1")
    doc = SimpleNamespace(
        FeatureByName=lambda n: feat if n == "Coincident1" else None,
        Extension=SimpleNamespace(DeleteSelection2=lambda _opt: True),
        SketchManager=SimpleNamespace(
            FullyDefineSketch=lambda *_args: 0,
            CheckSketchForFeature=lambda: True,
        ),
    )

    assert execute_batch2_action(doc, "suppress_mate", {"name": "Coincident1", "suppress": True})["ok"] is True
    assert feat.suppression == 0
    assert execute_batch2_action(doc, "flip_mate_alignment", {"name": "Coincident1"})["alignment_after"] == 1
    assert execute_batch2_action(doc, "delete_mate", {"name": "Coincident1"})["deleted"] is True
    assert execute_batch2_action(doc, "rename_feature", {"name": "Coincident1", "new_name": "MateBase"})["new_name"] == "MateBase"
    assert execute_batch2_action(doc, "fully_define_sketch", {})["fully_defined"] is True
    assert execute_batch2_action(doc, "repair_sketch", {})["ok"] is True
    assert execute_batch2_action(doc, "unknown_action", {}) is None
