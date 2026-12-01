"""Unit-safe engineering calculations, DuckDB standards lookups, and Z3 proofs."""

from functools import lru_cache
from typing import Literal

import duckdb
import pint
import z3
from pydantic import BaseModel


class StackFeasibilityResult(BaseModel):
    """Result of a Z3 QF_NRA worst-case tolerance stack feasibility check."""

    feasible: bool
    worst_case_min_clearance_mm: float
    required_min_clearance_mm: float
    status: str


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
    # Check whether a violation (gap < required_min_clearance_mm) is possible
    solver.add(gap < required_min_clearance_mm)

    violation_possible = solver.check() == z3.sat
    worst_case_min = nominal_gap_mm - tolerance_plus_minus_mm

    return StackFeasibilityResult(
        feasible=not violation_possible,
        worst_case_min_clearance_mm=round(worst_case_min, 6),
        required_min_clearance_mm=required_min_clearance_mm,
        status="PASS" if not violation_possible else "FAIL_WORST_CASE_INTERFERENCE",
    )


def query_iso273_clearance(
    nominal_diameter_mm: float,
    series: Literal["fine", "medium", "coarse"] = "medium",
) -> float | None:
    """Look up standard ISO 273 metric clearance hole diameter in mm via DuckDB."""
    conn = duckdb.connect(database=":memory:")
    try:
        conn.execute(
            """
            CREATE TABLE iso273 (
                nominal_mm DOUBLE,
                fine_mm DOUBLE,
                medium_mm DOUBLE,
                coarse_mm DOUBLE
            );
            INSERT INTO iso273 VALUES
                (3.0, 3.2, 3.4, 3.6),
                (4.0, 4.3, 4.5, 4.8),
                (5.0, 5.3, 5.5, 5.8),
                (6.0, 6.4, 6.6, 7.0),
                (8.0, 8.4, 9.0, 10.0),
                (10.0, 10.5, 11.0, 12.0),
                (12.0, 13.0, 13.5, 14.5);
            """
        )
        col = f"{series}_mm"
        row = conn.execute(
            f"SELECT {col} FROM iso273 WHERE nominal_mm = ?",
            [nominal_diameter_mm],
        ).fetchone()
        return float(row[0]) if row is not None else None
    finally:
        conn.close()
