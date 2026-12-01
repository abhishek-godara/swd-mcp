"""Comprehensive tests for Layer 1 (intent) and Layer 2 (solvers)."""

import json

import pytest

from sw_cad_ai.intent import (
    ClarifierEngine,
    DesignIntentIR,
    EarsRequirement,
    ParameterProvenance,
    RequirementKind,
    SpecParameter,
    SpecPoisoningError,
    SuhCouplingKind,
    SuhDependency,
    analyze_suh_coupling,
)
from sw_cad_ai.solvers import (
    PE_DISCLAIMER_BANNER,
    CncDfmInput,
    CoatingSpec,
    StackContributor,
    StandardsStore,
    analyze_iso286_fit,
    check_cnc_dfm,
    generate_calculation_receipt,
    solve_tolerance_stack,
)


def test_design_intent_ir_blocks_unconfirmed_specs_with_spec_poisoning_error() -> None:
    intent = DesignIntentIR(
        part_name="spindle_mount",
        material="6061-T6",
        material_confirmed=True,
        target_process="cnc_3axis",
        process_confirmed=True,
        requirements=[
            EarsRequirement(
                id="REQ-1",
                kind=RequirementKind.DEMAND,
                statement="WHEN axial load is 500 N, the flange SHALL maintain SF >= 2.0.",
                confirmed=True,
                ears_pattern="event_driven",
            ),
            EarsRequirement(
                id="REQ-2",
                kind=RequirementKind.WISH,
                statement="Prefer mass under 180 g.",
                confirmed=False,
            ),
        ],
        parameters={
            "bore_dia_mm": SpecParameter(
                value=22.0,
                unit="mm",
                confirmed=False,
                provenance=ParameterProvenance.ASSUMED_DEFAULT,
                critical=True,
            ),
            "chamfer_mm": SpecParameter(
                value=0.5,
                unit="mm",
                confirmed=False,
                provenance=ParameterProvenance.ASSUMED_DEFAULT,
                critical=False,
            ),
        },
    )

    assert not intent.is_ready_for_generation()
    with pytest.raises(SpecPoisoningError) as exc_info:
        intent.assert_ready_for_cad()
    assert "parameter:bore_dia_mm" in exc_info.value.unconfirmed_items

    # Confirm critical parameter (non-critical WISH & chamfer remain optional)
    confirmed_intent = intent.model_copy(
        update={
            "parameters": {
                **intent.parameters,
                "bore_dia_mm": intent.parameters["bore_dia_mm"].model_copy(
                    update={"confirmed": True, "provenance": ParameterProvenance.USER}
                ),
            }
        }
    )
    assert confirmed_intent.is_ready_for_generation()
    confirmed_intent.assert_ready_for_cad()


def test_suh_fr_dp_coupling_uncoupled_decoupled_and_coupled() -> None:
    uncoupled = analyze_suh_coupling(
        [
            SuhDependency(fr_id="FR1", dp_ids=["DP_bore"]),
            SuhDependency(fr_id="FR2", dp_ids=["DP_flange_thickness"]),
        ]
    )
    assert uncoupled.coupling_kind == SuhCouplingKind.UNCOUPLED
    assert uncoupled.design_matrix == [[1, 0], [0, 1]]

    decoupled = analyze_suh_coupling(
        [
            SuhDependency(fr_id="FR2_housing_od", dp_ids=["DP1_shaft_dia", "DP2_wall"]),
            SuhDependency(fr_id="FR1_shaft_torque", dp_ids=["DP1_shaft_dia"]),
        ]
    )
    assert decoupled.coupling_kind == SuhCouplingKind.DECOUPLED
    assert decoupled.fr_order == ["FR1_shaft_torque", "FR2_housing_od"]
    assert decoupled.dp_order == ["DP1_shaft_dia", "DP2_wall"]

    coupled = analyze_suh_coupling(
        [
            SuhDependency(fr_id="FR1_stiffness", dp_ids=["DP_wall", "DP_slot_len"]),
            SuhDependency(fr_id="FR2_snap_force", dp_ids=["DP_wall", "DP_slot_len"]),
        ]
    )
    assert coupled.coupling_kind == SuhCouplingKind.COUPLED
    assert coupled.coupled_cycles == [["FR1_stiffness", "FR2_snap_force"]]
    assert coupled.warnings


