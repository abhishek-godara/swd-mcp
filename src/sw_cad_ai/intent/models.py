"""Pydantic schemas for EARS requirements and DesignIntentIR."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class RequirementKind(StrEnum):
    """Pahl & Beitz requirement priority classification."""

    DEMAND = "DEMAND"
    WISH = "WISH"


class EarsRequirement(BaseModel):
    """Structured EARS requirement linked to engineering rationale."""

    id: str = Field(..., min_length=1, description="Unique requirement identifier")
    kind: RequirementKind = RequirementKind.DEMAND
    statement: str = Field(..., min_length=1, description="EARS-formatted requirement text")
    confirmed: bool = Field(
        default=False,
        description="Whether the user explicitly confirmed this requirement",
    )
    rationale: str | None = Field(
        default=None,
        description="Optional DRed design rationale or calculation justification",
    )


class DesignIntentIR(BaseModel):
    """Intermediate representation emitted by Layer 1 prior to CAD generation."""

    part_name: str = Field(..., min_length=1)
    material: str = Field(default="6061-T6")
    target_process: str = Field(default="cnc_3axis")
    requirements: list[EarsRequirement] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)

    def unconfirmed_demands(self) -> list[EarsRequirement]:
        """Return all DEMAND requirements that have not been confirmed."""
        return [
            req
            for req in self.requirements
            if req.kind == RequirementKind.DEMAND and not req.confirmed
        ]

    def is_ready_for_generation(self) -> bool:
        """Guardrail: disallow downstream CAD generation until all DEMANDs are confirmed."""
        return len(self.unconfirmed_demands()) == 0
