"""Tests for build123d STEP fixtures and multi-engine STEP auditor."""

import json
from pathlib import Path

import pytest

from sw_cad_ai.auditor import (
    Severity,
    audit_step_file,
    build_clean_assembly_step,
    build_flawed_assembly_step,
)


def test_clean_step_assembly_passes_all_audits(tmp_path: Path) -> None:
    step_path = build_clean_assembly_step(tmp_path / "clean_asm.step")
    assert step_path.exists()

    report = audit_step_file(step_path, tool_diameter_mm=6.0, min_wall_mm=1.0)
    assert report.passed is True
    assert report.red_count == 0
    assert report.metadata["solid_count"] == 4
    assert report.metadata["total_interference_mm3"] == pytest.approx(0.0, abs=1e-2)
    assert report.metadata["coaxial_empty_hole_pairs"] == 0
    assert report.metadata["thin_wall_count"] == 0
    assert report.metadata["sharp_pocket_count"] == 0

    # Verify JSON & Markdown serialization
    parsed_json = json.loads(report.to_json())
    assert parsed_json["target"] == "clean_asm.step"
    md = report.to_markdown()
    assert "# Audit Report: `clean_asm.step`" in md
    assert "PASS" in md


def test_flawed_step_assembly_catches_all_injected_defects(tmp_path: Path) -> None:
    step_path = build_flawed_assembly_step(tmp_path / "flawed_asm.step")
    assert step_path.exists()

    report = audit_step_file(step_path, tool_diameter_mm=6.0, min_wall_mm=1.0)
    assert report.passed is False
    assert report.red_count >= 4

    red_rules = {f.rule_id for f in report.findings if f.severity == Severity.RED}
    # 1. Multi-solid interference (~7931 mm^3 for 2mm overlap of 80x50 minus two Ø6.6 holes)
    assert "ASM-INTERF-001" in red_rules
    assert report.metadata["total_interference_mm3"] > 7000.0

    # 2. Coaxial empty M6 bolt holes (2 pairs)
    assert "ASM-FASTENER-001" in red_rules
    assert report.metadata["coaxial_empty_hole_pairs"] == 2

    # 3. Sharp internal pocket corners (R=0)
    assert "DFM-CORNER-001" in red_rules
    assert report.metadata["sharp_pocket_count"] >= 1

    # 4. Thin wall < 1.0 mm (0.6 mm wall on +Y)
    assert "DFM-WALL-001" in red_rules
    assert report.metadata["thin_wall_count"] >= 1

    # Verify Markdown and quiddity feature extraction metadata
    assert report.metadata["quiddity_features"]
    md = report.to_markdown()
    assert "FAIL (RED violations present)" in md
    assert "ASM-INTERF-001" in md
    assert "ASM-FASTENER-001" in md
    assert "DFM-CORNER-001" in md
    assert "DFM-WALL-001" in md


def test_audit_step_file_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        audit_step_file(tmp_path / "does_not_exist.step")
