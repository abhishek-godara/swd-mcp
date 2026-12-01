"""Layers 4 & 5: Multi-tier B-Rep, assembly, and DFM audit models and STEP auditor."""

from sw_cad_ai.auditor.fixtures import (
    build_clean_assembly_step,
    build_flawed_assembly_step,
)
from sw_cad_ai.auditor.kinematics import (
    AssemblyBody,
    AssemblyMate,
    KinematicsReport,
    MateResidualInfo,
    MateType,
    UnrestrainedDof,
    analyze_assembly_kinematics,
)
from sw_cad_ai.auditor.models import (
    AuditFinding,
    AuditReport,
    Severity,
    run_basic_intent_audit,
)
from sw_cad_ai.auditor.step_auditor import audit_step_file
from sw_cad_ai.auditor.tool_access import (
    FastenerAccessResult,
    FastenerAccessSpec,
    StageObstructionDetail,
    ToolAccessReport,
    audit_wrench_access,
)

__all__ = [
    "AssemblyBody",
    "AssemblyMate",
    "AuditFinding",
    "AuditReport",
    "FastenerAccessResult",
    "FastenerAccessSpec",
    "KinematicsReport",
    "MateResidualInfo",
    "MateType",
    "Severity",
    "StageObstructionDetail",
    "ToolAccessReport",
    "UnrestrainedDof",
    "analyze_assembly_kinematics",
    "audit_step_file",
    "audit_wrench_access",
    "build_clean_assembly_step",
    "build_flawed_assembly_step",
    "run_basic_intent_audit",
]
