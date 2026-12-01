"""Structured Red/Yellow/Green audit report schemas and baseline gate checks."""

from enum import StrEnum

from pydantic import BaseModel, Field

from sw_cad_ai.intent.models import DesignIntentIR


class Severity(StrEnum):
    """Audit severity levels mapped to the 3D Red/Yellow/Green overlay."""

    RED = "RED"
    YELLOW = "YELLOW"
    GREEN = "GREEN"


class AuditFinding(BaseModel):
    """Single deterministic or geometric audit finding."""

    rule_id: str
    severity: Severity
    tier: str = Field(default="Tier-A")
    message: str
    face_ref: str | None = None
    remediation: str | None = None


class AuditReport(BaseModel):
    """Aggregated audit report for a design intent, STEP file, or SolidWorks model."""

    target: str
    findings: list[AuditFinding] = Field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Return True when no RED critical violations are present."""
        return not any(f.severity == Severity.RED for f in self.findings)


def run_basic_intent_audit(intent: DesignIntentIR) -> AuditReport:
    """Run baseline Layer 1 -> Layer 4 gate checks on a DesignIntentIR."""
    findings: list[AuditFinding] = []
    unconfirmed = intent.unconfirmed_demands()
    if unconfirmed:
        ids = ", ".join(req.id for req in unconfirmed)
        findings.append(
            AuditFinding(
                rule_id="INTENT-001",
                severity=Severity.RED,
                tier="Tier-A",
                message=f"Unconfirmed DEMAND requirements block CAD generation: {ids}",
                remediation="Confirm all DEMAND requirements with the user before proceeding.",
            )
        )
    else:
        findings.append(
            AuditFinding(
                rule_id="INTENT-001",
                severity=Severity.GREEN,
                tier="Tier-A",
                message="All DEMAND requirements are confirmed.",
            )
        )

    return AuditReport(target=intent.part_name, findings=findings)
