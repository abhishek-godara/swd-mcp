"""High-EVPI progressive clarifier engine grounded in Suh & Pahl/Beitz theory."""

from pydantic import BaseModel, Field

from sw_cad_ai.intent.models import (
    DesignIntentIR,
    ParameterProvenance,
    RequirementKind,
)


class ClarifyingQuestion(BaseModel):
    """Single prioritized clarifying question scored by Expected Value of Perfect Info."""

    slot: str
    tier: int = Field(..., ge=1, le=3)
    question: str
    evpi_score: float = Field(..., ge=0.0, le=1.0)
    blast_radius: float = Field(..., ge=0.0, le=1.0)
    recoverability: float = Field(..., ge=0.0, le=1.0)
    candidate_options: list[str] = Field(default_factory=list)
    rationale: str


_SLOT_METADATA: dict[str, tuple[int, float, float, str, list[str], str]] = {
    # slot -> (tier, blast_radius, recoverability, question, options, rationale)
    "target_process": (
        1,
        0.95,
        0.10,
        "Which primary manufacturing process is targeted (e.g., 3-axis CNC, 5-axis CNC, sheet metal, FDM)?",
        ["cnc_3axis", "cnc_5axis", "sheet_metal", "fdm_print"],
        "Process selection governs draft angles, internal corner radii, wall thickness, and datum architecture.",
    ),
    "material": (
        1,
        0.85,
        0.20,
        "Which engineering alloy or polymer is required (e.g., 6061-T6, 7075-T6, 304 SS, 4140 steel)?",
        ["6061-T6", "7075-T6", "304_SS", "4140_STEEL"],
        "Material governs yield margin, thin-wall clamp deflection, thermal expansion, and coating eligibility.",
    ),
    "coating": (
        2,
        0.78,
        0.25,
        "Will the part receive Type III Hardcoat Anodize or plating on tight-fit bores/shafts?",
        ["none", "type_iii_hardcoat_anodize_25um", "electroless_nickel"],
        "Type III hardcoat grows 50% outward (+25 um OD / -25 um ID), breaking H7/g6 fits without pre-tank offset.",
    ),
    "load_envelope": (
        1,
        0.90,
        0.15,
        "What are the peak applied forces/torques and required structural safety factor?",
        ["100 N / SF 2.0", "500 N / SF 2.0", "2000 N / SF 2.5"],
        "Peak load envelope drives wall thicknesses, fastener sizing, and bearing selection.",
    ),
    "mating_fit": (
        2,
        0.80,
        0.30,
        "Which ISO 286 fit class or mating fastener/bearing interface applies to critical bores/shafts?",
        ["H7/g6 sliding", "H7/h6 locating", "H7/p6 press", "ISO 273 medium M6"],
        "Fit class determines reaming/boring tolerances and downstream assembly interference.",
    ),
}


