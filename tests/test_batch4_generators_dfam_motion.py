"""Offline unit tests for MCP Batch 4 (v1.4): equation generators, DfAM, and 3-stage motion."""

from __future__ import annotations

import pytest

from sw_cad_ai.bridge.sw_batch4 import (
    PrinterProfile,
    audit_part_dfam,
    build_generator_equations,
    run_motion_check,
)
from sw_cad_ai.bridge.sw_catalog import SOLIDWORKS_ACTION_CATALOG


def test_catalog_contains_batch4_actions() -> None:
    names = {act.name for act in SOLIDWORKS_ACTION_CATALOG}
    assert len(SOLIDWORKS_ACTION_CATALOG) == 248
    assert {
        "generate_spur_gear",
        "generate_helical_spring",
        "generate_oring_groove",
        "audit_part_dfam",
        "run_motion_check",
    }.issubset(names)


def test_equation_generators() -> None:
    gear = build_generator_equations("spur_gear", {"module_mm": 2.0, "teeth": 20})
    assert gear.global_variables["PitchDia"] == pytest.approx(40.0)
    assert any("PitchDia" in eq for eq in gear.equations)

    spring = build_generator_equations("helical_spring", {"wire_dia_mm": 1.5, "mean_dia_mm": 12.0, "active_coils": 8, "pitch_mm": 4.0})
    assert spring.global_variables["FreeLength"] == pytest.approx(32.0)

    oring = build_generator_equations("oring_groove", {"cord_dia_mm": 2.0, "squeeze_ratio": 0.2})
    assert oring.global_variables["GrooveDepth"] == pytest.approx(1.6)


def test_audit_part_dfam_and_cots_skip() -> None:
    cots = audit_part_dfam("M4x12-SHCS", is_cots=True)
    assert cots.skipped_cots is True
    assert cots.passed is True

    bad = audit_part_dfam(
        "ThinCover",
        profile=PrinterProfile(process="fdm", min_wall_mm=1.2, max_overhang_deg=45.0, min_clearance_mm=0.25),
        min_wall_measured_mm=0.8,
        max_overhang_measured_deg=55.0,
    )
    assert bad.passed is False
    codes = {f.code for f in bad.findings}
    assert "WALL-THIN" in codes
    assert "OVERHANG" in codes


def test_run_motion_check_never_silently_downgrades() -> None:
    rep_ok = run_motion_check(dof_count=1, sweep_clashes=0, motion_study_available=False, require_motion_study=False)
    assert rep_ok.passed is True
    assert rep_ok.stages[2].status == "unavailable"

    rep_req = run_motion_check(dof_count=1, sweep_clashes=0, motion_study_available=False, require_motion_study=True)
    assert rep_req.passed is False
    assert rep_req.stages[2].status == "error"

    rep_clash = run_motion_check(dof_count=1, sweep_clashes=2, motion_study_available=True)
    assert rep_clash.passed is False
    assert rep_clash.stages[1].status == "error"
