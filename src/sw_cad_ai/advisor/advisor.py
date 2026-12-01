"""Senior SolidWorks Mentor & Equation-Driven RAG Design Advisor."""

import ast
import json
import math
import operator
import re
from typing import Any, Literal
import urllib.error
import urllib.request

from pydantic import BaseModel, Field

from sw_cad_ai.knowledge.store import KnowledgeChunkHit, KnowledgeStore, resolve_gemini_api_key

MentorMode = Literal["engineering", "quick"]

_UNCERTAIN_PATTERNS = (
    "i don't know",
    "i dont know",
    "don't know",
    "dont know",
    "no idea",
    "not sure",
    "unsure",
    "idk",
    "no clue",
    "clueless",
    "whatever",
)

_DELEGATION_PATTERNS = (
    "you decide",
    "you pick",
    "pick for me",
    "choose for me",
    "use defaults",
    "your call",
    "just build",
    "go ahead",
    "up to you",
    "surprise me",
    "recommend one",
)

_SCALE_REGEXES = (
    re.compile(r"(?:scale|resize|size)\s*(?:by|to|at)?\s*(\d+(?:\.\d+)?)\s*x?\b", re.IGNORECASE),
    re.compile(r"\b(\d+(?:\.\d+)?)\s*x\s*(?:larger|bigger|smaller|scale)?\b", re.IGNORECASE),
)

_SAFE_BINOPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}

_SAFE_UNARYOPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_SAFE_FUNCS: dict[str, Any] = {
    "min": min,
    "max": max,
    "abs": abs,
    "round": round,
    "sqrt": math.sqrt,
}

_PROCESS_MIN_WALL_MM: dict[str, float] = {
    "cnc_3axis": 1.5,
    "cnc_5axis": 1.5,
    "fdm_print": 1.6,
    "sla_print": 1.2,
    "sls_print": 1.5,
    "sheet_metal": 1.2,
    "injection_molding": 1.5,
}


class SizeAnchor(BaseModel):
    """Relatable real-world size/scale anchor for guiding uncertain users."""

    label: str
    approx_envelope: str
    typical_use: str
    suggested_params: dict[str, float | str] = Field(default_factory=dict)


class ConceptReframing(BaseModel):
    """Plain-language explanation + loose anchors when a user is unsure."""

    topic: str
    plain_explanation: str
    loose_anchors: list[SizeAnchor] = Field(default_factory=list)
    default_if_delegated: str
    assumed_parameters: dict[str, Any] = Field(default_factory=dict)


class DesignQuestion(BaseModel):
    """High-leverage mentor question phrased simply with relatable options."""

    slot: str
    question: str
    why_it_matters: str
    anchors: list[SizeAnchor] = Field(default_factory=list)


class GlobalVariableSpec(BaseModel):
    """Single SolidWorks Global Variable and optional driven equation."""

    name: str
    value: float
    unit: str = "mm"
    equation: str | None = None
    provenance: Literal["user", "assumed_default", "handbook_iso", "equation_derived"] = "assumed_default"
    description: str = ""


class BuildFeatureStep(BaseModel):
    """Datum-first SolidWorks modeling step tied to Global Variables."""

    step_number: int
    feature_name: str
    solidworks_feature_type: str
    datum_reference: str
    driven_by_variables: list[str] = Field(default_factory=list)
    instructions: str


class EquationDrivenBlueprint(BaseModel):
    """Complete Equation-Driven SolidWorks Build Blueprint."""

    design_name: str
    archetype: str
    mode: MentorMode
    target_process: str
    material: str
    scale_factor: float = 1.0
    global_variables: list[GlobalVariableSpec] = Field(default_factory=list)
    solidworks_equations_text: str
    feature_tree_steps: list[BuildFeatureStep] = Field(default_factory=list)
    assumptions_log: list[str] = Field(default_factory=list)
    dfm_notes: list[str] = Field(default_factory=list)
    verification_checklist: list[str] = Field(default_factory=list)
    rag_citations: list[dict[str, Any]] = Field(default_factory=list)
    mentor_summary: str = ""
    synthesis_source: Literal["gemini_flash", "deterministic_rag"] = "deterministic_rag"


class ConsultGuideResponse(BaseModel):
    """Mentor response from consult_design_guide with reframing & RAG grounding."""

    topic: str
    mode: MentorMode
    archetype: str
    user_uncertain: bool
    delegated_to_mentor: bool
    ready_to_finalize: bool
    mentor_guidance: str
    reframings: list[ConceptReframing] = Field(default_factory=list)
    clarifying_questions: list[DesignQuestion] = Field(default_factory=list)
    suggested_defaults: dict[str, Any] = Field(default_factory=dict)
    rag_citations: list[dict[str, Any]] = Field(default_factory=list)
    mentor_summary: str = ""
    synthesis_source: Literal["gemini_flash", "deterministic_rag"] = "deterministic_rag"


class EquationAdjustmentReport(BaseModel):
    """Result of scaling or tweaking equations on an existing blueprint."""

    blueprint: EquationDrivenBlueprint
    applied_instruction: str
    changed_variables: dict[str, dict[str, float]] = Field(default_factory=dict)
    snapped_standard_notes: list[str] = Field(default_factory=list)
    dfm_warnings: list[str] = Field(default_factory=list)
    rebuild_required: bool = True
    rebuild_summary: str


def _classify_archetype(text: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ("motor", "stator", "rotor", "bldc", "dc motor", "stepper", "actuator")):
        return "dc_motor"
    if any(k in lower for k in ("enclosure", "housing", "box", "case", "pcb", "chassis")):
        return "enclosure"
    if any(k in lower for k in ("bracket", "mount", "flange", "plate", "clamp", "gusset")):
        return "bracket"
    if any(k in lower for k in ("shaft", "bearing", "pulley", "gear", "spindle", "hub")):
        return "shaft_bearing"
    return "general_mechanism"


