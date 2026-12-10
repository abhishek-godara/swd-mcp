"""Persistent DuckDB Engineering Brain (anatomy cards, manufacturing profiles, SW playbooks, and cached recipes)."""

from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, Field

from sw_cad_ai.knowledge.store import default_project_root

_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_SIZE_SPEC_RE = re.compile(
    r"(\b\d+(?:\.\d+)?\s*(?:mm|cm|m|in|inch|inches|ft)\b"
    r"|\b\d+(?:\.\d+)?\s*[xX]\s*\d+(?:\.\d+)?"
    r"|\b(?:1:1|full[\s-]?scale|half[\s-]?scale|life[\s-]?size|desktop|tabletop|mini|compact|small|medium|large)\b"
    r"|\bm(?:[2-9]|1[0-9])\b"
    r"|\b(?:6205|608|6204|nema\s*\d+)\b)",
    re.IGNORECASE,
)
_INTENT_SPEC_RE = re.compile(
    r"\b(?:functional|working|movable|moving|pivoting|articulated|kinematic|mechanical|"
    r"load[\s-]?bearing|structural|threaded|operational|display|aesthetic|decorative|"
    r"ornamental|prop|visual|static|showpiece)\b",
    re.IGNORECASE,
)
MUST_CLARIFY_INSTRUCTION = (
    "STOP and ask the user these 2-3 clarifying questions BEFORE calling any SolidWorks CAD creation tools, "
    "unless the user already answered them in the prompt."
)
NATIVE_MCP_ONLY_DIRECTIVE = (
    "Drive SolidWorks directly through swd-mcp MCP tools "
    "(execute_solidworks_action, capture_solidworks_visual, inspect_assembly_mates, audit_step_file) "
    "- do NOT write or run standalone Python build scripts!"
)
WEB_RESEARCH_INSTRUCTION = (
    "Unseen product or uncached spec (needs_web_research=True): research real-world parts, dimensions, "
    "and physics online and cache via cache_engineering_knowledge BEFORE modeling."
)
BrainRecordKind = Literal[
    "anatomy",
    "anatomy_card",
    "printer",
    "manufacturing_profile",
    "playbook",
    "recipe",
    "verified_recipe",
]


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


_ANATOMY_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "assembly",
        "build",
        "cad",
        "create",
        "design",
        "detailed",
        "for",
        "in",
        "make",
        "model",
        "of",
        "on",
        "part",
        "parts",
        "solidworks",
        "the",
        "this",
        "to",
        "with",
    }
)


def _strip_stopwords(text: str) -> str:
    return " ".join(tok for tok in _tokenize(text) if tok not in _ANATOMY_STOPWORDS)


def default_brain_db_path() -> Path:
    """Default persistent DuckDB location for Engineering Brain v0.8."""
    return default_project_root() / "data" / "engineering_brain.duckdb"


class EngineeringConsultation(BaseModel):
    """Structured senior-engineer reasoning payload returned by consult_engineering_brain."""

    request: str
    matched_anatomy_id: str | None = None
    anatomy_card: dict[str, Any] | None = None
    manufacturing_process: str | None = None
    manufacturing_profile: dict[str, Any] | None = None
    selected_nozzle_mm: float | None = None
    selected_nozzle_spec: dict[str, Any] | None = None
    nozzle_tradeoff_table: list[dict[str, Any]] = Field(default_factory=list)
    machine_name: str | None = None
    cached_machine_spec: dict[str, Any] | None = None
    solidworks_playbook: dict[str, Any] = Field(default_factory=dict)
    verified_recipes: list[dict[str, Any]] = Field(default_factory=list)
    understand_before_cad_gate: dict[str, Any] = Field(default_factory=dict)
    joint_and_dof_table: list[dict[str, Any]] = Field(default_factory=list)
    joint_classification_policy: dict[str, str] = Field(default_factory=dict)
    process_manufacturability_flags: dict[str, Any] = Field(default_factory=dict)
    dual_gate_protocol: dict[str, Any] = Field(default_factory=dict)
    must_clarify_first: bool = False
    must_clarify_instruction: str = ""
    native_mcp_only: str = NATIVE_MCP_ONLY_DIRECTIVE
    web_research_instruction: str = ""
    needs_web_research: bool = False
    research_reasons: list[str] = Field(default_factory=list)
    suggested_web_queries: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)


class CacheWriteResult(BaseModel):
    """Confirmation payload returned by cache_engineering_knowledge."""

    status: Literal["ok"] = "ok"
    table: str
    record_id: str
    kind: str
    source_url: str | None = None
    db_path: str


def _bm25_rank(
    query: str,
    docs: list[tuple[str, str, dict[str, Any]]],
    *,
    min_score: float = 0.2,
) -> list[tuple[float, str, dict[str, Any]]]:
    """Rank (record_id, searchable_text, payload) items via offline BM25."""
    q_tokens = _tokenize(query)
    if not q_tokens or not docs:
        return []

    tokenized_docs = [_tokenize(text) for _, text, _ in docs]
    df_counts: Counter[str] = Counter()
    for toks in tokenized_docs:
        for t in set(toks):
            df_counts[t] += 1

    n_docs = len(docs)
    avgdl = sum(len(t) for t in tokenized_docs) / max(1, n_docs)
    k1 = 1.5
    b = 0.75
    q_unique = set(q_tokens)

    scored: list[tuple[float, str, dict[str, Any]]] = []
    for (rec_id, _text, payload), toks in zip(docs, tokenized_docs, strict=True):
        dl = max(1, len(toks))
        tf_counts = Counter(toks)
        score = 0.0
        for term in q_unique:
            df = df_counts.get(term, 0)
            if df == 0:
                continue
            # Additive +1 smoothing keeps single-row tables positive while preserving BM25 ordering
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            tf = tf_counts.get(term, 0)
            if tf > 0:
                score += idf * (tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * dl / avgdl))
        if score >= min_score:
            scored.append((round(score, 6), rec_id, payload))

    scored.sort(key=lambda item: item[0], reverse=True)
    return scored


