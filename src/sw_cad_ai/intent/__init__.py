"""Layer 1: Proactive intent elicitation, Suh coupling, and DesignIntentIR schemas."""

from sw_cad_ai.intent.clarifier import ClarifierEngine, ClarifyingQuestion
from sw_cad_ai.intent.models import (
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