def _detect_uncertainty_and_delegation(text: str) -> tuple[bool, bool]:
    lower = text.lower()
    uncertain = any(pat in lower for pat in _UNCERTAIN_PATTERNS)
    delegated = any(pat in lower for pat in _DELEGATION_PATTERNS)
    return uncertain, delegated


def _anchors_for_archetype(archetype: str) -> list[SizeAnchor]:
    if archetype == "dc_motor":
        return [
            SizeAnchor(
                label="Drone / Micro Robotics (~25 mm)",
                approx_envelope="~25 mm OD x 30 mm long, 3 mm shaft",
                typical_use="FPV drones, camera gimbals, light robotic fingers",
                suggested_params={"OD_Stator": 25.0, "L_Body": 30.0, "D_Shaft": 3.0, "Fastener_Nominal": 3.0},
            ),
            SizeAnchor(
                label="Handheld / Medium Robotics (~45 mm)",
                approx_envelope="~45 mm OD x 62 mm long, 6 mm shaft",
                typical_use="Cordless drills, rover wheel drives, NEMA-17/540 class actuators",
                suggested_params={"OD_Stator": 45.0, "L_Body": 62.0, "D_Shaft": 6.0, "Fastener_Nominal": 4.0},
            ),
            SizeAnchor(
                label="Industrial / High-Torque (~100 mm+)",
                approx_envelope="~100 mm OD x 135 mm long, 14 mm shaft",
                typical_use="E-bikes, spindles, conveyor drives, heavy automation",
                suggested_params={"OD_Stator": 100.0, "L_Body": 135.0, "D_Shaft": 14.0, "Fastener_Nominal": 6.0},
            ),
        ]
    if archetype == "enclosure":
        return [
            SizeAnchor(
                label="Pocket / Sensor Pod (~55 mm)",
                approx_envelope="~55 x 38 x 22 mm",
                typical_use="Wearables, IoT environmental nodes, small breakout PCBs",
                suggested_params={"Width_Outer": 55.0, "Depth_Outer": 38.0, "Height_Outer": 22.0, "Fastener_Nominal": 3.0},
            ),
            SizeAnchor(
                label="Bench / Controller Box (~120 mm)",
                approx_envelope="~120 x 85 x 48 mm",
                typical_use="Raspberry Pi / motor driver / bench power electronics",
                suggested_params={"Width_Outer": 120.0, "Depth_Outer": 85.0, "Height_Outer": 48.0, "Fastener_Nominal": 4.0},
            ),
            SizeAnchor(
                label="Industrial Control Box (~240 mm)",
                approx_envelope="~240 x 170 x 90 mm",
                typical_use="DIN-rail PLCs, multi-axis drivers, outdoor junction boxes",
                suggested_params={"Width_Outer": 240.0, "Depth_Outer": 170.0, "Height_Outer": 90.0, "Fastener_Nominal": 6.0},
            ),
        ]
    if archetype == "bracket":
        return [
            SizeAnchor(
                label="Light Sensor / Camera (~50 mm)",
                approx_envelope="~50 x 35 mm footprint, 4 mm plate, M4 bolts",
                typical_use="Optical sensors, limit switches, lightweight cameras",
                suggested_params={"Span_X": 50.0, "Width_Y": 35.0, "T_Plate": 4.0, "Fastener_Nominal": 4.0},
            ),
            SizeAnchor(
                label="General Mechanism Mount (~90 mm)",
                approx_envelope="~90 x 55 mm footprint, 6 mm plate, M6 bolts",
                typical_use="Motor mounts, linear rail adapters, robot wrist brackets",
                suggested_params={"Span_X": 90.0, "Width_Y": 55.0, "T_Plate": 6.0, "Fastener_Nominal": 6.0},
            ),
            SizeAnchor(
                label="Heavy Frame Gusset (~180 mm)",
                approx_envelope="~180 x 110 mm footprint, 10 mm plate, M8 bolts",
                typical_use="Gantry uprights, machine frames, high-load joints",
                suggested_params={"Span_X": 180.0, "Width_Y": 110.0, "T_Plate": 10.0, "Fastener_Nominal": 8.0},
            ),
        ]
    if archetype == "shaft_bearing":
        return [
            SizeAnchor(
                label="Light Instrument Shaft (~6 mm)",
                approx_envelope="Ø6 mm shaft (626 bearing), 45 mm span",
                typical_use="Encoders, small pulleys, optical stages",
                suggested_params={"D_Shaft": 6.0, "L_Shaft": 45.0, "OD_Bearing": 19.0, "Fastener_Nominal": 4.0},
            ),
            SizeAnchor(
                label="Standard Robotics Shaft (~12 mm)",
                approx_envelope="Ø12 mm shaft (6001 bearing), 90 mm span",
                typical_use="Arm joints, timing-belt idlers, leadscrew couplers",
                suggested_params={"D_Shaft": 12.0, "L_Shaft": 90.0, "OD_Bearing": 28.0, "Fastener_Nominal": 6.0},
            ),
            SizeAnchor(
                label="Heavy Drive Spindle (~25 mm)",
                approx_envelope="Ø25 mm shaft (6005 bearing), 160 mm span",
                typical_use="CNC spindles, heavy wheel hubs, industrial rollers",
                suggested_params={"D_Shaft": 25.0, "L_Shaft": 160.0, "OD_Bearing": 47.0, "Fastener_Nominal": 8.0},
            ),
        ]
    return [
        SizeAnchor(
            label="Compact Desktop (~50 mm)",
            approx_envelope="~50 mm primary envelope, M3/M4 hardware",
            typical_use="Small fixtures, handheld gadgets, desk prototypes",
            suggested_params={"Envelope_Major": 50.0, "Envelope_Minor": 35.0, "T_Wall": 3.0, "Fastener_Nominal": 4.0},
        ),
        SizeAnchor(
            label="Medium Benchtop (~110 mm)",
            approx_envelope="~110 mm primary envelope, M5/M6 hardware",
            typical_use="Robotics subassemblies, test rigs, tooling fixtures",
            suggested_params={"Envelope_Major": 110.0, "Envelope_Minor": 75.0, "T_Wall": 5.0, "Fastener_Nominal": 6.0},
        ),
        SizeAnchor(
            label="Industrial / Structural (~220 mm+)",
            approx_envelope="~220 mm primary envelope, M8 hardware",
            typical_use="Machine frames, heavy jigs, industrial housings",
            suggested_params={"Envelope_Major": 220.0, "Envelope_Minor": 150.0, "T_Wall": 8.0, "Fastener_Nominal": 8.0},
        ),
    ]


