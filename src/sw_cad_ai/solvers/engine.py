"""Unit-safe engineering calculations and Z3 QF_NRA tolerance stack solvers."""

from functools import lru_cache
from typing import Literal

import pint
import z3
from pydantic import BaseModel, Field

from sw_cad_ai.solvers.standards import query_iso273_clearance


class StackFeasibilityResult(BaseModel):
    """Result of a single-gap Z3 QF_NRA worst-case tolerance stack check."""

    feasible: bool
    worst_case_min_clearance_mm: float
    required_min_clearance_mm: float
    status: str


class StackContributor(BaseModel):
    """Single dimensional contributor in a 1D tolerance stack-up loop."""

    name: str = Field(..., min_length=1)
    nominal_mm: float
    plus_tol_mm: float = Field(default=0.0, ge=0.0)
    minus_tol_mm: float = Field(default=0.0, ge=0.0)
    sign: Literal[1, -1] = 1


class MultiStackFeasibilityResult(BaseModel):
    """Z3 worst-case tolerance stack-up result with unsat conflict explanation."""

    feasible: bool
    nominal_gap_mm: float
    worst_case_min_mm: float
    worst_case_max_mm: float
    target_min_mm: float
    target_max_mm: float | None = None
    status: str
    unsat_conflicts: list[str] = Field(default_factory=list)
    explanation: str


@lru_cache(maxsize=1)
def get_unit_registry() -> pint.UnitRegistry:
    """Return a shared Pint unit registry for engineering math."""
    return pint.UnitRegistry()


def check_linear_stack_feasibility(
    nominal_gap_mm: float,
    tolerance_plus_minus_mm: float,
    required_min_clearance_mm: float = 0.0,
) -> StackFeasibilityResult:
    """Verify via Z3 whether worst-case gap satisfies required minimum clearance."""
    if tolerance_plus_minus_mm < 0:
        raise ValueError("tolerance_plus_minus_mm must be non-negative")

    solver = z3.Solver()
    delta = z3.Real("delta")
    gap = z3.Real("gap")

    solver.add(delta >= -tolerance_plus_minus_mm)
    solver.add(delta <= tolerance_plus_minus_mm)
    solver.add(gap == nominal_gap_mm + delta)
    solver.add(gap < required_min_clearance_mm)

    violation_possible = solver.check() == z3.sat
    worst_case_min = nominal_gap_mm - tolerance_plus_minus_mm

    return StackFeasibilityResult(
        feasible=not violation_possible,
        worst_case_min_clearance_mm=round(worst_case_min, 6),
        required_min_clearance_mm=required_min_clearance_mm,
        status="PASS" if not violation_possible else "FAIL_WORST_CASE_INTERFERENCE",
    )


def _extract_worst_case_unsat_conflicts(
    contributors: list[StackContributor],
    target_min_mm: float,
    target_max_mm: float | None,
    check_upper: bool,
) -> tuple[list[str], str]:
    """Use Z3 unsat_core over pinned worst-case contributor bounds to explain conflicts."""
    core_solver = z3.Solver()
    core_solver.set(unsat_core=True)

    dim_vars: list[z3.ArithRef] = []
    for c in contributors:
        v = z3.Real(f"dim_{c.name}")
        dim_vars.append(v)
        if check_upper:
            extreme = c.nominal_mm + c.plus_tol_mm if c.sign == 1 else c.nominal_mm - c.minus_tol_mm
            tag = f"{c.name}_max_bound"
        else:
            extreme = c.nominal_mm - c.minus_tol_mm if c.sign == 1 else c.nominal_mm + c.plus_tol_mm
            tag = f"{c.name}_min_bound"
        core_solver.assert_and_track(v == extreme, tag)

    gap_expr = z3.Sum([c.sign * v for c, v in zip(contributors, dim_vars, strict=True)])
    gap = z3.Real("gap")
    core_solver.assert_and_track(gap == gap_expr, "loop_closure")

    if check_upper and target_max_mm is not None:
        core_solver.assert_and_track(gap <= target_max_mm, f"target_max<={target_max_mm}")
    else:
        core_solver.assert_and_track(gap >= target_min_mm, f"target_min>={target_min_mm}")

    res = core_solver.check()
    if res == z3.unsat:
        core_names = sorted(str(item) for item in core_solver.unsat_core())
        contributor_tags = [
            f"{c.name} (nom={c.nominal_mm}, +{c.plus_tol_mm}/-{c.minus_tol_mm}, sign={c.sign:+d})"
            for c in contributors
            if any(name.startswith(f"{c.name}_") for name in core_names)
        ]
        bound_desc = (
            f"upper bound <= {target_max_mm} mm"
            if check_upper and target_max_mm is not None
            else f"lower bound >= {target_min_mm} mm"
        )
        explanation = (
            f"Z3 unsat core proves worst-case stack violates {bound_desc}; "
            f"conflicting core assertions: {', '.join(core_names)}."
        )
        return contributor_tags or core_names, explanation

    return [], "Worst-case violation confirmed by Z3 solver."


