"""Tests for Screw-Theory Jacobian kinematics diagnostics and two-stage OCCT tool access."""

import asyncio
import json
from pathlib import Path

import build123d as b3d
import pytest

from sw_cad_ai.auditor import (
    AssemblyBody,
    AssemblyMate,
    FastenerAccessSpec,
    MateType,
    Severity,
    analyze_assembly_kinematics,
    audit_wrench_access,
    build_clean_assembly_step,
)
from sw_cad_ai.mcp_server import create_server


def test_kinematics_minimal_hinge_and_concentric_nullspace() -> None:
    bodies = [
        AssemblyBody(body_id="base", grounded=True),
        AssemblyBody(body_id="arm", grounded=False, centroid_mm=(25.0, 0.0, 10.0)),
    ]

    # Single CONCENTRIC mate along Z at (0, 0, 0) -> rank 4, M = 2 (Tz and Rz)
    concentric_only = analyze_assembly_kinematics(
        bodies=bodies,
        mates=[
            AssemblyMate(
                mate_id="M_CONC",
                mate_type=MateType.CONCENTRIC,
                body_a="base",
                body_b="arm",
                point_a_mm=(0.0, 0.0, 0.0),
                axis_a=(0.0, 0.0, 1.0),
            )
        ],
    )
    assert concentric_only.jacobian_rank == 4
    assert concentric_only.mobility == 2
    assert concentric_only.redundant_constraints == 0
    assert len(concentric_only.unrestrained_dofs) == 2
    assert concentric_only.audit_report.passed is True

    # Single REVOLUTE mate -> rank 5, M = 1 (pure Rz rotation about pivot), r = 0 -> GREEN
    rev_report = analyze_assembly_kinematics(
        bodies=bodies,
        mates=[
            AssemblyMate(
                mate_id="M_REV",
                mate_type=MateType.REVOLUTE,
                body_a="base",
                body_b="arm",
                point_a_mm=(0.0, 0.0, 0.0),
                axis_a=(0.0, 0.0, 1.0),
            )
        ],
        expected_mobility=1,
    )
    assert rev_report.jacobian_rank == 5
    assert rev_report.mobility == 1
    assert rev_report.redundant_constraints == 0
    assert rev_report.classification == "MECHANISM_VALID"
    assert rev_report.audit_report.passed is True
    assert rev_report.audit_report.yellow_count == 0
    assert rev_report.audit_report.red_count == 0


def test_kinematics_four_bar_linkage_beats_grubler_kutzbach() -> None:
    """Planar 4-bar linkage: naive 3D GK gives M=-2, Screw-Theory SVD gives M=1."""
    bodies = [
        AssemblyBody(body_id="ground", grounded=True),
        AssemblyBody(body_id="crank", centroid_mm=(20.0, 0.0, 0.0)),
        AssemblyBody(body_id="coupler", centroid_mm=(40.0, 15.0, 0.0)),
        AssemblyBody(body_id="rocker", centroid_mm=(0.0, 15.0, 0.0)),
    ]
    mates = [
        AssemblyMate(
            mate_id="J1_GC",
            mate_type=MateType.REVOLUTE,
            body_a="ground",
            body_b="crank",
            point_a_mm=(0.0, 0.0, 0.0),
            axis_a=(0.0, 0.0, 1.0),
        ),
        AssemblyMate(
            mate_id="J2_CL",
            mate_type=MateType.REVOLUTE,
            body_a="crank",
            body_b="coupler",
            point_a_mm=(40.0, 0.0, 0.0),
            axis_a=(0.0, 0.0, 1.0),
        ),
        AssemblyMate(
            mate_id="J3_LR",
            mate_type=MateType.REVOLUTE,
            body_a="coupler",
            body_b="rocker",
            point_a_mm=(40.0, 30.0, 0.0),
            axis_a=(0.0, 0.0, 1.0),
        ),
        AssemblyMate(
            mate_id="J4_RG",
            mate_type=MateType.REVOLUTE,
            body_a="rocker",
            body_b="ground",
            point_a_mm=(0.0, 30.0, 0.0),
            axis_a=(0.0, 0.0, 1.0),
        ),
    ]

    rep = analyze_assembly_kinematics(bodies=bodies, mates=mates, expected_mobility=1)
    assert rep.constraint_rows == 20
    assert rep.jacobian_rank == 17
    assert rep.mobility == 1
    assert rep.redundant_constraints == 3
    assert rep.classification == "BENIGN_REDUNDANCY"
    assert rep.audit_report.passed is True
    assert rep.audit_report.yellow_count >= 1
    assert rep.audit_report.red_count == 0

    # Adding a rigid brace across ground->coupler locks the linkage (M=0 != expected 1 -> RED)
    locked = analyze_assembly_kinematics(
        bodies=bodies,
        mates=[
            *mates,
            AssemblyMate(
                mate_id="BRACE_LOCK",
                mate_type=MateType.RIGID,
                body_a="ground",
                body_b="coupler",
                point_a_mm=(20.0, 15.0, 0.0),
            ),
        ],
        expected_mobility=1,
    )
    assert locked.mobility == 0
    assert locked.audit_report.passed is False
    assert locked.audit_report.red_count >= 1