def _default_params_for_archetype(archetype: str) -> dict[str, Any]:
    anchors = _anchors_for_archetype(archetype)
    mid = anchors[1]  # balanced mid-range default
    defaults: dict[str, Any] = dict(mid.suggested_params)
    if archetype == "dc_motor":
        defaults.setdefault("target_process", "cnc_3axis")
        defaults.setdefault("material", "6061-T6")
        defaults.setdefault("bearing_series", "626 (6x19x6 mm)")
    elif archetype == "enclosure":
        defaults.setdefault("target_process", "fdm_print")
        defaults.setdefault("material", "PETG")
    elif archetype == "bracket":
        defaults.setdefault("target_process", "cnc_3axis")
        defaults.setdefault("material", "6061-T6")
    elif archetype == "shaft_bearing":
        defaults.setdefault("target_process", "cnc_3axis")
        defaults.setdefault("material", "4140_STEEL")
    else:
        defaults.setdefault("target_process", "cnc_3axis")
        defaults.setdefault("material", "6061-T6")
    return defaults


def _format_citations(hits: list[KnowledgeChunkHit]) -> list[dict[str, Any]]:
    return [
        {
            "source_path": h.source_path,
            "section_title": h.section_title,
            "score": h.score,
            "search_mode": h.search_mode,
        }
        for h in hits
    ]


