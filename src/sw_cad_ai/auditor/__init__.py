"""Layers 4 & 5: Multi-tier B-Rep, assembly, and DFM audit models and gates."""

from sw_cad_ai.auditor.models import (
    AuditFinding,
    AuditReport,
    Severity,
    run_basic_intent_audit,
)

__all__ = [
    "AuditFinding",
    "AuditReport",
    "Severity",
    "run_basic_intent_audit",
]
