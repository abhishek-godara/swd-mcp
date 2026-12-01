"""Layer 2: Deterministic engineering solvers, unit math, and standards tables."""

from sw_cad_ai.solvers.engine import (
    StackFeasibilityResult,
    check_linear_stack_feasibility,
    get_unit_registry,
    query_iso273_clearance,
)

__all__ = [
    "StackFeasibilityResult",
    "check_linear_stack_feasibility",
    "get_unit_registry",
    "query_iso273_clearance",
]