def _synthesize_with_gemini_flash(
    prompt_text: str,
    api_key: str,
    model: str = "gemini-2.5-flash",
    timeout_sec: float = 15.0,
) -> str:
    """Optionally synthesize mentor guidance via Gemini Flash using stdlib urllib."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt_text}]}],
            "generationConfig": {"temperature": 0.25, "maxOutputTokens": 600},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Empty Gemini Flash response: {data}")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(str(p.get("text", "")) for p in parts).strip()
    if not text:
        raise RuntimeError(f"No text returned by Gemini Flash: {data}")
    return text


def _eval_equation_expr(expr: str, env: dict[str, float]) -> float:
    """Evaluate a SolidWorks-style algebraic equation referencing quoted Global Variables."""
    # Replace quoted variable tokens like "OD_Stator" with valid identifiers
    ident_map: dict[str, str] = {}
    cleaned = expr

    def _repl(match: re.Match[str]) -> str:
        raw_name = match.group(1)
        safe_id = f"__var_{len(ident_map)}__"
        ident_map[safe_id] = raw_name
        return safe_id

    cleaned = re.sub(r'"([^"]+)"', _repl, cleaned)
    # Strip trailing mm/deg unit suffixes after numeric literals like 42.0mm
    cleaned = re.sub(r"(\d(?:\.\d+)?)\s*(?:mm|deg)\b", r"\1", cleaned)
    tree = ast.parse(cleaned, mode="eval")

    def _eval_node(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval_node(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in ident_map:
                vname = ident_map[node.id]
                if vname not in env:
                    raise KeyError(f"Unknown Global Variable '{vname}' in equation '{expr}'.")
                return float(env[vname])
            if node.id in env:
                return float(env[node.id])
            raise KeyError(f"Unknown identifier '{node.id}' in equation '{expr}'.")
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BINOPS:
            return float(_SAFE_BINOPS[type(node.op)](_eval_node(node.left), _eval_node(node.right)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARYOPS:
            return float(_SAFE_UNARYOPS[type(node.op)](_eval_node(node.operand)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCS:
            args = [_eval_node(a) for a in node.args]
            return float(_SAFE_FUNCS[node.func.id](*args))
        raise ValueError(f"Unsupported expression node in equation '{expr}': {ast.dump(node)}")

    return _eval_node(tree)


def _solve_equations(variables: list[GlobalVariableSpec]) -> list[GlobalVariableSpec]:
    """Topologically evaluate all driven equations and return updated GlobalVariableSpecs."""
    by_name = {v.name: v.model_copy() for v in variables}
    deps: dict[str, set[str]] = {}
    for v in variables:
        if v.equation:
            referenced = set(re.findall(r'"([^"]+)"', v.equation))
            deps[v.name] = {r for r in referenced if r in by_name and r != v.name}
        else:
            deps[v.name] = set()

    resolved_order: list[str] = []
    visited: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done

    def dfs(name: str) -> None:
        state = visited.get(name, 0)
        if state == 1:
            raise ValueError(f"Circular SolidWorks equation reference involving '{name}'.")
        if state == 2:
            return
        visited[name] = 1
        for dep in deps.get(name, set()):
            dfs(dep)
        visited[name] = 2
        resolved_order.append(name)

    for v in variables:
        dfs(v.name)

    env: dict[str, float] = {v.name: float(v.value) for v in variables}
    for name in resolved_order:
        spec = by_name[name]
        if spec.equation:
            val = _eval_equation_expr(spec.equation, env)
            spec.value = round(val, 4)
            env[name] = spec.value

    return [by_name[v.name] for v in variables]


def _render_equations_text(variables: list[GlobalVariableSpec]) -> str:
    lines: list[str] = []
    for var in variables:
        unit_suffix = "" if var.unit == "dimensionless" else var.unit
        if var.equation:
            lines.append(f'"{var.name}" = {var.equation}  \' (= {var.value:.3f}{unit_suffix})')
        else:
            lines.append(f'"{var.name}" = {var.value:.3f}{unit_suffix}')
    return "\n".join(lines)


def _snap_metric_fastener(approx_mm: float) -> int:
    for size in (3, 4, 5, 6, 8, 10, 12):
        if approx_mm <= size + 0.5:
            return size
    return 12


def consult_design_guide(
    topic: str,
    user_context: str = "",
    *,
    mode: MentorMode = "engineering",
    store: KnowledgeStore | None = None,
    use_llm: bool = True,
) -> ConsultGuideResponse:
    """Consult the Senior SolidWorks Mentor & RAG knowledge store on any mechanical topic.

    Handles uncertain answers ("I don't know", "no idea") by explaining simply and
    reframing with loose relatable size anchors; proceeds immediately on delegation
    ("you decide") with transparent assumed_default parameters.
    """
    combined_prompt = f"{topic}\n{user_context}".strip()
    archetype = _classify_archetype(combined_prompt)
    uncertain, delegated = _detect_uncertainty_and_delegation(user_context or topic)

    owns_store = store is None
    active_store = store or KnowledgeStore(db_path=":memory:")
    try:
        active_store.ensure_starter_ingested(use_embeddings=use_llm)
        hits = active_store.search(
            f"{topic} {user_context} {archetype} solidworks equations dfm",
            top_k=4,
            use_embeddings=use_llm,
        )
    finally:
        if owns_store:
            active_store.close()

    anchors = _anchors_for_archetype(archetype)
    defaults = _default_params_for_archetype(archetype)

    reframings: list[ConceptReframing] = []
    questions: list[DesignQuestion] = []

    if archetype == "dc_motor":
        plain_size = (
            "Motor outer diameter (OD) and length set how much torque the motor can produce "
            "and how big its shaft and mounting bolts need to be."
        )
    elif archetype == "enclosure":
        plain_size = (
            "Outer box dimensions come from the largest PCB/battery inside plus wall thickness "
            "and connector/fastener boss clearance."
        )
    elif archetype == "bracket":
        plain_size = (
            "Bracket span and plate thickness control stiffness under load and leave room for "
            "socket or hex-key access around bolt heads."
        )
    elif archetype == "shaft_bearing":
        plain_size = (
            "Shaft diameter sets torsional strength and dictates which standard bearing bore "
            "(H7/g6 or H7/k6) and retaining ring you use."
        )
    else:
        plain_size = (
            "Overall envelope and primary hardware size drive wall thickness, standard hole sizes, "
            "and your master SolidWorks Global Variables."
        )

    if uncertain or not user_context.strip():
        reframings.append(
            ConceptReframing(
                topic="Overall Size & Scale Bucket",
                plain_explanation=plain_size,
                loose_anchors=anchors,
                default_if_delegated=f"Proceed with '{anchors[1].label}' ({anchors[1].approx_envelope}).",
                assumed_parameters=defaults,
            )
        )

    if mode == "engineering" and not delegated:
        questions.append(
            DesignQuestion(
                slot="scale_anchor",
                question=(
                    "Roughly what real-world scale are we aiming for? Pick a loose bucket "
                    "(or say 'you decide' and I will start with a balanced mid-range default)."
                ),
                why_it_matters=plain_size,
                anchors=anchors,
            )
        )
        if not uncertain:
            questions.append(
                DesignQuestion(
                    slot="process_and_material",
                    question="How will this be made (3-axis CNC aluminum, 3D print, sheet metal, or plastic molding)?",
                    why_it_matters="Manufacturing process sets minimum wall thickness, corner fillets, and hole clearances.",
                    anchors=[],
                )
            )
    elif mode == "quick" and not delegated and uncertain:
        questions.append(
            DesignQuestion(
                slot="scale_anchor",
                question="Pick one rough size bucket (or say 'you decide' to generate immediately):",
                why_it_matters=plain_size,
                anchors=anchors,
            )
        )

    ready_to_finalize = delegated or (mode == "quick" and not uncertain) or (bool(user_context.strip()) and not uncertain)

    # Deterministic grounded guidance
    citation_names = ", ".join(f"{h.source_path} ({h.section_title})" for h in hits[:3]) or "built-in starter guides"
    if uncertain and not delegated:
        anchor_bullets = "; ".join(f"{a.label}: {a.approx_envelope}" for a in anchors)
        det_guidance = (
            f"No problem — let's keep it intuitive. {plain_size} "
            f"Think in rough physical buckets: {anchor_bullets}. "
            f"If you'd rather not pick, reply 'you decide' and I'll build an Equation-Driven SolidWorks blueprint "
            f"starting from '{anchors[1].label}' that you can scale anytime (e.g., 1.5x). "
            f"[Grounded in: {citation_names}]"
        )
    elif delegated:
        det_guidance = (
            f"Proceeding immediately with transparent assumed defaults ({anchors[1].label}: "
            f"{defaults}) so nothing blocks your build. Every driver is parameterized via SolidWorks "
            f"Global Variables so you can resize in one edit later. [Grounded in: {citation_names}]"
        )
    elif mode == "quick":
        det_guidance = (
            f"Quick mode ready for '{topic}' ({archetype}): use datum-first Master Sketch + Global Variables "
            f"({', '.join(k for k in defaults if k[0].isupper())}) and call finalize_design_plan for the "
            f"Equation-Driven SolidWorks Blueprint. [Grounded in: {citation_names}]"
        )
    else:
        det_guidance = (
            f"Engineering mode analysis for '{topic}' ({archetype}): anchor the Master Layout Sketch to primary "
            f"datums, separate Global Variables from feature dimensions, and verify DFM rules for "
            f"{defaults['target_process']} ({defaults['material']}). [Grounded in: {citation_names}]"
        )

    mentor_guidance = det_guidance
    synthesis_source: Literal["gemini_flash", "deterministic_rag"] = "deterministic_rag"

    api_key = resolve_gemini_api_key() if use_llm else None
    if api_key and hits:
        rag_ctx = "\n\n".join(f"[{h.source_path} :: {h.section_title}]\n{h.content}" for h in hits[:3])
        llm_prompt = (
            "You are a supportive Senior SolidWorks Mentor. Be concise, plain-spoken, and practical.\n"
            f"Mode: {mode}\nTopic: {topic}\nUser context: {user_context or '(none)'}\n"
            f"Uncertain: {uncertain}, Delegated: {delegated}\n"
            f"Loose anchors: {[a.model_dump() for a in anchors]}\n"
            f"Retrieved engineering guide excerpts:\n{rag_ctx}\n\n"
            "Write 3-5 concise sentences guiding the user (if uncertain, explain simply and offer the loose anchors "
            "plus an invitation to delegate; if delegated, confirm assumed defaults and equation-driven scalability)."
        )
        try:
            mentor_guidance = _synthesize_with_gemini_flash(llm_prompt, api_key=api_key)
            synthesis_source = "gemini_flash"
        except (urllib.error.URLError, TimeoutError, RuntimeError, ValueError):
            mentor_guidance = det_guidance
            synthesis_source = "deterministic_rag"

    return ConsultGuideResponse(
        topic=topic,
        mode=mode,
        archetype=archetype,
        user_uncertain=uncertain,
        delegated_to_mentor=delegated,
        ready_to_finalize=ready_to_finalize,
        mentor_guidance=mentor_guidance,
        reframings=reframings,
        clarifying_questions=questions,
        suggested_defaults=defaults,
        rag_citations=_format_citations(hits),
        synthesis_source=synthesis_source,
    )


def finalize_design_plan(
    design_name: str,
    requirements_summary: str = "",
    *,
    mode: MentorMode = "engineering",
    target_process: str | None = None,
    material: str | None = None,
    scale_factor: float = 1.0,
    parameters: dict[str, float] | None = None,
    delegate_defaults: bool = True,
    store: KnowledgeStore | None = None,
    use_llm: bool = True,
) -> EquationDrivenBlueprint:
    """Emit an Equation-Driven SolidWorks Build Blueprint with Global Variables & datum-first steps."""
    combined = f"{design_name} {requirements_summary}".strip()
    archetype = _classify_archetype(combined)
    defaults = _default_params_for_archetype(archetype)
    user_params = dict(parameters or {})

    resolved_process = target_process or str(defaults.get("target_process", "cnc_3axis"))
    resolved_material = material or str(defaults.get("material", "6061-T6"))
    min_wall = _PROCESS_MIN_WALL_MM.get(resolved_process, 1.5)

    assumptions_log: list[str] = []
    if target_process is None:
        assumptions_log.append(f"target_process='{resolved_process}' (assumed_default for {archetype})")
    if material is None:
        assumptions_log.append(f"material='{resolved_material}' (assumed_default for {resolved_process})")

    def prov(name: str) -> Literal["user", "assumed_default"]:
        return "user" if name in user_params else "assumed_default"

    def base_val(name: str, fallback: float) -> float:
        if name in user_params:
            return float(user_params[name])
        assumptions_log.append(f"{name}={fallback} mm (assumed_default; override or scale anytime)")
        return fallback

    raw_vars: list[GlobalVariableSpec] = [
        GlobalVariableSpec(
            name="Scale_Factor",
            value=round(float(scale_factor), 4),
            unit="dimensionless",
            equation=None,
            provenance="user" if scale_factor != 1.0 else "assumed_default",
            description="Master uniform scaling multiplier; change to resize dependent features.",
        ),
        GlobalVariableSpec(
            name="T_Wall_Min",
            value=min_wall,
            unit="mm",
            equation=None,
            provenance="handbook_iso",
            description=f"Minimum manufacturable wall floor for {resolved_process}.",
        ),
    ]

    if archetype == "dc_motor":
        od_base = base_val("OD_Stator", float(defaults["OD_Stator"]))
        l_base = base_val("L_Body", float(defaults["L_Body"]))
        d_shaft_base = base_val("D_Shaft", float(defaults["D_Shaft"]))
        raw_vars.extend(
            [
                GlobalVariableSpec(
                    name="OD_Stator_Base",
                    value=od_base,
                    unit="mm",
                    provenance=prov("OD_Stator"),
                    description="Nominal stator outer diameter before Scale_Factor.",
                ),
                GlobalVariableSpec(
                    name="OD_Stator",
                    value=od_base * scale_factor,
                    unit="mm",
                    equation='"OD_Stator_Base" * "Scale_Factor"',
                    provenance="equation_derived",
                    description="Scaled motor housing outer diameter.",
                ),
                GlobalVariableSpec(
                    name="L_Body_Base",
                    value=l_base,
                    unit="mm",
                    provenance=prov("L_Body"),
                    description="Nominal motor housing axial length before Scale_Factor.",
                ),
                GlobalVariableSpec(
                    name="L_Body",
                    value=l_base * scale_factor,
                    unit="mm",
                    equation='"L_Body_Base" * "Scale_Factor"',
                    provenance="equation_derived",
                    description="Scaled motor body length.",
                ),
                GlobalVariableSpec(
                    name="D_Shaft_Base",
                    value=d_shaft_base,
                    unit="mm",
                    provenance=prov("D_Shaft"),
                    description="Nominal output shaft diameter before Scale_Factor.",
                ),
                GlobalVariableSpec(
                    name="D_Shaft",
                    value=d_shaft_base * scale_factor,
                    unit="mm",
                    equation='"D_Shaft_Base" * "Scale_Factor"',
                    provenance="equation_derived",
                    description="Scaled output shaft diameter (match g6 bearing journal).",
                ),
                GlobalVariableSpec(
                    name="T_Wall",
                    value=max(min_wall, 0.08 * od_base * scale_factor),
                    unit="mm",
                    equation='max("T_Wall_Min", 0.08 * "OD_Stator")',
                    provenance="equation_derived",
                    description="Housing radial wall thickness clamped above DFM floor.",
                ),
                GlobalVariableSpec(
                    name="ID_Housing",
                    value=od_base * scale_factor - 2.0 * max(min_wall, 0.08 * od_base * scale_factor),
                    unit="mm",
                    equation='"OD_Stator" - 2 * "T_Wall"',
                    provenance="equation_derived",
                    description="Internal stator bore ID.",
                ),
                GlobalVariableSpec(
                    name="PCD_Mount",
                    value=0.72 * od_base * scale_factor,
                    unit="mm",
                    equation='0.72 * "OD_Stator"',
                    provenance="equation_derived",
                    description="Front endbell mounting bolt pitch circle diameter.",
                ),
            ]
        )
        steps = [
            BuildFeatureStep(
                step_number=1,
                feature_name="Equations_Setup",
                solidworks_feature_type="Equations",
                datum_reference="Assembly/Part Origin",
                driven_by_variables=["Scale_Factor", "OD_Stator", "L_Body", "D_Shaft", "T_Wall"],
                instructions="Open Tools -> Equations and define all Global Variables before sketching.",
            ),
            BuildFeatureStep(
                step_number=2,
                feature_name="Master_Motor_CrossSection",
                solidworks_feature_type="Sketch",
                datum_reference="Front Plane + Origin Centerline",
                driven_by_variables=["OD_Stator", "L_Body", "ID_Housing", "D_Shaft"],
                instructions="Create a single skeleton layout sketch driven strictly by Global Variables.",
            ),
            BuildFeatureStep(
                step_number=3,
                feature_name="Stator_Can_Revolve",
                solidworks_feature_type="BossRevolve",
                datum_reference="Master_Motor_CrossSection Axis",
                driven_by_variables=["OD_Stator", "L_Body", "T_Wall"],
                instructions="Revolve housing shell around primary centerline; keep endbell pilot concentric.",
            ),
            BuildFeatureStep(
                step_number=4,
                feature_name="Front_Endbell_And_Bearing_Bore",
                solidworks_feature_type="CutExtrude",
                datum_reference="Front Datum Plane",
                driven_by_variables=["D_Shaft", "PCD_Mount"],
                instructions="Cut H7 bearing bore and add Hole Wizard mounting pattern on PCD_Mount.",
            ),
            BuildFeatureStep(
                step_number=5,
                feature_name="Rotor_Shaft_Subcomponent",
                solidworks_feature_type="BossRevolve",
                datum_reference="Primary Axis",
                driven_by_variables=["D_Shaft", "L_Body"],
                instructions="Revolve stepped shaft (g6 bearing journals) and add keyway/D-flat.",
            ),
            BuildFeatureStep(
                step_number=6,
                feature_name="External_Chamfers_And_Reliefs",
                solidworks_feature_type="Chamfer",
                datum_reference="Endbell & Shaft Tip Edges",
                driven_by_variables=["T_Wall"],
                instructions="Add lead-in chamfers and stress reliefs LAST so upstream equation edits stay robust.",
            ),
        ]
    elif archetype == "enclosure":
        w_base = base_val("Width_Outer", float(defaults["Width_Outer"]))
        d_base = base_val("Depth_Outer", float(defaults["Depth_Outer"]))
        h_base = base_val("Height_Outer", float(defaults["Height_Outer"]))
        raw_vars.extend(
            [
                GlobalVariableSpec(name="Width_Base", value=w_base, unit="mm", provenance=prov("Width_Outer")),
                GlobalVariableSpec(
                    name="Width_Outer",
                    value=w_base * scale_factor,
                    unit="mm",
                    equation='"Width_Base" * "Scale_Factor"',
                    provenance="equation_derived",
                ),
                GlobalVariableSpec(name="Depth_Base", value=d_base, unit="mm", provenance=prov("Depth_Outer")),
                GlobalVariableSpec(
                    name="Depth_Outer",
                    value=d_base * scale_factor,
                    unit="mm",
                    equation='"Depth_Base" * "Scale_Factor"',
                    provenance="equation_derived",
                ),
                GlobalVariableSpec(name="Height_Base", value=h_base, unit="mm", provenance=prov("Height_Outer")),
                GlobalVariableSpec(
                    name="Height_Outer",
                    value=h_base * scale_factor,
                    unit="mm",
                    equation='"Height_Base" * "Scale_Factor"',
                    provenance="equation_derived",
                ),
                GlobalVariableSpec(
                    name="T_Wall",
                    value=max(min_wall, 0.03 * w_base * scale_factor),
                    unit="mm",
                    equation='max("T_Wall_Min", 0.03 * "Width_Outer")',
                    provenance="equation_derived",
                ),
                GlobalVariableSpec(
                    name="R_Corner_Int",
                    value=max(2.0, 2.0 * min_wall),
                    unit="mm",
                    equation='max(2.0, 1.5 * "T_Wall")',
                    provenance="equation_derived",
                ),
            ]
        )
        steps = [
            BuildFeatureStep(
                step_number=1,
                feature_name="Equations_Setup",
                solidworks_feature_type="Equations",
                datum_reference="Part Origin",
                driven_by_variables=["Scale_Factor", "Width_Outer", "Depth_Outer", "Height_Outer", "T_Wall"],
                instructions="Define enclosure envelope and wall Global Variables in Tools -> Equations.",
            ),
            BuildFeatureStep(
                step_number=2,
                feature_name="Master_Footprint_Sketch",
                solidworks_feature_type="Sketch",
                datum_reference="Top Plane (Center Rectangle on Origin)",
                driven_by_variables=["Width_Outer", "Depth_Outer", "R_Corner_Int"],
                instructions="Center box footprint on Origin so bosses and lid stay symmetric across scaling.",
            ),
            BuildFeatureStep(
                step_number=3,
                feature_name="Base_Shell_And_Split_Lip",
                solidworks_feature_type="BossExtrude",
                datum_reference="Top Plane",
                driven_by_variables=["Height_Outer", "T_Wall"],
                instructions="Extrude solid block, apply Shell (=T_Wall), then cut recessed lid lip.",
            ),
            BuildFeatureStep(
                step_number=4,
                feature_name="Fastener_Bosses_And_Lid_Clearance",
                solidworks_feature_type="BossExtrude",
                datum_reference="Inner Floor Plane",
                driven_by_variables=["Width_Outer", "Depth_Outer", "T_Wall"],
                instructions="Add corner bosses sized for heat-set inserts or ISO 273 clearance screws.",
            ),
        ]
    else:
        major_key = "Span_X" if "Span_X" in defaults else ("L_Shaft" if "L_Shaft" in defaults else "Envelope_Major")
        minor_key = "Width_Y" if "Width_Y" in defaults else ("D_Shaft" if "D_Shaft" in defaults else "Envelope_Minor")
        maj_base = base_val(major_key, float(defaults[major_key]))
        min_base = base_val(minor_key, float(defaults[minor_key]))
        raw_vars.extend(
            [
                GlobalVariableSpec(name="Major_Base", value=maj_base, unit="mm", provenance=prov(major_key)),
                GlobalVariableSpec(
                    name=major_key,
                    value=maj_base * scale_factor,
                    unit="mm",
                    equation='"Major_Base" * "Scale_Factor"',
                    provenance="equation_derived",
                ),
                GlobalVariableSpec(name="Minor_Base", value=min_base, unit="mm", provenance=prov(minor_key)),
                GlobalVariableSpec(
                    name=minor_key,
                    value=min_base * scale_factor,
                    unit="mm",
                    equation='"Minor_Base" * "Scale_Factor"',
                    provenance="equation_derived",
                ),
                GlobalVariableSpec(
                    name="T_Wall",
                    value=max(min_wall, 0.06 * maj_base * scale_factor),
                    unit="mm",
                    equation=f'max("T_Wall_Min", 0.06 * "{major_key}")',
                    provenance="equation_derived",
                ),
                GlobalVariableSpec(
                    name="R_Fillet_Int",
                    value=3.9 if "cnc" in resolved_process else 2.0,
                    unit="mm",
                    equation='max(2.0, 0.65 * "T_Wall")' if "cnc" not in resolved_process else 'max(3.9, 0.65 * "T_Wall")',
                    provenance="equation_derived",
                    description="Internal corner fillet >= 130% of Ø6 mm endmill radius for CNC.",
                ),
            ]
        )
        steps = [
            BuildFeatureStep(
                step_number=1,
                feature_name="Equations_Setup",
                solidworks_feature_type="Equations",
                datum_reference="Part Origin",
                driven_by_variables=["Scale_Factor", major_key, minor_key, "T_Wall", "R_Fillet_Int"],
                instructions="Populate Global Variables first in Tools -> Equations.",
            ),
            BuildFeatureStep(
                step_number=2,
                feature_name="Master_Datum_Sketch",
                solidworks_feature_type="Sketch",
                datum_reference="Front / Top Planes",
                driven_by_variables=[major_key, minor_key],
                instructions="Sketch datum axes, hole centers, and primary profile referenced to Origin.",
            ),
            BuildFeatureStep(
                step_number=3,
                feature_name="Primary_Structural_Body",
                solidworks_feature_type="BossExtrude",
                datum_reference="Master_Datum_Sketch",
                driven_by_variables=["T_Wall", "R_Fillet_Int"],
                instructions="Extrude primary plate/body with internal corner fillets baked into sketch.",
            ),
            BuildFeatureStep(
                step_number=4,
                feature_name="Hole_Wizard_Interfaces_And_Chamfers",
                solidworks_feature_type="HoleWizard",
                datum_reference="Primary Mounting Face",
                driven_by_variables=[major_key, minor_key],
                instructions="Place ISO 273 clearance / tapped holes with Hole Wizard and finish with edge chamfers.",
            ),
        ]

    solved_vars = _solve_equations(raw_vars)
    eq_text = _render_equations_text(solved_vars)

    owns_store = store is None
    active_store = store or KnowledgeStore(db_path=":memory:")
    try:
        active_store.ensure_starter_ingested(use_embeddings=use_llm)
        hits = active_store.search(
            f"{design_name} {archetype} {resolved_process} equations global variables dfm",
            top_k=4,
            use_embeddings=use_llm,
        )
    finally:
        if owns_store:
            active_store.close()

    dfm_notes = [
        f"Minimum wall floor enforced at {min_wall:.2f} mm for '{resolved_process}'.",
        "Keep external cosmetic fillets and deburr chamfers at the bottom of the FeatureManager tree.",
    ]
    if "cnc" in resolved_process:
        dfm_notes.append("CNC 130% rule: keep internal vertical pocket radii >= 3.9 mm (for Ø6 mm endmill).")
    if "fdm" in resolved_process or "sla" in resolved_process:
        dfm_notes.append("Additive rule: add +0.25 mm diametral clearance on slip-fit bores and avoid >45 deg unsupported overhangs.")

    checklist = [
        "Verify Global Variables solve cleanly in Tools -> Equations with Automatic Solve Order enabled.",
        "Run check_fit_and_dfm for any tight-fit bearing bores or Type III hardcoat anodize interfaces.",
        "Export STEP AP214/AP242 and run audit_step_file + audit_kinematics_and_access before release.",
    ]
    if delegate_defaults and assumptions_log:
        assumptions_log.insert(0, "Delegated parameters populated transparently as assumed_default (editable via adjust_design_equations).")

    det_summary = (
        f"Equation-Driven Blueprint for '{design_name}' ({archetype}, {resolved_process}, {resolved_material}, "
        f"Scale_Factor={scale_factor:.2f}). Edit Global Variables in Tools -> Equations to resize without rebuilding."
    )
    mentor_summary = det_summary
    synth_src: Literal["gemini_flash", "deterministic_rag"] = "deterministic_rag"

    api_key = resolve_gemini_api_key() if use_llm else None
    if api_key and hits:
        rag_ctx = "\n".join(f"- [{h.source_path} :: {h.section_title}]: {h.content[:260]}" for h in hits[:3])
        llm_prompt = (
            "Summarize this SolidWorks Equation-Driven Build Blueprint in 2-3 concise sentences for the user.\n"
            f"Design: {design_name} ({archetype}), process={resolved_process}, material={resolved_material}\n"
            f"Equations:\n{eq_text}\n"
            f"References:\n{rag_ctx}"
        )
        try:
            mentor_summary = _synthesize_with_gemini_flash(llm_prompt, api_key=api_key)
            synth_src = "gemini_flash"
        except (urllib.error.URLError, TimeoutError, RuntimeError, ValueError):
            mentor_summary = det_summary
            synth_src = "deterministic_rag"

    return EquationDrivenBlueprint(
        design_name=design_name,
        archetype=archetype,
        mode=mode,
        target_process=resolved_process,
        material=resolved_material,
        scale_factor=round(float(scale_factor), 4),
        global_variables=solved_vars,
        solidworks_equations_text=eq_text,
        feature_tree_steps=steps,
        assumptions_log=assumptions_log,
        dfm_notes=dfm_notes,
        verification_checklist=checklist,
        rag_citations=_format_citations(hits),
        mentor_summary=mentor_summary,
        synthesis_source=synth_src,
    )


def _extract_scale_from_instruction(instruction: str) -> float | None:
    lower = instruction.lower()
    if "half" in lower:
        return 0.5
    if "double" in lower or "twice" in lower:
        return 2.0
    for regex in _SCALE_REGEXES:
        match = regex.search(instruction)
        if match:
            val = float(match.group(1))
            if val > 0.0:
                return val
    return None


def adjust_design_equations(
    blueprint: EquationDrivenBlueprint,
    adjustment_instruction: str = "",
    *,
    scale_factor: float | None = None,
    variable_overrides: dict[str, float] | None = None,
    snap_standard_hardware: bool = True,
) -> EquationAdjustmentReport:
    """Scale or tweak Global Variables on an existing blueprint without rebuilding from scratch."""
    updated_bp = blueprint.model_copy(deep=True)
    old_values = {v.name: float(v.value) for v in updated_bp.global_variables}
    by_name = {v.name: v for v in updated_bp.global_variables}

    resolved_scale = scale_factor
    if resolved_scale is None and adjustment_instruction:
        resolved_scale = _extract_scale_from_instruction(adjustment_instruction)

    if resolved_scale is not None:
        if resolved_scale <= 0.0:
            raise ValueError(f"Scale factor must be positive; got {resolved_scale}.")
        if "Scale_Factor" in by_name:
            by_name["Scale_Factor"].value = round(resolved_scale, 4)
            by_name["Scale_Factor"].equation = None
            by_name["Scale_Factor"].provenance = "user"
        updated_bp.scale_factor = round(resolved_scale, 4)

    for vname, new_val in (variable_overrides or {}).items():
        if vname not in by_name:
            raise ValueError(
                f"Global Variable '{vname}' not found in blueprint '{updated_bp.design_name}'. "
                f"Available: {list(by_name.keys())}"
            )
        by_name[vname].value = float(new_val)
        by_name[vname].equation = None  # direct override promotes variable to independent driver
        by_name[vname].provenance = "user"

    solved_vars = _solve_equations(list(by_name.values()))
    updated_bp.global_variables = solved_vars
    updated_bp.solidworks_equations_text = _render_equations_text(solved_vars)

    changed: dict[str, dict[str, float]] = {}
    for var in solved_vars:
        old_v = old_values.get(var.name, var.value)
        if abs(var.value - old_v) > 1e-6:
            changed[var.name] = {"old": round(old_v, 4), "new": round(var.value, 4)}

    snapped_notes: list[str] = []
    dfm_warnings: list[str] = []
    min_wall = _PROCESS_MIN_WALL_MM.get(updated_bp.target_process, 1.5)

    for var in solved_vars:
        if var.name == "T_Wall" and var.value < min_wall - 1e-6:
            dfm_warnings.append(
                f"T_Wall={var.value:.2f} mm dropped below {updated_bp.target_process} floor ({min_wall:.2f} mm)."
            )
        if snap_standard_hardware and var.name in ("D_Shaft", "Fastener_Nominal"):
            snapped = _snap_metric_fastener(var.value)
            snapped_notes.append(
                f"{var.name}={var.value:.2f} mm -> nearest standard metric ISO size M{snapped} / Ø{snapped} mm."
            )

    summary = (
        f"Updated {len(changed)} Global Variable(s) on '{updated_bp.design_name}' in-place "
        f"(Scale_Factor={updated_bp.scale_factor}); SolidWorks rebuild updates geometry without redrawing features."
    )
    if adjustment_instruction:
        updated_bp.assumptions_log.append(f"Adjusted via instruction: '{adjustment_instruction}'")

    return EquationAdjustmentReport(
        blueprint=updated_bp,
        applied_instruction=adjustment_instruction or f"scale_factor={updated_bp.scale_factor}",
        changed_variables=changed,
        snapped_standard_notes=snapped_notes,
        dfm_warnings=dfm_warnings,
        rebuild_required=True,
        rebuild_summary=summary,
    )