def test_clarifier_engine_ranks_high_evpi_questions_first() -> None:
    intent = DesignIntentIR(
        part_name="motor_bracket",
        material="6061-T6",
        material_confirmed=False,
        target_process="cnc_3axis",
        process_confirmed=False,
        requirements=[
            EarsRequirement(
                id="REQ-D1",
                kind=RequirementKind.DEMAND,
                statement="Bracket SHALL mount a NEMA-23 stepper motor.",
                confirmed=False,
            ),
            EarsRequirement(
                id="REQ-W1",
                kind=RequirementKind.WISH,
                statement="Prefer anodized black finish.",
                confirmed=False,
            ),
        ],
        parameters={
            "wall_mm": SpecParameter(
                value=4.0,
                unit="mm",
                confirmed=False,
                provenance=ParameterProvenance.ASSUMED_DEFAULT,
                critical=True,
            ),
            "cosmetic_chamfer_mm": SpecParameter(
                value=0.3,
                unit="mm",
                confirmed=False,
                provenance=ParameterProvenance.ASSUMED_DEFAULT,
                critical=False,
            ),
        },
    )

    engine = ClarifierEngine()
    questions = engine.generate_questions(intent, max_questions=6)
    assert len(questions) >= 4
    # EVPI scores must be descending
    scores = [q.evpi_score for q in questions]
    assert scores == sorted(scores, reverse=True)
    # Tier-1 blockers (process, material, DEMAND) appear ahead of cosmetic WISH
    slots = [q.slot for q in questions]
    assert "target_process" in slots[:3]
    assert "requirement:REQ-D1" in slots[:3]
    if "wish:REQ-W1" in slots:
        assert slots.index("wish:REQ-W1") > slots.index("target_process")


def test_iso286_fit_and_type_iii_hardcoat_anodize_50_50_trap() -> None:
    nominal = analyze_iso286_fit(nominal_mm=20.0, hole_fit="H7", shaft_fit="g6")
    assert nominal.nominal_fit_class == "Clearance Fit"
    assert nominal.nominal_mmc_um == pytest.approx(7.0)
    assert nominal.nominal_lmc_um == pytest.approx(41.0)
    assert nominal.coating_fit_trap_detected is False

    # Type III 25 um hardcoat on bore: 50/50 rule -> -25 um on bore ID -> breaks H7/g6!
    bore_coated = analyze_iso286_fit(
        nominal_mm=20.0,
        hole_fit="H7",
        shaft_fit="g6",
        coating=CoatingSpec(
            coating_type="type_iii_hardcoat_anodize",
            thickness_um=25.0,
            coated_member="hole",
        ),
    )
    assert bore_coated.coating_fit_trap_detected is True
    assert bore_coated.post_coating_mmc_um == pytest.approx(-18.0)
    assert bore_coated.post_coating_lmc_um == pytest.approx(16.0)
    assert bore_coated.post_coating_fit_class == "Transition Fit"
    assert bore_coated.pre_tank_hole_offset_um == pytest.approx(25.0)

    # Both coated -> full interference
    both_coated = analyze_iso286_fit(
        nominal_mm=20.0,
        hole_fit="H7",
        shaft_fit="g6",
        coating=CoatingSpec(
            coating_type="type_iii_hardcoat_anodize",
            thickness_um=25.0,
            coated_member="both",
        ),
    )
    assert both_coated.coating_fit_trap_detected is True
    assert both_coated.post_coating_fit_class == "Interference Fit"
    assert both_coated.post_coating_mmc_um == pytest.approx(-43.0)
    assert both_coated.pre_tank_shaft_offset_um == pytest.approx(-25.0)


def test_duckdb_standards_store_iso273_din338_and_alloys() -> None:
    store = StandardsStore()
    try:
        # ISO 273 M3 - M16
        assert store.get_iso273_clearance(3.0, "medium") == 3.4
        assert store.get_iso273_clearance(6.0, "medium") == 6.6
        assert store.get_iso273_clearance(16.0, "medium") == 17.5
        assert store.get_iso273_clearance(10.0, "fine") == 10.5
        assert store.get_iso273_clearance(10.0, "coarse") == 12.0

        # DIN 338 drills: 0.1 mm steps <= 10, 0.5 mm steps > 10
        drills = store.list_din338_drills()
        assert 3.3 in drills
        assert 6.8 in drills
        assert 10.5 in drills
        assert 10.7 not in drills
        assert store.snap_din338_drill(7.37, mode="nearest") == 7.4
        assert store.snap_din338_drill(10.2, mode="ceil") == 10.5

        # Common engineering alloys
        al = store.get_alloy("6061-T6")
        assert al is not None
        assert al.yield_mpa == pytest.approx(276.0)
        assert al.anodizable is True
        ss = store.get_alloy("304_SS")
        assert ss is not None
        assert ss.anodizable is False
        assert len(store.list_alloys()) >= 8
    finally:
        store.close()