def test_kinematics_distinguishes_benign_redundancy_from_contradictory_mates() -> None:
    bodies = [
        AssemblyBody(body_id="plate_a", grounded=True),
        AssemblyBody(body_id="plate_b", centroid_mm=(25.0, 0.0, 10.0)),
    ]

    # Case 1: Benign Geometric Redundancy — two aligned coaxial pins at 50.0 mm pitch (r > 0, residual ~ 0 -> YELLOW)
    benign = analyze_assembly_kinematics(
        bodies=bodies,
        mates=[
            AssemblyMate(
                mate_id="PIN_1",
                mate_type=MateType.CONCENTRIC,
                body_a="plate_a",
                body_b="plate_b",
                point_a_mm=(0.0, 0.0, 0.0),
                point_b_mm=(0.0, 0.0, 0.0),
                axis_a=(0.0, 0.0, 1.0),
            ),
            AssemblyMate(
                mate_id="PIN_2",
                mate_type=MateType.CONCENTRIC,
                body_a="plate_a",
                body_b="plate_b",
                point_a_mm=(50.0, 0.0, 0.0),
                point_b_mm=(50.0, 0.0, 0.0),
                axis_a=(0.0, 0.0, 1.0),
            ),
        ],
    )
    assert benign.redundant_constraints == 3
    assert benign.residual_norm == pytest.approx(0.0, abs=1e-6)
    assert benign.classification == "BENIGN_REDUNDANCY"
    assert benign.audit_report.passed is True
    assert any(
        f.rule_id == "KIN-MATES-001" and f.severity == Severity.YELLOW
        for f in benign.audit_report.findings
    )

    # Case 2: Impossible Contradictory Mates — PIN_2 has 0.5 mm center-to-center mismatch -> RED
    contradictory = analyze_assembly_kinematics(
        bodies=bodies,
        mates=[
            AssemblyMate(
                mate_id="PIN_1",
                mate_type=MateType.CONCENTRIC,
                body_a="plate_a",
                body_b="plate_b",
                point_a_mm=(0.0, 0.0, 0.0),
                point_b_mm=(0.0, 0.0, 0.0),
                axis_a=(0.0, 0.0, 1.0),
            ),
            AssemblyMate(
                mate_id="PIN_2",
                mate_type=MateType.CONCENTRIC,
                body_a="plate_a",
                body_b="plate_b",
                point_a_mm=(50.0, 0.0, 0.0),
                point_b_mm=(50.5, 0.0, 0.0),
                axis_a=(0.0, 0.0, 1.0),
            ),
        ],
    )
    assert contradictory.redundant_constraints == 3
    assert contradictory.residual_norm == pytest.approx(0.5, abs=1e-4)
    assert contradictory.incompatible_residual_norm > 0.1
    assert contradictory.classification == "CONTRADICTORY_MATES"
    assert contradictory.audit_report.passed is False
    assert any(
        f.rule_id == "KIN-MATES-001" and f.severity == Severity.RED
        for f in contradictory.audit_report.findings
    )