def _seed_anatomy_cards() -> list[tuple[str, str, str, list[str], dict[str, Any], str]]:
    studio_mic = {
        "card_id": "studio_microphone",
        "title": "Detailed Studio Condenser Microphone",
        "category": "consumer_audio_assembly",
        "summary": (
            "6-part weighted desk condenser microphone engineered for acoustic isolation, "
            "clean cable routing, U-yoke tilt adjustment, and v0.7.0-dotnet SolidWorks automation."
        ),
        "default_envelope_mm": {"overall_height": 345.0, "base_od": 130.0, "body_od": 54.0},
        "parts": [
            {
                "name": "Mic_Base",
                "role": "Weighted circular desk base with bottom anti-slip rubber-pad recess and R3 rim fillet",
                "dimensions_mm": {"od": 130.0, "height": 20.0, "stand_bore": 18.0, "pad_recess_od": 116.0, "pad_recess_depth": 2.0},
                "features": ["extrude_boss (H=20mm)", "extrude_cut (bottom rubber-pad recess 2mm)", "fillet (FeatureFillet3 R=3mm)", "chamfer (1mm x 45deg)"],
                "v070_actions": ["sketch_defined_circle", "extrude_boss", "extrude_cut", "fillet", "chamfer"],
                "process_compatibility": {
                    "fdm_3d_printing": "Printable outer shell; steel/cast-iron internal ballast weight and elastomer rubber pad must be sourced separately (COTS/insert).",
                },
            },
            {
                "name": "Mic_StandTube",
                "role": "Hollow vertical stand stem for XLR/USB cable pass-through",
                "dimensions_mm": {"od": 18.0, "id": 10.0, "height": 160.0},
                "features": ["extrude_boss (hollow tube H=160mm)", "create_thread (M18x1.0 base/yoke mounting threads)"],
                "v070_actions": ["sketch_defined_circle", "extrude_boss", "create_thread"],
            },
            {
                "name": "Mic_LockCollar",
                "role": "Slip-fit height/cable locking collar with M4 tapped set-screw hole and M4 set screw",
                "dimensions_mm": {"od": 26.0, "id": 18.2, "height": 18.0, "set_screw": "M4"},
                "features": ["extrude_boss", "hole_wizard (M4 ISO tapped hole)", "create_thread (M4x0.7 set screw)"],
                "v070_actions": ["sketch_defined_circle", "extrude_boss", "hole_wizard", "create_thread"],
                "cots_hardware_required": ["M4x6 ISO metallic set screw (non-FDM-printable metal fastener)"],
            },
            {
                "name": "Mic_Yoke",
                "role": "Pivoted U-shaped mounting yoke with reinforced stem pad and threaded side tension thumbscrews",
                "dimensions_mm": {"outer_span": 80.0, "inner_clearance": 62.0, "height": 100.0, "arm_width": 26.0, "stem_bore": 18.0, "pivot_bore": 6.0, "knob_hex_flat": 14.0},
                "features": ["sketch_defined_profile U-frame (mid_plane)", "sketch_defined_rectangle reinforcement boss", "create_ref_plane offsets", "hole_wizard / sketch_defined_circle bores", "sketch_defined_polygon side thumbscrew knobs + create_thread (M6 pivot shaft)"],
                "v070_actions": ["sketch_defined_profile", "sketch_defined_rectangle", "sketch_defined_polygon", "sketch_defined_circle", "create_ref_plane", "extrude_boss", "extrude_cut", "create_thread"],
                "cots_hardware_required": ["2x M6 metal tension pivot screws + friction washers (non-FDM-printable metal hardware)"],
            },
            {
                "name": "Mic_Body",
                "role": "Hollow shelled microphone chassis with front mute/gain bezel, rear XLR/USB-C port cutout, bonded front badge, and pivot bores",
                "dimensions_mm": {"od": 54.0, "height": 130.0, "wall": 3.0, "mute_pocket": [12.0, 22.0, 1.5], "rear_port_cutout": [16.0, 9.0], "pivot_bore": 6.0},
                "features": ["extrude_boss (mid_plane)", "shell (3.0mm top open)", "MutePlane + sketch_defined_rectangle + extrude_cut (mute bezel)", "RearPortPlane + sketch_defined_rectangle + extrude_cut (XLR/USB-C)", "BodyPivotPlane + Ø6mm pivot bores + M6 create_thread"],
                "v070_actions": ["sketch_defined_circle", "extrude_boss", "shell", "create_ref_plane", "sketch_defined_rectangle", "extrude_cut", "create_thread"],
            },
            {
                "name": "Mic_GrilleCap",
                "role": "Tapered shelled acoustic grille dome with decorative trim ring and radial vent slots",
                "dimensions_mm": {"base_od": 54.0, "height": 45.0, "draft_deg": 12.0, "crown_fillet": 6.0, "wall": 2.5},
                "features": ["extrude_boss (draft_deg=12)", "fillet (FeatureFillet3 R=6mm crown)", "shell (2.5mm bottom open)", "sketch_slot + circular_pattern (radial acoustic slots)"],
                "v070_actions": ["sketch_defined_circle", "extrude_boss", "fillet", "shell", "sketch_slot", "circular_pattern"],
                "process_compatibility": {
                    "fdm_3d_printing": "Woven stainless-steel wire-mesh grille screen cannot be faithfully FDM-printed; replace with slotted/perforated printable shroud or source COTS formed wire mesh.",
                },
            },
        ],
        "joint_and_dof_table": [
            {
                "joint_pair": "Mic_Base <-> Bottom Rubber Pad",
                "joint_class": "fixed_bonded",
                "constrained_dofs": 6,
                "free_dofs": 0,
                "solidworks_mates": "Coincident (alignment=1) + Concentric inside bottom recess",
                "required_hardware": "Adhesive-backed elastomer anti-slip pad (no threaded fasteners needed)",
            },
            {
                "joint_pair": "Mic_StandTube <-> Mic_Base",
                "joint_class": "fastened_threaded",
                "constrained_dofs": 6,
                "free_dofs": 0,
                "solidworks_mates": "Concentric + Coincident (alignment=1) + threaded shoulder/nut engagement",
                "required_hardware": "M18x1.0 threaded stem end + jam nut / washer (use create_thread)",
            },
            {
                "joint_pair": "Mic_LockCollar <-> Mic_StandTube",
                "joint_class": "kinematic_moving",
                "constrained_dofs": 4,
                "free_dofs": 2,
                "solidworks_mates": "Concentric + LimitDistance (vertical travel along tube, lockable via M4 set screw)",
                "required_hardware": "HoleWizard5 M4 tapped hole + M4x6 threaded set screw",
            },
            {
                "joint_pair": "Mic_Yoke <-> Mic_StandTube",
                "joint_class": "fastened_threaded",
                "constrained_dofs": 6,
                "free_dofs": 0,
                "solidworks_mates": "Concentric + Coincident (alignment=1) + Right Plane Coincident",
                "required_hardware": "M18 threaded yoke hub / M5 lock bolt",
            },
            {
                "joint_pair": "Mic_Body <-> Mic_Yoke",
                "joint_class": "kinematic_moving",
                "constrained_dofs": 5,
                "free_dofs": 1,
                "solidworks_mates": "Pivot Concentric (Ø6) + Right Plane Coincident (centered) + Front Plane LimitAngle (-45..+45 deg, NO Parallel lock)",
                "required_hardware": "2x M6 threaded side tension thumbscrews + nylon friction washers",
            },
            {
                "joint_pair": "Mic_Body <-> Front Emblem Badge",
                "joint_class": "fixed_bonded",
                "constrained_dofs": 6,
                "free_dofs": 0,
                "solidworks_mates": "Coincident onto front pad + Right Plane Coincident + Top Plane Distance",
                "required_hardware": "3M VHB adhesive / bonded cosmetic badge (fixed_bonded allowed)",
            },
            {
                "joint_pair": "Mic_GrilleCap <-> Mic_Body",
                "joint_class": "fastened_threaded",
                "constrained_dofs": 6,
                "free_dofs": 0,
                "solidworks_mates": "Coincident rim (alignment=1) + Concentric",
                "required_hardware": "Threaded retaining collar / M3 radial retention screws",
            },
        ],
        "mate_contracts": [
            "Mic_Base grounded fixed at (0,0,0)",
            "Mic_StandTube <-> Mic_Base: fastened_threaded — Coincident (alignment=1) + Concentric + M18 thread",
            "Mic_LockCollar <-> Mic_StandTube: kinematic_moving — Concentric + LimitDistance",
            "Mic_Yoke <-> Mic_StandTube: fastened_threaded — Coincident (alignment=1) + Concentric",
            "Mic_Body <-> Mic_Yoke: kinematic_moving (1-DOF revolute) — Pivot Concentric (Ø6) + Right Plane Coincident + Front Plane LimitAngle (-45..+45 deg, NO Parallel lock)",
            "Mic_GrilleCap <-> Mic_Body: fastened_threaded — Coincident rim (alignment=1) + Concentric",
        ],
        "clarifying_questions": [
            "Which manufacturing process & material do you plan to use (e.g., FDM 3D printing in PLA/PETG, SLA resin, or CNC aluminum)?",
            "Do you want USB-C rectangular connector cutout or 3-pin circular XLR rear jack?",
            "Should side clearance and bore fits target toolless press-fit, slip-fit, or M3/M4 hardware?",
        ],
    }

    bearing_6205 = {
        "card_id": "bearing_6205",
        "title": "ISO 6205 Deep-Groove Ball Bearing (25x52x15mm)",
        "category": "cots_mechanical_component",
        "summary": "Standard ISO 15 / DIN 625 single-row deep-groove ball bearing envelope with housing/shaft shoulder & ISO 286 fit guidance.",
        "iso_dimensions_mm": {
            "bore_d": 25.0,
            "outer_D": 52.0,
            "width_B": 15.0,
            "min_chamfer_r": 1.0,
            "shaft_shoulder_min_da": 30.0,
            "housing_shoulder_max_Da": 47.0,
            "ball_count": 9,
            "ball_diameter_approx": 7.938,
        },
        "recommended_fits": {
            "rotating_inner_ring_shaft": "k5 (tight press) or m5 (heavy radial load)",
            "stationary_outer_ring_housing": "H7 or J7 (axial slide fit)",
            "static_axial_load_rule": "Shoulder fillet <= 1.0 mm so ring face seats cleanly against shoulder without corner interference.",
        },
        "v070_actions": ["sketch_defined_profile", "revolve_boss", "circular_pattern", "chamfer"],
    }

    return [
        ("studio_microphone", studio_mic["title"], studio_mic["category"], ["microphone", "mic", "condenser", "studio", "usb", "xlr", "stand", "yoke", "grille", "desk"], studio_mic, "builtin://anatomy/studio_microphone"),
        ("bearing_6205", bearing_6205["title"], bearing_6205["category"], ["6205", "bearing", "ball", "deep", "groove", "iso", "25x52x15", "shaft"], bearing_6205, "builtin://anatomy/bearing_6205"),
    ]


