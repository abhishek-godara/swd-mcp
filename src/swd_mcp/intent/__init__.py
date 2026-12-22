"""Layer 1: Proactive intent elicitation, Suh coupling, and DesignIntentIR schemas."""

from swd_mcp.intent.clarifier import ClarifierEngine, ClarifyingQuestion
from swd_mcp.intent.models import (
    DesignIntentIR,
    EarsRequirement,
    ParameterProvenance,
    RequirementKind,
    SpecParameter,
    SpecPoisoningError,
    SuhCouplingKind,
    SuhCouplingReport,
    SuhDependency,
    analyze_suh_coupling,
)

__all__ = [
    "ClarifierEngine",
    "ClarifyingQuestion",
    "DesignIntentIR",
    "EarsRequirement",
    "ParameterProvenance",
    "RequirementKind",
    "SpecParameter",
    "SpecPoisoningError",
    "SuhCouplingKind",
    "SuhCouplingReport",
    "SuhDependency",
    "analyze_suh_coupling",
]
