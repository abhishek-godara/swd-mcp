"""Pydantic schemas for EARS requirements, DesignIntentIR, and Suh FR-DP coupling."""

from collections import defaultdict, deque
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class SpecPoisoningError(RuntimeError):
    """Raised when unconfirmed critical specs or DEMANDs are passed toward CAD."""

    def __init__(self, message: str, unconfirmed_items: list[str] | None = None) -> None:
        super().__init__(message)
        self.unconfirmed_items = unconfirmed_items or []


class RequirementKind(StrEnum):
    """Pahl & Beitz requirement priority classification."""

    DEMAND = "DEMAND"
    WISH = "WISH"


class ParameterProvenance(StrEnum):
    """Source tracking for engineering parameters in the digital thread."""

    USER = "user"
    ASSUMED_DEFAULT = "assumed_default"
    HANDBOOK_ISO = "handbook_iso"
    SOLVER_DERIVED = "solver_derived"
    UNVERIFIED = "unverified"


class SpecParameter(BaseModel):
    """Typed engineering parameter carrying confirmation status and provenance."""

    value: float | int | str | bool
    unit: str | None = None
    confirmed: bool = False
    provenance: ParameterProvenance = ParameterProvenance.UNVERIFIED
    critical: bool = True
    rationale: str | None = None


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
    ears_pattern: Literal[
        "ubiquitous",
        "event_driven",
        "state_driven",
        "optional_feature",
        "unwanted_behavior",
    ] = "ubiquitous"


class SuhCouplingKind(StrEnum):
    """Suh Axiomatic Design Independence Axiom classifications."""

    UNCOUPLED = "UNCOUPLED"
    DECOUPLED = "DECOUPLED"
    COUPLED = "COUPLED"


class SuhDependency(BaseModel):
    """Maps a Functional Requirement (FR) to the Design Parameters (DPs) affecting it."""

    fr_id: str = Field(..., min_length=1)
    dp_ids: list[str] = Field(..., min_length=1)