def _seed_manufacturing_profiles() -> list[tuple[str, str, list[str], dict[str, Any], str]]:
    fdm = {
        "profile_id": "fdm_3d_printing",
        "process_name": "FDM / FFF 3D Printing",
        "summary": "Additive extrusion process governed by nozzle orifice diameter, layer bonding anisotropy, XY clearance, and bridging/overhang limits.",
        "nozzle_tradeoff_table": [
            {
                "nozzle_mm": 0.2,
                "extrusion_width_mm": 0.22,
                "recommended_layer_height_mm": 0.10,
                "min_wall_mm": 0.65,
                "min_feature_mm": 0.40,
                "xy_clearance_press_mm": 0.08,
                "xy_clearance_slip_mm": 0.15,
                "xy_clearance_loose_mm": 0.25,
                "hole_comp_dia_mm": 0.10,
                "max_overhang_deg": 50,
                "speed_relative": "0.25x (very slow, ultra-fine text & thin grilles)",
                "best_for": "Micro-details, small gears (<M0.8), fine nameplate text, thin snap tabs",
            },
            {
                "nozzle_mm": 0.4,
                "extrusion_width_mm": 0.45,
                "recommended_layer_height_mm": 0.20,
                "min_wall_mm": 1.20,
                "min_feature_mm": 0.80,
                "xy_clearance_press_mm": 0.10,
                "xy_clearance_slip_mm": 0.22,
                "xy_clearance_loose_mm": 0.35,
                "hole_comp_dia_mm": 0.15,
                "max_overhang_deg": 45,
                "speed_relative": "1.0x (balanced standard)",
                "best_for": "Functional enclosures, microphone bodies/yokes, everyday brackets, M3-M6 bosses",
            },
            {
                "nozzle_mm": 0.6,
                "extrusion_width_mm": 0.65,
                "recommended_layer_height_mm": 0.30,
                "min_wall_mm": 1.80,
                "min_feature_mm": 1.20,
                "xy_clearance_press_mm": 0.15,
                "xy_clearance_slip_mm": 0.30,
                "xy_clearance_loose_mm": 0.45,
                "hole_comp_dia_mm": 0.25,
                "max_overhang_deg": 40,
                "speed_relative": "2.0x (fast, strong inter-layer bonding)",
                "best_for": "Structural stands, weighted bases, CF/GF composite filaments (prevents clogging)",
            },
            {
                "nozzle_mm": 0.8,
                "extrusion_width_mm": 0.88,
                "recommended_layer_height_mm": 0.40,
                "min_wall_mm": 2.40,
                "min_feature_mm": 1.60,
                "xy_clearance_press_mm": 0.20,
                "xy_clearance_slip_mm": 0.40,
                "xy_clearance_loose_mm": 0.55,
                "hole_comp_dia_mm": 0.35,
                "max_overhang_deg": 35,
                "speed_relative": "3.2x (draft / heavy structural)",
                "best_for": "Large housings, jigs, heavy weighted bases, rapid mass-blocking",
            },
        ],
        "known_printers": {
            "bambu lab x1c": {"build_volume_mm": [256, 256, 256], "default_nozzle_mm": 0.4, "chamber": "enclosed_active_fan", "max_nozzle_c": 300},
            "bambu lab p1s": {"build_volume_mm": [256, 256, 256], "default_nozzle_mm": 0.4, "chamber": "enclosed", "max_nozzle_c": 300},
            "bambu lab a1": {"build_volume_mm": [256, 256, 256], "default_nozzle_mm": 0.4, "chamber": "open", "max_nozzle_c": 300},
            "prusa mk4": {"build_volume_mm": [250, 210, 220], "default_nozzle_mm": 0.4, "chamber": "open", "max_nozzle_c": 290},
            "prusa core one": {"build_volume_mm": [250, 220, 270], "default_nozzle_mm": 0.4, "chamber": "enclosed", "max_nozzle_c": 290},
            "voron 2.4": {"build_volume_mm": [300, 300, 280], "default_nozzle_mm": 0.4, "chamber": "enclosed", "max_nozzle_c": 300},
            "creality k1": {"build_volume_mm": [220, 220, 250], "default_nozzle_mm": 0.4, "chamber": "enclosed", "max_nozzle_c": 300},
            "ender 3": {"build_volume_mm": [220, 220, 250], "default_nozzle_mm": 0.4, "chamber": "open", "max_nozzle_c": 260},
        },
        "material_notes": {
            "PLA": "Minimal warp (0.2-0.3%), rigid, brittle under snap load, low HDT (~55C).",
            "PETG": "Higher toughness, minor stringing, HDT ~70-75C; add +0.05mm XY clearance over PLA.",
            "ABS/ASA": "Requires enclosed chamber, ~0.6-0.8% shrinkage compensation on large bases, acetone/vapor smoothable.",
            "PA-CF": "Requires >= 0.6 mm hardened steel nozzle; high stiffness & HDT, minimal creep.",
        },
        "cad_rules": [
            "Shell wall >= 3 perimeters (2.4-3.0mm robust, >= 1.2mm absolute min on 0.4mm nozzle).",
            "Vertical bore shrinkage: model slip-fit printed bores +0.15..+0.30 mm over nominal pin diameter.",
            "Teardrop / 45deg chamfer top of horizontal Ø6 mm+ holes when printed horizontally to avoid sag.",
            "Split tall assemblies at mating flanges or socket joints rather than printing >45deg overhangs with messy supports.",
        ],
        "clarifying_questions": [
            "What printer model & nozzle size (0.2 / 0.4 / 0.6 / 0.8 mm) will you slice for?",
            "Which filament (PLA, PETG, ABS/ASA, PA-CF) and do you prefer hardware-free snap fits or M3/M4 brass heat-set inserts?",
        ],
    }

    sla = {
        "profile_id": "sla_resin",
        "process_name": "SLA / MSLA Photopolymer Resin",
        "summary": "High-resolution vat polymerization for smooth cosmetic grilles, micro-textures, and tight fit housings.",
        "rules": {
            "min_wall_mm": 0.8,
            "xy_clearance_mm": 0.15,
            "drain_hole_min_mm": 3.0,
            "layer_height_mm": 0.05,
        },
        "cad_rules": [
            "Every hollow cavity must include >= 3.0 mm drain/vent holes to avoid cupping suction forces.",
            "Standardize XY clearance around 0.12-0.20 mm; avoid sharp thin knife-edges < 0.6 mm.",
        ],
    }

    cnc = {
        "profile_id": "cnc_3axis",
        "process_name": "3-Axis CNC Milling",
        "summary": "Subtractive endmill machining constrained by cutter radius, L/D flute reach, setup count, and minimum wall rigidity.",
        "rules": {
            "min_wall_metal_mm": 1.0,
            "min_wall_plastic_mm": 1.5,
            "internal_corner_radius_factor": "1.05 * tool_radius (avoid exact tool radius to eliminate chatter)",
            "max_pocket_depth_ratio": 4.0,
            "standard_tap_depth": ">= 1.5 * D in Aluminum, >= 1.0 * D in Steel",
        },
        "cad_rules": [
            "Use HoleWizard5 ISO tapped/counterbore sizes; replace impossible sharp inner corners with generous corner fillets.",
            "Keep pocket depths <= 4x endmill diameter and minimize setups via datum planes aligned to Z-axis tool approach.",
        ],
    }

    sheet_metal = {
        "profile_id": "sheet_metal",
        "process_name": "Sheet Metal Laser + Press Brake",
        "summary": "Flat-pattern laser/punch blanking followed by press-brake V-die bending governed by K-factor and minimum bend reliefs.",
        "rules": {
            "min_bend_radius": "1.0 * T (Steel/5052 Al), 1.5 * T (6061-T6 Al)",
            "min_hole_to_edge_mm": "2.0 * T",
            "min_hole_to_bend_mm": "2.5 * T + bend_radius",
            "typical_k_factor": 0.44,
        },
        "cad_rules": [
            "Maintain >= 2.5*T + R distance from holes/slots to bend tangent lines to prevent oval distortion.",
            "Verify flat pattern unfolds cleanly with zero overlapping flanges before STEP/DXF export.",
        ],
    }

    return [
        ("fdm_3d_printing", fdm["process_name"], ["fdm", "3d", "print", "printing", "printer", "pla", "petg", "abs", "nozzle", "filament", "slicer"], fdm, "builtin://manufacturing/fdm_3d_printing"),
        ("sla_resin", sla["process_name"], ["sla", "msla", "resin", "photopolymer", "dlp"], sla, "builtin://manufacturing/sla_resin"),
        ("cnc_3axis", cnc["process_name"], ["cnc", "mill", "milling", "machining", "aluminum", "brass", "3axis"], cnc, "builtin://manufacturing/cnc_3axis"),
        ("sheet_metal", sheet_metal["process_name"], ["sheet", "metal", "brake", "bend", "flange", "laser", "enclosure"], sheet_metal, "builtin://manufacturing/sheet_metal"),
    ]


