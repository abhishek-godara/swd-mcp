"""Smoke tests verifying the solidworks-mcp package scaffold."""

from sw_cad_ai import __version__, advisor, assembly, auditor, bridge, intent, knowledge, mcp_server, solvers
from sw_cad_ai.auditor import Severity, run_basic_intent_audit
from sw_cad_ai.bridge import ExecutionBackend, HeadlessBridge
from sw_cad_ai.intent import DesignIntentIR, EarsRequirement, RequirementKind
from sw_cad_ai.mcp_server import create_server
from sw_cad_ai.solvers import (
    check_linear_stack_feasibility,
    get_unit_registry,
    query_iso273_clearance,
)


def test_package_imports_and_version() -> None:
    assert __version__ == "0.5.0"
    assert all(m is not None for m in (advisor, assembly, intent, knowledge, solvers, auditor, bridge, mcp_server))


def test_intent_confirmation_guardrail_and_audit() -> None:
    draft = DesignIntentIR(
        part_name="bearing_housing",
        requirements=[
            EarsRequirement(
                id="REQ-1",
                kind=RequirementKind.DEMAND,
                statement="The housing shall locate a 608 bearing with an H7 bore.",
                confirmed=False,
            )
        ],
    )
    assert not draft.is_ready_for_generation()
    blocked_report = run_basic_intent_audit(draft)
    assert not blocked_report.passed
    assert blocked_report.findings[0].severity == Severity.RED

    confirmed = draft.model_copy(
        update={"requirements": [draft.requirements[0].model_copy(update={"confirmed": True})]}
    )
    assert confirmed.is_ready_for_generation()
    ok_report = run_basic_intent_audit(confirmed)
    assert ok_report.passed
    assert ok_report.findings[0].severity == Severity.GREEN


def test_solvers_pint_z3_and_duckdb() -> None:
    ureg = get_unit_registry()
    length = (25.4 * ureg.millimeter).to(ureg.inch)
    assert abs(length.magnitude - 1.0) < 1e-6

    pass_stack = check_linear_stack_feasibility(
        nominal_gap_mm=1.0,
        tolerance_plus_minus_mm=0.25,
        required_min_clearance_mm=0.5,
    )
    assert pass_stack.feasible is True
    assert pass_stack.status == "PASS"

    fail_stack = check_linear_stack_feasibility(
        nominal_gap_mm=0.4,
        tolerance_plus_minus_mm=0.25,
        required_min_clearance_mm=0.2,
    )
    assert fail_stack.feasible is False
    assert fail_stack.status == "FAIL_WORST_CASE_INTERFERENCE"

    assert query_iso273_clearance(6.0, series="medium") == 6.6
    assert query_iso273_clearance(99.0) is None


def test_bridge_and_mcp_server_scaffold() -> None:
    hb = HeadlessBridge()
    assert hb.backend == ExecutionBackend.HEADLESS
    kernels = hb.available_kernels()
    assert set(kernels.keys()) == {"build123d", "quiddity", "trimesh", "isofits"}

    server = create_server()
    assert server.name == "solidworks-mcp"