def test_cnc_dfm_checker_130_rule_thin_wall_and_ld_ratio() -> None:
    clean = check_cnc_dfm(
        CncDfmInput(
            material_category="metal",
            internal_corner_radius_mm=4.0,  # 1.33 * 3.0 mm tool radius
            tool_diameter_mm=6.0,
            min_wall_thickness_mm=2.5,
            hole_diameter_mm=6.0,
            hole_depth_mm=15.0,  # L/D = 2.5
        )
    )
    assert clean.passed is True
    assert clean.violations == []
    assert clean.warnings == []

    # Exact 1.0x tool radius triggers 130% warning; < tool radius triggers RED
    wrap_trap = check_cnc_dfm(
        CncDfmInput(
            material_category="metal",
            internal_corner_radius_mm=3.0,  # exact R_tool -> 180 deg wrap
            tool_diameter_mm=6.0,
            min_wall_thickness_mm=0.6,  # < 0.79 mm metal limit -> RED
            hole_diameter_mm=4.0,
            hole_depth_mm=24.0,  # L/D = 6.0 -> RED
        )
    )
    assert wrap_trap.passed is False
    violation_ids = {v.rule_id for v in wrap_trap.violations}
    warning_ids = {w.rule_id for w in wrap_trap.warnings}
    assert "DFM-WALL-001" in violation_ids
    assert "DFM-HOLE-LD-001" in violation_ids
    assert "DFM-CORNER-130" in warning_ids


def test_z3_tolerance_stack_and_unsat_conflict_explanation() -> None:
    ok = solve_tolerance_stack(
        contributors=[
            StackContributor(name="housing_pocket", nominal_mm=50.0, plus_tol_mm=0.05, minus_tol_mm=0.05, sign=1),
            StackContributor(name="shaft_collar", nominal_mm=20.0, plus_tol_mm=0.03, minus_tol_mm=0.03, sign=-1),
            StackContributor(name="spacer", nominal_mm=29.5, plus_tol_mm=0.05, minus_tol_mm=0.05, sign=-1),
        ],
        target_min_mm=0.20,
        target_max_mm=0.80,
    )
    assert ok.feasible is True
    assert ok.status == "PASS"
    assert ok.worst_case_min_mm == pytest.approx(0.37)
    assert ok.worst_case_max_mm == pytest.approx(0.63)

    bad = solve_tolerance_stack(
        contributors=[
            StackContributor(name="housing_pocket", nominal_mm=50.0, plus_tol_mm=0.10, minus_tol_mm=0.15, sign=1),
            StackContributor(name="bearing_width", nominal_mm=14.0, plus_tol_mm=0.12, minus_tol_mm=0.0, sign=-1),
            StackContributor(name="retainer_boss", nominal_mm=35.8, plus_tol_mm=0.10, minus_tol_mm=0.10, sign=-1),
        ],
        target_min_mm=0.05,
    )
    assert bad.feasible is False
    assert bad.status == "FAIL_MIN_CLEARANCE"
    assert bad.worst_case_min_mm < 0.05
    assert len(bad.unsat_conflicts) >= 1
    assert "Z3 unsat core" in bad.explanation


def test_calculation_receipt_includes_mandatory_pe_banner_and_sha256() -> None:
    receipt = generate_calculation_receipt(
        solver_name="iso286_fit_analyzer",
        inputs={"nominal_mm": 20.0, "hole_fit": "H7", "shaft_fit": "g6"},
        outputs={"nominal_mmc_um": 7.0, "nominal_lmc_um": 41.0},
        passed=True,
    )
    assert receipt.banner == PE_DISCLAIMER_BANNER
    assert receipt.banner == "Decision Support Only — Requires Licensed PE Verification"
    assert len(receipt.sha256) == 64
    serialized = json.loads(receipt.model_dump_json())
    assert serialized["banner"] == PE_DISCLAIMER_BANNER