def _joint_classification_policy() -> dict[str, str]:
    """Canonical rules distinguishing bonded, threaded/fastened, and kinematic joints."""
    return {
        "fixed_bonded": (
            "Allowed for static glued, adhered, or elastomer-bonded parts (e.g., emblem badges, "
            "anti-slip rubber feet, potted acoustic liners). Mate with Coincident/Distance/Concentric (0 DOF)."
        ),
        "fastened_threaded": (
            "Required for structural bolted, screwed, or threaded joints. Must include real threaded hardware, "
            "clearance/tapped holes, and washers/collars (hole_wizard + create_thread + fastener solids) — never fake unthreaded pins."
        ),
        "kinematic_moving": (
            "Required for pivoting, sliding, or rotating joints (e.g., yoke-to-body tilt pivot, lock collar, "
            "rotary dial). Must preserve true DOFs via Concentric + limit_angle / limit_distance with NO Parallel lock freezing motion."
        ),
    }


def _dual_gate_protocol() -> dict[str, Any]:
    """Dual-Gate Industrial+Mechanical rules baked into consult_engineering_brain for zero-prompt builds."""
    return {
        "outer_aesthetic_envelope_and_internal_core": (
            "NEVER simplify sculpted silhouettes, arched pedestals, revolved stepped skirts, flared trim collars, "
            "buttons/knobs, or fluted grilles into plain cylinders/boxes to pass DFM. Preserve the sculpted outer "
            "envelope and carve styling flutes/grooves/recesses (<= 1.0 mm deep) into thicker structural walls "
            "(e.g., 3.5 mm shell wall - 1.0 mm styling flute = 2.5 mm solid web >= 2.4 mm FDM min) so BOTH "
            "industrial aesthetics AND DFM pass simultaneously."
        ),
        "mandatory_named_face_mating": (
            "During part creation while each part is active alone, tag all functional interface faces/bores via "
            "name_face_by_ray (e.g., PivotBore, SeatingFace, SpigotFace, CounterboreSeat). In assembly, mate "
            "deterministically via add_mate_by_entity_name (including standard planes like 'Right Plane@MicBody-1') "
            "instead of fragile post-insertion ray-selection retry loops."
        ),
        "mandatory_subassembly_decomposition": (
            "Any complex assembly (>8 parts or multi-subsystem mechanisms such as chassis + drive + moving linkages) "
            "MUST be decomposed into modular sub-assemblies (e.g., rigid chassis sub-assembly, drive sub-assembly, "
            "articulating linkage sub-assembly), verified individually (visual + GetWhatsWrong == 0), then assembled "
            "at the top level using execute_solidworks_batch, Transform2 reference poses (transform_matrix / rotation_deg), "
            "and set_component_solving(flexible=True) for moving/articulating sub-assemblies."
        ),
        "recommended_named_faces": ["PivotBore", "SeatingFace", "SpigotFace", "CounterboreSeat", "ShoulderFace"],
        "dual_score_acceptance_gate": {
            "mechanical_gate": [
                "audit_step_file returns 0 RED findings (BREP-001 watertight, ASM-INTERF-001 zero interference, ASM-FASTENER-001 real threaded hardware, DFM-WALL-001 compliant)",
                "Actual threaded hardware (hole_wizard + create_thread) on fastened_threaded joints",
                "True kinematic DOFs (Concentric + limit_angle/limit_distance, NO Parallel lock) on kinematic_moving joints",
                "0 mate errors and 0 GetWhatsWrong items",
            ],
            "aesthetic_and_inspection_gate": [
                "Multi-view capture_solidworks_visual comparison against reference photo silhouette & mechanical details",
                "Internal cross-section inspection via capture_section_view",
                "Exploded assembly separation inspection via capture_exploded_view",
            ],
        },
    }


