"""Layers 4 & 5: Multi-tier B-Rep, assembly, and DFM audit models and STEP auditor."""

from sw_cad_ai.auditor.fixtures import (
    build_clean_assembly_step,
    build_flawed_assembly_step,
)
from sw_cad_ai.auditor.models import (
    AuditFinding,
    AuditReport,
    Severity,
    run_basic_intent_audit,
)
from sw_cad_ai.auditor.step_auditor import audit_step_file

__all__ = [
    "AuditFinding",
    "AuditReport",
    "Severity",
    "audit_step_file",
    "build_clean_assembly_step",
    "build_flawed_assembly_step",
    "run_basic_intent_audit",
]