def test_tool_access_auto_detects_clean_step_fasteners(tmp_path: Path) -> None:
    step_path = build_clean_assembly_step(tmp_path / "clean_asm.step")
    rep = audit_wrench_access(step_path=step_path)
    assert rep.fastener_count == 2
    assert rep.red_count == 0
    assert rep.yellow_count == 0
    assert rep.green_count == 2
    assert rep.audit_report.passed is True


def test_tool_access_two_stage_install_red_vs_cover_yellow(tmp_path: Path) -> None:
    # Base bracket (stage 1) with an overhanging flange blocking bolt_blocked at stage 1,
    # plus a removable top cover (stage 2) blocking bolt_serviceable only after cover install.
    with b3d.BuildPart() as base_b:
        with b3d.Locations((0.0, 0.0, 5.0)):
            b3d.Box(120.0, 60.0, 10.0)
        # Connected upright post + overhanging flange above (-30, 0) at Z = 22..32
        with b3d.Locations((-52.0, 0.0, 21.0)):
            b3d.Box(16.0, 24.0, 22.0)
        with b3d.Locations((-36.0, 0.0, 27.0)):
            b3d.Box(36.0, 24.0, 10.0)
    base_part = base_b.part
    base_part.label = "base_bracket"

    with b3d.BuildPart() as cover_b:
        # Removable cover over (+30, 0) at Z = 25..31
        with b3d.Locations((30.0, 0.0, 28.0)):
            b3d.Box(30.0, 30.0, 6.0)
    cover_part = cover_b.part
    cover_part.label = "top_cover"

    step_file = tmp_path / "two_stage_access.step"
    b3d.export_step(b3d.Compound(children=[base_part, cover_part]), str(step_file))

    rep = audit_wrench_access(
        step_path=step_file,
        part_stages={"solid_0": 1, "solid_1": 2},
        fasteners=[
            FastenerAccessSpec(
                fastener_id="BOLT_BLOCKED_INSTALL",
                head_center_mm=(-30.0, 0.0, 10.0),
                approach_axis=(0.0, 0.0, 1.0),
                tool_type="socket",
                thread_size="M6",
                install_stage=1,
            ),
            FastenerAccessSpec(
                fastener_id="BOLT_COVER_ONLY",
                head_center_mm=(30.0, 0.0, 10.0),
                approach_axis=(0.0, 0.0, 1.0),
                tool_type="socket",
                thread_size="M6",
                install_stage=1,
            ),
        ],
    )

    assert rep.fastener_count == 2
    assert rep.red_count == 1
    assert rep.yellow_count == 1
    assert rep.green_count == 0
    assert rep.audit_report.passed is False

    by_id = {r.fastener_id: r for r in rep.fastener_results}
    assert by_id["BOLT_BLOCKED_INSTALL"].severity == Severity.RED
    assert by_id["BOLT_BLOCKED_INSTALL"].install_stage.axial_clear is False

    assert by_id["BOLT_COVER_ONLY"].severity == Severity.YELLOW
    assert by_id["BOLT_COVER_ONLY"].install_stage.axial_clear is True
    assert by_id["BOLT_COVER_ONLY"].final_stage.axial_clear is False