def _seed_playbooks() -> list[tuple[str, str, list[str], dict[str, Any]]]:
    sw_playbook = {
        "playbook_id": "solidworks_design_intent_playbook",
        "version": "0.9.5",
        "title": "SolidWorks Design-Intent & v0.9.5 Zero-Bias Autonomous Dual-Gate Playbook",
        "keywords": ["solidworks", "sketch", "mates", "fillet", "shell", "assembly", "design", "intent", "section", "exploded", "thread", "named", "aesthetic", "autonomy", "step"],
        "joint_classification_policy": _joint_classification_policy(),
        "dual_gate_protocol": _dual_gate_protocol(),
        "native_mcp_only": NATIVE_MCP_ONLY_DIRECTIVE,
        "rules": [
            "0. ZERO-BIAS CLARIFY-FIRST & NATIVE MCP GATE: When must_clarify_first=True (process or scale/size or functional-vs-display unstated), STOP and ask the user those 2-3 clarifying questions BEFORE calling any SolidWorks CAD creation tools. Always " + NATIVE_MCP_ONLY_DIRECTIVE,
            "1. MANDATORY UNDERSTAND-BEFORE-CAD GATE: Before sketching from any prompt or reference photo, inspect cached teardowns via consult_engineering_brain or research real-world parts, dimensions, and physics online if uncached (needs_web_research=True -> cache_engineering_knowledge BEFORE modeling), and declare a Joint & DOF Table first.",
            "2. OUTER AESTHETIC ENVELOPE + INTERNAL MECHANICAL CORE: NEVER simplify sculpted silhouettes, dual-leg arches, revolved stepped skirts, flared trim collars, recessed control buttons, or fluted grilles into plain cylinders/boxes to pass DFM. Instead carve <= 1.0 mm styling flutes/grooves into thicker walls (e.g. 3.5 mm wall minus 1.0 mm flute leaves >= 2.5 mm solid web) so BOTH industrial aesthetics and DFM pass.",
            "3. NUANCED JOINT CLASSIFICATION & COTS STEP IMPORT: Classify every mate interface explicitly as fixed_bonded, fastened_threaded (import real COTS hardware STEP models like McMaster bolts/bearings/jacks via import_step_component or model threaded fasteners via hole_wizard + create_thread), or kinematic_moving (true 1-DOF revolute Concentric + limit_angle or sliding limit_distance with NO Parallel lock freezing motion).",
            "4. MANDATORY NAMED-FACE MATING: Tag every functional interface face/bore via name_face_by_ray (e.g. PivotBore, SeatingFace, SpigotFace) while building each part alone, and mate deterministically in assembly via add_mate_by_entity_name (including standard planes like 'Right Plane@MicBody-1') to prevent ray-selection retry loops.",
            "5. DATUM-FIRST & 100% FULLY DEFINED SKETCHES (GetConstrainedStatus == 3): Align vertical parts on 'Top Plane', center around Origin (0,0,0), set sk.AddToDB = false before constraints/dims, assert constrained_status == 3, and apply HoleWizard5 & create_thread before silent FeatureFillet3 / InsertFeatureChamfer.",
            "6. PROCESS-AWARE MANUFACTURABILITY POLICY: Do NOT assume FDM 3D printing unless specified by the user; when a process (FDM, SLA, CNC, sheet_metal) IS specified, apply only that process's DFM rules (audit_step_file(..., manufacturing_process=...)), explicitly flag incompatible parts, and ALWAYS fail closed on BREP-001 non-watertight solids.",
            "7. DUAL-SCORE ACCEPTANCE GATE: An assembly is NEVER complete until BOTH gates pass: (a) Mechanical/STEP audit with 0 RED findings, real threaded fasteners, true moving DOFs, 0 mate errors, and 0 What's Wrong; AND (b) Visual silhouette comparison against any reference image via capture_solidworks_visual plus capture_section_view and capture_exploded_view inspection.",
            "8. MANDATORY SUB-ASSEMBLY DECOMPOSITION (>8 PARTS OR MULTI-SUBSYSTEM): Any complex assembly (>8 parts or multi-subsystem mechanisms like chassis + drive + moving linkages) MUST be decomposed into modular sub-assemblies (e.g., rigid chassis sub-assembly, drive sub-assembly, articulating linkage sub-assembly), verified individually (visual + GetWhatsWrong == 0), then assembled at the top level using execute_solidworks_batch, Transform2 reference poses (transform_matrix / rotation_deg), and set_component_solving(flexible=True) for moving sub-assemblies.",
        ],
    }
    return [(sw_playbook["playbook_id"], sw_playbook["title"], sw_playbook["keywords"], sw_playbook)]


