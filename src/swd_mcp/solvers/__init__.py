"""Layer 2: Deterministic engineering solvers, standards, fits, DFM, and receipts."""

from swd_mcp.solvers.dfm import CncDfmInput, CncDfmResult, DfmFinding, check_cnc_dfm
from swd_mcp.solvers.engine import (
    MultiStackFeasibilityResult,
    StackContributor,
    StackFeasibilityResult,
    check_linear_stack_feasibility,
    get_unit_registry,
    solve_tolerance_stack,
)
from swd_mcp.solvers.fits import CoatingSpec, Iso286FitResult, analyze_iso286_fit
from swd_mcp.solvers.receipts import (
    PE_DISCLAIMER_BANNER,
    CalculationReceipt,
    generate_calculation_receipt,
)
from swd_mcp.solvers.standards import (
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