class ClarifierEngine:
    """Computes high-EVPI clarifying questions before allowing CAD execution."""

    @staticmethod
    def _evpi(uncertainty: float, blast_radius: float, recoverability: float) -> float:
        return round(uncertainty * blast_radius * (1.0 - recoverability), 4)

    def generate_questions(
        self,
        intent: DesignIntentIR,
        max_questions: int = 5,
    ) -> list[ClarifyingQuestion]:
        """Identify unconfirmed or missing high-blast-radius specs sorted by EVPI."""
        questions: list[ClarifyingQuestion] = []

        if not intent.process_confirmed:
            tier, blast, rec, prompt, opts, rat = _SLOT_METADATA["target_process"]
            questions.append(
                ClarifyingQuestion(
                    slot="target_process",
                    tier=tier,
                    question=prompt,
                    evpi_score=self._evpi(1.0, blast, rec),
                    blast_radius=blast,
                    recoverability=rec,
                    candidate_options=opts,
                    rationale=rat,
                )
            )

        if not intent.material_confirmed:
            tier, blast, rec, prompt, opts, rat = _SLOT_METADATA["material"]
            questions.append(
                ClarifyingQuestion(
                    slot="material",
                    tier=tier,
                    question=prompt,
                    evpi_score=self._evpi(0.95, blast, rec),
                    blast_radius=blast,
                    recoverability=rec,
                    candidate_options=opts,
                    rationale=rat,
                )
            )

        # Unconfirmed DEMAND requirements carry high downstream coupling
        for req in intent.unconfirmed_demands():
            blast = 0.90
            rec = 0.20
            questions.append(
                ClarifyingQuestion(
                    slot=f"requirement:{req.id}",
                    tier=1,
                    question=f"Confirm DEMAND {req.id}: '{req.statement}'?",
                    evpi_score=self._evpi(1.0, blast, rec),
                    blast_radius=blast,
                    recoverability=rec,
                    candidate_options=["confirm", "revise"],
                    rationale=req.rationale
                    or "Unconfirmed DEMAND requirements block downstream solver/CAD execution.",
                )
            )

        # Unconfirmed critical parameters (ordered with Suh DP priority boost if present)
        suh = intent.check_suh_coupling()
        dp_rank = {dp: idx for idx, dp in enumerate(suh.dp_order)}
        total_dps = max(len(suh.dp_order), 1)

        for name, param in intent.parameters.items():
            if param.confirmed:
                continue
            tier = 2 if param.critical else 3
            blast = 0.82 if param.critical else 0.40
            rec = 0.25 if param.critical else 0.70
            uncertainty = (
                0.65
                if param.provenance == ParameterProvenance.ASSUMED_DEFAULT
                else 0.95
            )
            # Slight EVPI boost for earlier Suh topological DPs so upstream DPs lock first
            rank_bonus = 0.0
            if name in dp_rank:
                rank_bonus = 0.05 * (1.0 - dp_rank[name] / total_dps)
            score = min(1.0, self._evpi(uncertainty, blast, rec) + rank_bonus)

            unit_txt = f" ({param.unit})" if param.unit else ""
            questions.append(
                ClarifyingQuestion(
                    slot=f"parameter:{name}",
                    tier=tier,
                    question=(
                        f"Confirm {'critical ' if param.critical else ''}parameter "
                        f"'{name}' = {param.value}{unit_txt} "
                        f"[provenance: {param.provenance}]?"
                    ),
                    evpi_score=round(score, 4),
                    blast_radius=blast,
                    recoverability=rec,
                    candidate_options=["confirm", "override"],
                    rationale=param.rationale
                    or "Unconfirmed parameter propagates uncertainty into Z3 and B-Rep generation.",
                )
            )

        # Process-specific Tier 2 follow-up if aluminum CNC part lacks coating confirmation
        if (
            "coating" not in intent.parameters
            and ("6061" in intent.material or "7075" in intent.material)
        ):
            tier, blast, rec, prompt, opts, rat = _SLOT_METADATA["coating"]
            questions.append(
                ClarifyingQuestion(
                    slot="coating",
                    tier=tier,
                    question=prompt,
                    evpi_score=self._evpi(0.85, blast, rec),
                    blast_radius=blast,
                    recoverability=rec,
                    candidate_options=opts,
                    rationale=rat,
                )
            )

        # WISH items only if room remains (low EVPI unless nothing critical missing)
        for req in intent.requirements:
            if req.kind == RequirementKind.WISH and not req.confirmed:
                questions.append(
                    ClarifyingQuestion(
                        slot=f"wish:{req.id}",
                        tier=3,
                        question=f"Optional trade-off WISH {req.id}: '{req.statement}'?",
                        evpi_score=self._evpi(0.5, 0.35, 0.65),
                        blast_radius=0.35,
                        recoverability=0.65,
                        candidate_options=["accept", "skip"],
                        rationale="WISH priority affects Pareto scoring rather than hard feasibility.",
                    )
                )

        questions.sort(key=lambda q: (-q.evpi_score, q.tier, q.slot))
        return questions[:max_questions]