class EngineeringBrainStore:
    """Persistent DuckDB store for anatomy cards, manufacturing profiles, SW playbooks, and learned recipes."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        if db_path is None:
            resolved = str(default_brain_db_path())
        elif str(db_path) == ":memory:":
            resolved = ":memory:"
        else:
            resolved = str(Path(db_path))

        self.db_path = resolved
        if resolved != ":memory:":
            Path(resolved).parent.mkdir(parents=True, exist_ok=True)
        self._conn = duckdb.connect(resolved)
        self._init_schema()
        self.ensure_seeded()

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS anatomy_cards (
                card_id VARCHAR PRIMARY KEY,
                title VARCHAR NOT NULL,
                category VARCHAR NOT NULL,
                keywords_json VARCHAR NOT NULL,
                payload_json VARCHAR NOT NULL,
                source_url VARCHAR,
                updated_at TIMESTAMP NOT NULL
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS manufacturing_profiles (
                profile_id VARCHAR PRIMARY KEY,
                process_name VARCHAR NOT NULL,
                keywords_json VARCHAR NOT NULL,
                payload_json VARCHAR NOT NULL,
                source_url VARCHAR,
                updated_at TIMESTAMP NOT NULL
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS solidworks_playbooks (
                playbook_id VARCHAR PRIMARY KEY,
                title VARCHAR NOT NULL,
                keywords_json VARCHAR NOT NULL,
                payload_json VARCHAR NOT NULL,
                updated_at TIMESTAMP NOT NULL
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS verified_recipes (
                recipe_id VARCHAR PRIMARY KEY,
                title VARCHAR NOT NULL,
                keywords_json VARCHAR NOT NULL,
                payload_json VARCHAR NOT NULL,
                source_url VARCHAR,
                updated_at TIMESTAMP NOT NULL
            )
            """
        )

    def ensure_seeded(self) -> None:
        """Populate built-in domain cards/profiles/playbooks idempotently without overwriting user edits."""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        for cid, title, cat, kws, payload, src in _seed_anatomy_cards():
            self._conn.execute(
                """
                INSERT INTO anatomy_cards (card_id, title, category, keywords_json, payload_json, source_url, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(card_id) DO UPDATE SET
                    title = excluded.title,
                    category = excluded.category,
                    keywords_json = excluded.keywords_json,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                WHERE anatomy_cards.source_url LIKE 'builtin://%'
                """,
                [cid, title, cat, json.dumps(kws), json.dumps(payload), src, now],
            )
        for pid, pname, kws, payload, src in _seed_manufacturing_profiles():
            self._conn.execute(
                """
                INSERT INTO manufacturing_profiles (profile_id, process_name, keywords_json, payload_json, source_url, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(profile_id) DO NOTHING
                """,
                [pid, pname, json.dumps(kws), json.dumps(payload), src, now],
            )
        for pb_id, title, kws, payload in _seed_playbooks():
            self._conn.execute(
                """
                INSERT INTO solidworks_playbooks (playbook_id, title, keywords_json, payload_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(playbook_id) DO UPDATE SET
                    title = excluded.title,
                    keywords_json = excluded.keywords_json,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                [pb_id, title, json.dumps(kws), json.dumps(payload), now],
            )

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "EngineeringBrainStore":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def _load_anatomy_docs(self) -> list[tuple[str, str, dict[str, Any]]]:
        rows = self._conn.execute(
            "SELECT card_id, title, category, keywords_json, payload_json FROM anatomy_cards"
        ).fetchall()
        out: list[tuple[str, str, dict[str, Any]]] = []
        for cid, title, cat, kw_json, p_json in rows:
            kws = " ".join(json.loads(kw_json))
            payload = json.loads(p_json)
            raw_searchable = f"{cid} {title} {title} {cat} {kws} {kws} {payload.get('summary', '')}"
            out.append((cid, _strip_stopwords(raw_searchable), payload))
        return out

    def _load_process_docs(self) -> list[tuple[str, str, dict[str, Any]]]:
        rows = self._conn.execute(
            "SELECT profile_id, process_name, keywords_json, payload_json FROM manufacturing_profiles"
        ).fetchall()
        out: list[tuple[str, str, dict[str, Any]]] = []
        for pid, pname, kw_json, p_json in rows:
            kws = " ".join(json.loads(kw_json))
            payload = json.loads(p_json)
            searchable = f"{pid} {pname} {pname} {kws} {kws} {payload.get('summary', '')}"
            out.append((pid, searchable, payload))
        return out

    def _load_recipe_docs(self) -> list[tuple[str, str, dict[str, Any]]]:
        rows = self._conn.execute(
            "SELECT recipe_id, title, keywords_json, payload_json, source_url FROM verified_recipes"
        ).fetchall()
        out: list[tuple[str, str, dict[str, Any]]] = []
        for rid, title, kw_json, p_json, src in rows:
            kws = " ".join(json.loads(kw_json))
            payload = json.loads(p_json)
            if src and "source_url" not in payload:
                payload["source_url"] = src
            searchable = f"{rid} {title} {title} {kws} {kws} {json.dumps(payload)}"
            out.append((rid, searchable, payload))
        return out

    def consult(
        self,
        request: str,
        *,
        manufacturing_process: str | None = None,
        machine_name: str | None = None,
        nozzle_mm: float | None = None,
        material: str | None = None,
    ) -> EngineeringConsultation:
        """Consult the DuckDB Engineering Brain for anatomy, DFM/printer trade-offs, and SolidWorks rules."""
        req_text = request.strip()
        if not req_text:
            raise ValueError("request must not be empty.")

        needs_web = False
        reasons: list[str] = []
        queries: list[str] = []
        clarifying: list[str] = []

        # 1. Anatomy Card Lookup (strip generic CAD/prompt stopwords so minimal prompts never false-match)
        anatomy_docs = self._load_anatomy_docs()
        anatomy_query = _strip_stopwords(req_text)
        anatomy_hits = _bm25_rank(anatomy_query, anatomy_docs, min_score=0.35) if anatomy_query else []
        matched_id: str | None = None
        anatomy_card: dict[str, Any] | None = None
        if anatomy_hits:
            matched_id = anatomy_hits[0][1]
            anatomy_card = anatomy_hits[0][2]
            clarifying.extend(anatomy_card.get("clarifying_questions", []))
        else:
            needs_web = True
            reasons.append(f"No built-in or cached anatomy card matched '{req_text}'.")
            queries.append(f"{req_text} mechanical teardown CAD dimensions subassemblies")

        # 2. Manufacturing Profile Resolution (explicit param -> request inference -> FDM default for printing)
        proc_query = " ".join(
            p for p in [manufacturing_process or "", req_text, material or "", machine_name or ""] if p
        )
        proc_docs = self._load_process_docs()
        proc_hits = _bm25_rank(proc_query, proc_docs, min_score=0.25)
        proc_id: str | None = None
        proc_payload: dict[str, Any] | None = None
        if manufacturing_process:
            # Explicit match preference
            explicit_hits = _bm25_rank(manufacturing_process, proc_docs, min_score=0.1)
            if explicit_hits:
                proc_id = explicit_hits[0][1]
                proc_payload = explicit_hits[0][2]
        if proc_payload is None and proc_hits:
            proc_id = proc_hits[0][1]
            proc_payload = proc_hits[0][2]
        if proc_payload is None and (nozzle_mm is not None or machine_name is not None):
            # Nozzle or printer name implies FDM 3D printing
            for pid, _s, pl in proc_docs:
                if pid == "fdm_3d_printing":
                    proc_id, proc_payload = pid, pl
                    break

        nozzle_table: list[dict[str, Any]] = []
        selected_nozzle: dict[str, Any] | None = None
        if proc_payload is not None:
            nozzle_table = list(proc_payload.get("nozzle_tradeoff_table", []))
            if nozzle_mm is not None and nozzle_table:
                selected_nozzle = min(
                    nozzle_table,
                    key=lambda row: abs(float(row["nozzle_mm"]) - float(nozzle_mm)),
                )
            for q in proc_payload.get("clarifying_questions", []):
                if q not in clarifying:
                    clarifying.append(q)

        # 3. Printer / Machine Lookup (built-in known_printers OR cached in verified_recipes)
        cached_machine: dict[str, Any] | None = None
        if machine_name and machine_name.strip():
            norm_m = machine_name.strip().lower()
            if proc_payload and isinstance(proc_payload.get("known_printers"), dict):
                for k, spec in proc_payload["known_printers"].items():
                    if k in norm_m or norm_m in k:
                        cached_machine = {"printer_name": k, **spec, "source": "builtin"}
                        break
            if cached_machine is None:
                recipe_hits_m = _bm25_rank(machine_name, self._load_recipe_docs(), min_score=0.35)
                for _sc, _rid, r_pl in recipe_hits_m:
                    if r_pl.get("kind") == "printer":
                        cached_machine = r_pl
                        break
            if cached_machine is None:
                needs_web = True
                reasons.append(f"Printer/machine '{machine_name}' is not in local built-in specs or DuckDB cache.")
                queries.append(f"{machine_name} build volume max nozzle diameter print specs")

        # 4. Playbook & Verified Recipes
        pb_row = self._conn.execute(
            "SELECT payload_json FROM solidworks_playbooks ORDER BY playbook_id LIMIT 1"
        ).fetchone()
        playbook = json.loads(pb_row[0]) if pb_row else {}

        recipe_hits = _bm25_rank(f"{req_text} {manufacturing_process or ''} {material or ''}", self._load_recipe_docs(), min_score=0.25)
        verified_recipes = [pl for _sc, _rid, pl in recipe_hits[:5]]

        # 5. Understand-Before-CAD Gate & Joint/DOF Table
        joint_table = list(anatomy_card.get("joint_and_dof_table", [])) if anatomy_card else []
        understand_gate: dict[str, Any] = {
            "gate_required": True,
            "status": "web_research_required" if needs_web else "ready_from_brain",
            "must_declare_before_cad": [
                "real_world_teardown_and_internal_parts",
                "governing_physics_and_loads",
                "joint_and_dof_table",
            ],
            "mandatory_signoff_views": ["isometric", "front", "right", "top", "capture_section_view", "capture_exploded_view"],
            "joint_table_populated": bool(joint_table),
        }

        # 6. Process-Aware Manufacturability Policy (never assume 3D printing unless specified)
        non_process_parts: list[dict[str, str]] = []
        recommended_min_wall: float | None = None
        skip_cnc_corner_checks = False
        if proc_id == "fdm_3d_printing":
            skip_cnc_corner_checks = True
            recommended_min_wall = float(selected_nozzle["min_wall_mm"]) if selected_nozzle else 1.2
        elif proc_id == "sla_resin":
            skip_cnc_corner_checks = True
            recommended_min_wall = 0.8
        elif proc_id == "sheet_metal":
            skip_cnc_corner_checks = True
            recommended_min_wall = 0.8
        elif proc_id == "cnc_3axis":
            recommended_min_wall = 1.0

        if proc_id and anatomy_card:
            for part in anatomy_card.get("parts", []):
                compat = part.get("process_compatibility", {})
                if isinstance(compat, dict) and proc_id in compat:
                    non_process_parts.append(
                        {
                            "part_name": str(part.get("name", "unknown")),
                            "reason": str(compat[proc_id]),
                            "sourcing": "cots_or_secondary_process",
                        }
                    )
                if proc_id in ("fdm_3d_printing", "sla_resin"):
                    for hw in part.get("cots_hardware_required", []):
                        non_process_parts.append(
                            {
                                "part_name": str(part.get("name", "unknown")),
                                "reason": f"Requires COTS hardware not printable via {proc_id}: {hw}",
                                "sourcing": "cots_metal_hardware",
                            }
                        )
        elif proc_id in ("fdm_3d_printing", "sla_resin"):
            non_process_parts.append(
                {
                    "part_name": "COTS_Fasteners_And_Specialty_Hardware",
                    "reason": f"Metal screws, inserts, woven wire mesh, rubber pads, and steel ballast cannot be printed in {proc_id}; source separately.",
                    "sourcing": "cots_or_secondary_process",
                }
            )

        proc_flags: dict[str, Any] = {
            "process_specified": proc_id is not None,
            "process_assumed": False,
            "active_process": proc_id,
            "policy": (
                f"Apply DFM rules strictly for '{proc_id}' and flag incompatible/COTS parts."
                if proc_id
                else "Process not specified — do NOT assume 3D printing; ask user or inspect material intent first."
            ),
            "brep_watertight_fail_closed": True,
            "skip_cnc_endmill_corner_checks": skip_cnc_corner_checks,
            "recommended_audit_kwargs": (
                {
                    "manufacturing_process": proc_id,
                    **({"min_wall_mm": recommended_min_wall} if recommended_min_wall is not None else {}),
                }
                if proc_id
                else {"manufacturing_process": None}
            ),
            "non_process_parts": non_process_parts,
        }

        has_process = proc_id is not None
        has_scale = bool(_SIZE_SPEC_RE.search(req_text))
        has_intent = bool(_INTENT_SPEC_RE.search(req_text))
        must_clarify = not (has_process and has_scale and has_intent)

        concise_questions: list[str] = []
        if not has_process:
            concise_questions.append(
                "How will this part/assembly be manufactured and in what material (e.g., FDM 3D printing in PETG/PLA, SLA resin, CNC aluminum, or sheet metal)?"
            )
        if not has_scale:
            concise_questions.append(
                "What target scale or overall envelope size should I design to (e.g., full 1:1 scale or key dimensions in mm)?"
            )
        if not has_intent:
            concise_questions.append(
                "Should it be fully functional (moving joints, real hardware/fasteners, internal clearances) or primarily a visual/display model?"
            )
        if len(concise_questions) == 1:
            # Ensure 2-3 concise questions when clarification is triggered (or product-specific detail)
            for extra_q in clarifying:
                if extra_q not in concise_questions:
                    concise_questions.append(extra_q)
                    if len(concise_questions) >= 2:
                        break
        final_clarifying = concise_questions[:3] if must_clarify else clarifying[:3]

        return EngineeringConsultation(
            request=req_text,
            matched_anatomy_id=matched_id,
            anatomy_card=anatomy_card,
            manufacturing_process=proc_id,
            manufacturing_profile=proc_payload,
            selected_nozzle_mm=nozzle_mm,
            selected_nozzle_spec=selected_nozzle,
            nozzle_tradeoff_table=nozzle_table,
            machine_name=machine_name,
            cached_machine_spec=cached_machine,
            solidworks_playbook=playbook,
            verified_recipes=verified_recipes,
            understand_before_cad_gate=understand_gate,
            joint_and_dof_table=joint_table,
            joint_classification_policy=playbook.get("joint_classification_policy") or _joint_classification_policy(),
            process_manufacturability_flags=proc_flags,
            dual_gate_protocol=playbook.get("dual_gate_protocol") or _dual_gate_protocol(),
            must_clarify_first=must_clarify,
            must_clarify_instruction=(
                MUST_CLARIFY_INSTRUCTION
                if must_clarify
                else "Process, scale, and functional/display specs provided; proceed via native swd-mcp MCP tools."
            ),
            native_mcp_only=NATIVE_MCP_ONLY_DIRECTIVE,
            web_research_instruction=WEB_RESEARCH_INSTRUCTION if needs_web else "",
            needs_web_research=needs_web,
            research_reasons=reasons,
            suggested_web_queries=queries,
            clarifying_questions=final_clarifying,
        )

    def cache_knowledge(
        self,
        kind: BrainRecordKind,
        key: str,
        payload: dict[str, Any],
        *,
        source_url: str | None = None,
    ) -> CacheWriteResult:
        """Persist a web-learned printer spec, anatomy card, playbook, or verified recipe in DuckDB."""
        rec_id = re.sub(r"[^a-z0-9_]+", "_", key.strip().lower()).strip("_")
        if not rec_id:
            raise ValueError("key must contain alphanumeric characters.")

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        enriched = dict(payload)
        enriched.setdefault("kind", kind)
        title = str(enriched.get("title") or enriched.get("process_name") or key.strip())
        kws_raw = enriched.get("keywords")
        if isinstance(kws_raw, list) and kws_raw:
            kws = [str(x).lower() for x in kws_raw]
        else:
            kws = sorted(set(_tokenize(f"{key} {title} {kind}")))
        kw_json = json.dumps(kws)
        pl_json = json.dumps(enriched)

        if kind in ("anatomy", "anatomy_card"):
            cat = str(enriched.get("category") or "learned_anatomy")
            self._conn.execute(
                """
                INSERT INTO anatomy_cards (card_id, title, category, keywords_json, payload_json, source_url, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(card_id) DO UPDATE SET
                    title = excluded.title,
                    category = excluded.category,
                    keywords_json = excluded.keywords_json,
                    payload_json = excluded.payload_json,
                    source_url = excluded.source_url,
                    updated_at = excluded.updated_at
                """,
                [rec_id, title, cat, kw_json, pl_json, source_url, now],
            )
            table = "anatomy_cards"
        elif kind == "manufacturing_profile":
            self._conn.execute(
                """
                INSERT INTO manufacturing_profiles (profile_id, process_name, keywords_json, payload_json, source_url, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(profile_id) DO UPDATE SET
                    process_name = excluded.process_name,
                    keywords_json = excluded.keywords_json,
                    payload_json = excluded.payload_json,
                    source_url = excluded.source_url,
                    updated_at = excluded.updated_at
                """,
                [rec_id, title, kw_json, pl_json, source_url, now],
            )
            table = "manufacturing_profiles"
        elif kind == "playbook":
            self._conn.execute(
                """
                INSERT INTO solidworks_playbooks (playbook_id, title, keywords_json, payload_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(playbook_id) DO UPDATE SET
                    title = excluded.title,
                    keywords_json = excluded.keywords_json,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                [rec_id, title, kw_json, pl_json, now],
            )
            table = "solidworks_playbooks"
        else:
            # "printer", "recipe", "verified_recipe"
            self._conn.execute(
                """
                INSERT INTO verified_recipes (recipe_id, title, keywords_json, payload_json, source_url, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(recipe_id) DO UPDATE SET
                    title = excluded.title,
                    keywords_json = excluded.keywords_json,
                    payload_json = excluded.payload_json,
                    source_url = excluded.source_url,
                    updated_at = excluded.updated_at
                """,
                [rec_id, title, kw_json, pl_json, source_url, now],
            )
            table = "verified_recipes"

        return CacheWriteResult(
            table=table,
            record_id=rec_id,
            kind=kind,
            source_url=source_url,
            db_path=self.db_path,
        )