class SuhCouplingReport(BaseModel):
    """Result of evaluating the Suh FR-DP Design Matrix [A]."""

    coupling_kind: SuhCouplingKind
    fr_order: list[str] = Field(default_factory=list)
    dp_order: list[str] = Field(default_factory=list)
    coupled_cycles: list[list[str]] = Field(default_factory=list)
    design_matrix: list[list[int]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def analyze_suh_coupling(dependencies: list[SuhDependency]) -> SuhCouplingReport:
    """Evaluate Suh's Independence Axiom ({FR} = [A]{DP}) on FR->DP dependencies.

    - UNCOUPLED: every FR depends on exactly one unique DP (diagonalizable [A]).
    - DECOUPLED: a topological ordering of FRs/DPs exists such that [A] is lower-triangular.
    - COUPLED: cyclic/shared DP dependencies violate the Independence Axiom.
    """
    if not dependencies:
        return SuhCouplingReport(coupling_kind=SuhCouplingKind.UNCOUPLED)

    fr_list = [dep.fr_id for dep in dependencies]
    all_dps: list[str] = []
    seen_dps: set[str] = set()
    for dep in dependencies:
        for dp in dep.dp_ids:
            if dp not in seen_dps:
                seen_dps.add(dp)
                all_dps.append(dp)

    dp_index = {dp: idx for idx, dp in enumerate(all_dps)}
    matrix = [[0] * len(all_dps) for _ in fr_list]
    for r_idx, dep in enumerate(dependencies):
        for dp in dep.dp_ids:
            matrix[r_idx][dp_index[dp]] = 1

    # Attempt triangular elimination (peel FRs that depend on <= 1 remaining DP)
    remaining_frs = {dep.fr_id: set(dep.dp_ids) for dep in dependencies}
    assigned_dps: set[str] = set()
    fr_order: list[str] = []
    dp_order: list[str] = []

    is_uncoupled = all(len(set(dep.dp_ids)) == 1 for dep in dependencies) and (
        len({dep.dp_ids[0] for dep in dependencies}) == len(dependencies)
    )
    if is_uncoupled:
        return SuhCouplingReport(
            coupling_kind=SuhCouplingKind.UNCOUPLED,
            fr_order=fr_list,
            dp_order=[dep.dp_ids[0] for dep in dependencies],
            design_matrix=matrix,
        )

    while remaining_frs:
        progressed = False
        for fr_id in list(remaining_frs.keys()):
            unassigned = remaining_frs[fr_id] - assigned_dps
            if len(unassigned) <= 1:
                fr_order.append(fr_id)
                for dp in sorted(unassigned):
                    assigned_dps.add(dp)
                    dp_order.append(dp)
                del remaining_frs[fr_id]
                progressed = True
        if not progressed:
            break

    if not remaining_frs:
        return SuhCouplingReport(
            coupling_kind=SuhCouplingKind.DECOUPLED,
            fr_order=fr_order,
            dp_order=dp_order,
            design_matrix=matrix,
            warnings=[
                "Decoupled (lower-triangular) design: lock DPs in dp_order before downstream FRs."
            ],
        )

    # Identify coupled subset (connected components over shared DPs)
    adj: dict[str, set[str]] = defaultdict(set)
    rem_items = list(remaining_frs.items())
    for i, (fr_a, dps_a) in enumerate(rem_items):
        for fr_b, dps_b in rem_items[i + 1 :]:
            if dps_a & dps_b:
                adj[fr_a].add(fr_b)
                adj[fr_b].add(fr_a)

    visited: set[str] = set()
    cycles: list[list[str]] = []
    for fr_id in remaining_frs:
        if fr_id in visited:
            continue
        comp: list[str] = []
        q = deque([fr_id])
        visited.add(fr_id)
        while q:
            cur = q.popleft()
            comp.append(cur)
            for nxt in sorted(adj[cur]):
                if nxt not in visited:
                    visited.add(nxt)
                    q.append(nxt)
        cycles.append(sorted(comp))

    return SuhCouplingReport(
        coupling_kind=SuhCouplingKind.COUPLED,
        fr_order=fr_order + list(remaining_frs.keys()),
        dp_order=dp_order + [dp for dp in all_dps if dp not in assigned_dps],
        coupled_cycles=cycles,
        design_matrix=matrix,
        warnings=[
            f"Suh Independence Axiom violated: coupled FR group {cycle} shares DPs; "
            "split features or introduce dedicated DPs before CAD modeling."
            for cycle in cycles
        ],
    )


class DesignIntentIR(BaseModel):
    """Intermediate representation emitted by Layer 1 prior to CAD generation."""

    part_name: str = Field(..., min_length=1)
    material: str = Field(default="6061-T6")
    material_confirmed: bool = Field(default=False)
    target_process: str = Field(default="cnc_3axis")
    process_confirmed: bool = Field(default=False)
    requirements: list[EarsRequirement] = Field(default_factory=list)
    parameters: dict[str, SpecParameter] = Field(default_factory=dict)
    suh_dependencies: list[SuhDependency] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _coerce_raw_parameters(cls, data: Any) -> Any:
        """Allow raw scalar parameter dicts while tagging them unconfirmed."""
        if not isinstance(data, dict):
            return data
        raw_params = data.get("parameters")
        if isinstance(raw_params, dict):
            normalized: dict[str, Any] = {}
            for key, val in raw_params.items():
                if isinstance(val, (SpecParameter, dict)):
                    normalized[key] = val
                else:
                    normalized[key] = SpecParameter(
                        value=val,
                        confirmed=False,
                        provenance=ParameterProvenance.UNVERIFIED,
                        critical=True,
                    )
            data = {**data, "parameters": normalized}
        return data

    def unconfirmed_demands(self) -> list[EarsRequirement]:
        """Return all DEMAND requirements that have not been confirmed."""
        return [
            req
            for req in self.requirements
            if req.kind == RequirementKind.DEMAND and not req.confirmed
        ]

    def unconfirmed_critical_parameters(self) -> list[str]:
        """Return names of critical parameters whose confirmed flag is False."""
        return [
            name
            for name, param in self.parameters.items()
            if param.critical and not param.confirmed
        ]

    def check_suh_coupling(self) -> SuhCouplingReport:
        """Evaluate Suh's Independence Axiom over declared FR-DP dependencies."""
        return analyze_suh_coupling(self.suh_dependencies)

    def is_ready_for_generation(self) -> bool:
        """Guardrail: disallow downstream CAD generation until critical specs are confirmed."""
        return (
            len(self.unconfirmed_demands()) == 0
            and len(self.unconfirmed_critical_parameters()) == 0
        )

    def assert_ready_for_cad(self) -> None:
        """Raise SpecPoisoningError if any unconfirmed DEMAND or critical spec exists."""
        unconfirmed_items: list[str] = []
        for req in self.unconfirmed_demands():
            unconfirmed_items.append(f"requirement:{req.id}")
        for param_name in self.unconfirmed_critical_parameters():
            unconfirmed_items.append(f"parameter:{param_name}")

        if unconfirmed_items:
            raise SpecPoisoningError(
                "Blocked CAD generation due to unconfirmed critical specifications: "
                + ", ".join(unconfirmed_items),
                unconfirmed_items=unconfirmed_items,
            )