def solve_tolerance_stack(
    contributors: list[StackContributor],
    target_min_mm: float = 0.0,
    target_max_mm: float | None = None,
) -> MultiStackFeasibilityResult:
    """Solve 1D worst-case tolerance stack feasibility via Z3 with unsat conflict explanation."""
    if not contributors:
        raise ValueError("contributors must not be empty")
    if target_max_mm is not None and target_max_mm < target_min_mm:
        raise ValueError("target_max_mm must be >= target_min_mm")

    nominal_gap = sum(c.sign * c.nominal_mm for c in contributors)
    wc_min = sum(
        c.sign * (c.nominal_mm - c.minus_tol_mm if c.sign == 1 else c.nominal_mm + c.plus_tol_mm)
        for c in contributors
    )
    wc_max = sum(
        c.sign * (c.nominal_mm + c.plus_tol_mm if c.sign == 1 else c.nominal_mm - c.minus_tol_mm)
        for c in contributors
    )

    # Check lower-bound violation existence
    low_solver = z3.Solver()
    low_vars = [z3.Real(f"x_{c.name}") for c in contributors]
    for c, var in zip(contributors, low_vars, strict=True):
        low_solver.add(var >= c.nominal_mm - c.minus_tol_mm)
        low_solver.add(var <= c.nominal_mm + c.plus_tol_mm)
    low_gap = z3.Sum([c.sign * v for c, v in zip(contributors, low_vars, strict=True)])
    low_solver.add(low_gap < target_min_mm)
    violates_min = low_solver.check() == z3.sat

    violates_max = False
    if target_max_mm is not None:
        high_solver = z3.Solver()
        high_vars = [z3.Real(f"y_{c.name}") for c in contributors]
        for c, var in zip(contributors, high_vars, strict=True):
            high_solver.add(var >= c.nominal_mm - c.minus_tol_mm)
            high_solver.add(var <= c.nominal_mm + c.plus_tol_mm)
        high_gap = z3.Sum([c.sign * v for c, v in zip(contributors, high_vars, strict=True)])
        high_solver.add(high_gap > target_max_mm)
        violates_max = high_solver.check() == z3.sat

    if not violates_min and not violates_max:
        return MultiStackFeasibilityResult(
            feasible=True,
            nominal_gap_mm=round(nominal_gap, 6),
            worst_case_min_mm=round(wc_min, 6),
            worst_case_max_mm=round(wc_max, 6),
            target_min_mm=target_min_mm,
            target_max_mm=target_max_mm,
            status="PASS",
            unsat_conflicts=[],
            explanation=(
                f"Worst-case stack [{wc_min:.4f}, {wc_max:.4f}] mm stays within "
                f"target bounds [{target_min_mm:.4f}, "
                f"{f'{target_max_mm:.4f}' if target_max_mm is not None else '+inf'}] mm."
            ),
        )

    conflicts: list[str] = []
    explanations: list[str] = []
    if violates_min:
        c_min, exp_min = _extract_worst_case_unsat_conflicts(
            contributors, target_min_mm, target_max_mm, check_upper=False
        )
        conflicts.extend(c_min)
        explanations.append(exp_min)
    if violates_max:
        c_max, exp_max = _extract_worst_case_unsat_conflicts(
            contributors, target_min_mm, target_max_mm, check_upper=True
        )
        conflicts.extend(c_max)
        explanations.append(exp_max)

    status = (
        "FAIL_MIN_AND_MAX_VIOLATION"
        if (violates_min and violates_max)
        else ("FAIL_MIN_CLEARANCE" if violates_min else "FAIL_MAX_GAP")
    )

    return MultiStackFeasibilityResult(
        feasible=False,
        nominal_gap_mm=round(nominal_gap, 6),
        worst_case_min_mm=round(wc_min, 6),
        worst_case_max_mm=round(wc_max, 6),
        target_min_mm=target_min_mm,
        target_max_mm=target_max_mm,
        status=status,
        unsat_conflicts=list(dict.fromkeys(conflicts)),
        explanation=" ".join(explanations),
    )


__all__ = [
    "MultiStackFeasibilityResult",
    "StackContributor",
    "StackFeasibilityResult",
    "check_linear_stack_feasibility",
    "get_unit_registry",
    "query_iso273_clearance",
    "solve_tolerance_stack",
]