def test_tool_access_hex_key_radial_swing_sweep() -> None:
    # One-sided wall at X = +12..22 mm leaves ~240 deg clear swing -> GREEN
    with b3d.BuildPart() as one_wall:
        with b3d.Locations((18.0, 0.0, 15.0)):
            b3d.Box(10.0, 60.0, 30.0)
    wall_part = one_wall.part
    wall_part.label = "side_wall"

    green_rep = audit_wrench_access(
        solids=[wall_part],
        fasteners=[
            FastenerAccessSpec(
                fastener_id="SHCS_ONE_WALL",
                head_center_mm=(0.0, 0.0, 0.0),
                approach_axis=(0.0, 0.0, 1.0),
                tool_type="hex_key",
                thread_size="M6",
                min_swing_angle_deg=60.0,
            )
        ],
    )
    assert green_rep.green_count == 1
    assert green_rep.fastener_results[0].final_stage.swing_clear is True
    assert green_rep.fastener_results[0].final_stage.max_clear_swing_deg >= 180.0

    # 4-sided narrow well (inner square 20x20 mm around origin, L-key arm is 28 mm) -> RED
    with b3d.BuildPart() as well_b:
        with b3d.Locations((0.0, 0.0, 15.0)):
            b3d.Box(40.0, 40.0, 30.0)
            b3d.Box(20.0, 20.0, 32.0, mode=b3d.Mode.SUBTRACT)
    well_part = well_b.part
    well_part.label = "narrow_pocket"

    red_rep = audit_wrench_access(
        solids=[well_part],
        fasteners=[
            FastenerAccessSpec(
                fastener_id="SHCS_TRAPPED_WELL",
                head_center_mm=(0.0, 0.0, 0.0),
                approach_axis=(0.0, 0.0, 1.0),
                tool_type="hex_key",
                thread_size="M6",
                min_swing_angle_deg=60.0,
            )
        ],
    )
    assert red_rep.red_count == 1
    assert red_rep.fastener_results[0].install_stage.swing_clear is False
    assert red_rep.fastener_results[0].install_stage.max_clear_swing_deg == 0.0


def test_mcp_tool_audit_kinematics_and_access_end_to_end(tmp_path: Path) -> None:
    step_path = build_clean_assembly_step(tmp_path / "clean_for_mcp.step")
    server = create_server()

    res = asyncio.run(
        server.call_tool(
            "audit_kinematics_and_access",
            {
                "target_name": "bracket_assembly",
                "bodies": [
                    {"body_id": "base_plate", "grounded": True},
                    {"body_id": "top_plate", "grounded": False, "centroid_mm": [0.0, 0.0, 16.0]},
                ],
                "mates": [
                    {
                        "mate_id": "BOLT_L",
                        "mate_type": "concentric",
                        "body_a": "base_plate",
                        "body_b": "top_plate",
                        "point_a_mm": [-28.0, 0.0, 12.0],
                        "axis_a": [0.0, 0.0, 1.0],
                    },
                    {
                        "mate_id": "BOLT_R",
                        "mate_type": "concentric",
                        "body_a": "base_plate",
                        "body_b": "top_plate",
                        "point_a_mm": [28.0, 0.0, 12.0],
                        "axis_a": [0.0, 0.0, 1.0],
                    },
                    {
                        "mate_id": "FACE_MATING",
                        "mate_type": "planar_coincident",
                        "body_a": "base_plate",
                        "body_b": "top_plate",
                        "point_a_mm": [0.0, 0.0, 12.0],
                        "axis_a": [0.0, 0.0, 1.0],
                    },
                ],
                "step_path": str(step_path),
            },
        )
    )
    assert not res.is_error
    payload = json.loads(res.content[0].text)
    assert payload["passed"] is True
    assert payload["red_count"] == 0
    assert payload["yellow_count"] >= 1  # benign redundancy from 2 bolts + planar mate
    assert payload["kinematics"]["mobility"] == 0
    assert payload["kinematics"]["classification"] == "BENIGN_REDUNDANCY"
    assert payload["tool_access"]["fastener_count"] == 2
    assert payload["tool_access"]["green_count"] == 2
    assert "# Audit Report: `bracket_assembly`" in payload["markdown"]
