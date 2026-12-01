"""Structured Red/Yellow/Green audit report schemas and baseline gate checks."""

from enum import StrEnum
from typing import Any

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
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def passed(self) -> bool:
        """Return True when no RED critical violations are present."""
        return not any(f.severity == Severity.RED for f in self.findings)

    @property
    def red_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.RED)

    @property
    def yellow_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.YELLOW)

    @property
    def green_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.GREEN)

    def to_json(self, indent: int = 2) -> str:
        """Serialize the audit report as formatted JSON."""
        return self.model_dump_json(indent=indent)

    def to_markdown(self) -> str:
        """Render a human-readable Red/Yellow/Green Markdown audit report."""
        status_label = "PASS" if self.passed else "FAIL (RED violations present)"
        lines = [
            f"# Audit Report: `{self.target}`",
            "",
            f"- **Overall Status:** {status_label}",
            f"- **Summary:** {self.red_count} RED | {self.yellow_count} YELLOW | {self.green_count} GREEN",
            "",
            "| Severity | Rule ID | Tier | Message | Face / Ref | Remediation |",
            "|---|---|---|---|---|---|",
        ]
        for finding in self.findings:
            face = finding.face_ref or "-"
            rem = finding.remediation or "-"
            msg = finding.message.replace("|", "\\|")
            lines.append(
                f"| {finding.severity.value} | `{finding.rule_id}` | {finding.tier} | {msg} | {face} | {rem} |"
            )

        if self.metadata:
            lines.extend(["", "## Metadata", ""])
            for key, val in self.metadata.items():
                lines.append(f"- **{key}:** `{val}`")

        return "\n".join(lines)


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
