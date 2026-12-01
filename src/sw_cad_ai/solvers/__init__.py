"""Layer 2: Deterministic engineering solvers, standards, fits, DFM, and receipts."""

from sw_cad_ai.solvers.dfm import CncDfmInput, CncDfmResult, DfmFinding, check_cnc_dfm
from sw_cad_ai.solvers.engine import (
    MultiStackFeasibilityResult,
    StackContributor,
    StackFeasibilityResult,
    check_linear_stack_feasibility,
    get_unit_registry,
    solve_tolerance_stack,
)
from sw_cad_ai.solvers.fits import CoatingSpec, Iso286FitResult, analyze_iso286_fit
from sw_cad_ai.solvers.receipts import (
    PE_DISCLAIMER_BANNER,
    CalculationReceipt,
    generate_calculation_receipt,
)
from sw_cad_ai.solvers.standards import (
    AlloySpec,
    StandardsStore,
    query_iso273_clearance,
)

__all__ = [
    "AlloySpec",
    "CalculationReceipt",
    "CncDfmInput",
    "CncDfmResult",
    "CoatingSpec",
    "DfmFinding",
    "Iso286FitResult",
    "MultiStackFeasibilityResult",
    "PE_DISCLAIMER_BANNER",
    "StackContributor",
    "StackFeasibilityResult",
    "StandardsStore",
    "analyze_iso286_fit",
    "check_cnc_dfm",
    "check_linear_stack_feasibility",
    "generate_calculation_receipt",
    "get_unit_registry",
    "query_iso273_clearance",
    "solve_tolerance_stack",
]
