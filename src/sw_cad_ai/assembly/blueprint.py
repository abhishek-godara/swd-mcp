"""Hierarchical Assembly Blueprint Planner for multi-part SolidWorks mechanisms."""

from graphlib import TopologicalSorter
from typing import Any, Literal

from pydantic import BaseModel, Field

from sw_cad_ai.advisor.advisor import (
    GlobalVariableSpec,
    MentorMode,
    _render_equations_text,
    _solve_equations,
)
from sw_cad_ai.knowledge.store import KnowledgeStore


class BomItem(BaseModel):
    """Single part or COTS hardware item in the hierarchical assembly BOM."""

    part_id: str
    name: str
    category: Literal["custom", "cots_hardware"]
    subsystem: str
    quantity: int = 1
    functional_role: str
    material_or_spec: str
    grounded: bool = False
    driven_by_variables: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)


class MateContract(BaseModel):
    """Explicit Part A <-> Part B interface, mate, fit, and chamfer specification."""

    contract_id: str
    part_a: str
    part_b: str
    mate_type: str
    interface_feature: str
    fit_or_clearance: str
    chamfer_lead_in: str = "0.5 mm x 45 deg"
    driven_by_variables: list[str] = Field(default_factory=list)
    notes: str = ""


class BuildOrderStep(BaseModel):
    """Topologically ordered assembly build step."""

    order: int
    part_id: str
    category: Literal["custom", "cots_hardware"]
    subsystem: str
    action: str
    prerequisite_parts: list[str] = Field(default_factory=list)


class AssemblyBlueprint(BaseModel):
    """Hierarchical multi-part assembly blueprint with shared skeleton & mate contracts."""

    assembly_name: str
    mechanism_archetype: str
    mode: MentorMode
    target_process: str
    master_skeleton_sketch: str
    subsystems: list[str] = Field(default_factory=list)
    custom_bom: list[BomItem] = Field(default_factory=list)
    cots_hardware_bom: list[BomItem] = Field(default_factory=list)
    shared_global_variables: list[GlobalVariableSpec] = Field(default_factory=list)
    shared_equations_text: str
    cross_part_propagation_map: dict[str, list[str]] = Field(default_factory=dict)
    mate_contracts: list[MateContract] = Field(default_factory=list)
    topological_build_order: list[BuildOrderStep] = Field(default_factory=list)
    subassembly_rule_enforced: bool = False
    subassembly_policy: str = ""
    subassembly_decomposition_plan: list[dict[str, Any]] = Field(default_factory=list)
    assumptions_log: list[str] = Field(default_factory=list)
    rag_citations: list[dict[str, Any]] = Field(default_factory=list)


def _classify_mechanism_archetype(request: str) -> str:
    lower = request.lower()
    if any(k in lower for k in ("folding chair", "scissor", "folding", "recliner", "stool linkage")):
        return "folding_chair"
    if any(k in lower for k in ("smartbird", "flapping", "ornithopter", "wing drive", "flapping-wing")):
        return "flapping_wing"
    if any(k in lower for k in ("gearbox", "planetary", "spur gear", "reduction", "transmission")):
        return "gearbox_drive"
    if any(k in lower for k in ("gripper", "finger", "robot arm", "4-bar", "four-bar", "linkage")):
        return "articulated_linkage"
    return "general_multi_part_mechanism"


def _topological_sort_bom(items: list[BomItem]) -> list[BuildOrderStep]:
    """Compute a deterministic topological build order respecting part dependencies."""
    by_id = {item.part_id: item for item in items}
    sorter: TopologicalSorter[str] = TopologicalSorter()
    for item in items:
        valid_deps = [d for d in item.depends_on if d in by_id and d != item.part_id]
        sorter.add(item.part_id, *valid_deps)

    ordered_ids = list(sorter.static_order())
    steps: list[BuildOrderStep] = []
    for idx, pid in enumerate(ordered_ids, start=1):
        item = by_id[pid]
        if item.grounded:
            action = f"Insert grounded datum part '{item.name}' at Assembly Origin and lock Fixed."
        elif item.category == "cots_hardware":
            action = f"Insert COTS '{item.name}' ({item.material_or_spec}) and mate to {', '.join(item.depends_on) or 'datum'}."
        else:
            action = f"Model '{item.name}' linked to Master Skeleton variables ({', '.join(item.driven_by_variables) or 'envelope'}) and mate."
        steps.append(
            BuildOrderStep(
                order=idx,
                part_id=pid,
                category=item.category,
                subsystem=item.subsystem,
                action=action,
                prerequisite_parts=[d for d in item.depends_on if d in by_id],
            )
        )
    return steps


def _build_propagation_map(
    variables: list[GlobalVariableSpec],
    bom: list[BomItem],
) -> dict[str, list[str]]:
    """Map each independent driver variable to all dependent equations and parts."""
    dependents_by_var: dict[str, set[str]] = {v.name: set() for v in variables}
    # Direct formula references
    for v in variables:
        if not v.equation:
            continue
        for candidate in dependents_by_var:
            if f'"{candidate}"' in v.equation:
                dependents_by_var[candidate].add(v.name)

    # Transitive closure on equations + part references
    prop_map: dict[str, list[str]] = {}
    for v in variables:
        visited: set[str] = set()
        stack = [v.name]
        affected_parts: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            for item in bom:
                if cur in item.driven_by_variables:
                    affected_parts.add(item.part_id)
            for nxt in dependents_by_var.get(cur, ()):
                stack.append(nxt)
        visited.discard(v.name)
        targets = sorted(visited) + [f"part:{p}" for p in sorted(affected_parts)]
        if targets:
            prop_map[v.name] = targets
    return prop_map


def _folding_chair_template(
    scale_factor: float,
    overrides: dict[str, float],
    target_process: str,
) -> tuple[str, list[BomItem], list[GlobalVariableSpec], list[MateContract], list[str]]:
    assumptions = [
        "Folding chair geometry assumes 450 mm seat height, 110 kg static load with 2.0x safety factor (assumed_default).",
        "All bilateral pivot bores use flanged polymer/bronze bushings for zero metal-on-metal galling.",
    ]
    d_pin = overrides.get("D_Hinge_Pin", 8.0)
    w_seat = overrides.get("W_Seat", 420.0)
    h_seat = overrides.get("H_Seat", 450.0)
    t_arm = overrides.get("T_Link_Arm", 6.0)

    variables = [
        GlobalVariableSpec(name="Scale_Factor", value=scale_factor, unit="dimensionless", provenance="user" if scale_factor != 1.0 else "assumed_default"),
        GlobalVariableSpec(name="D_Hinge_Pin", value=d_pin, unit="mm", provenance="user" if "D_Hinge_Pin" in overrides else "assumed_default", description="Shared clevis pivot pin diameter across all folding joints."),
        GlobalVariableSpec(name="OD_Bushing", value=d_pin + 4.0, unit="mm", equation='"D_Hinge_Pin" + 4.0', provenance="equation_derived", description="Flanged sleeve bushing OD."),
        GlobalVariableSpec(name="D_Bore_Clevis", value=d_pin + 4.0, unit="mm", equation='"OD_Bushing"', provenance="equation_derived", description="Link clevis bore sized H7 for bushing press-fit."),
        GlobalVariableSpec(name="W_Seat_Base", value=w_seat, unit="mm", provenance="user" if "W_Seat" in overrides else "assumed_default"),
        GlobalVariableSpec(name="W_Seat", value=w_seat * scale_factor, unit="mm", equation='"W_Seat_Base" * "Scale_Factor"', provenance="equation_derived"),
        GlobalVariableSpec(name="H_Seat_Base", value=h_seat, unit="mm", provenance="user" if "H_Seat" in overrides else "assumed_default"),
        GlobalVariableSpec(name="H_Seat", value=h_seat * scale_factor, unit="mm", equation='"H_Seat_Base" * "Scale_Factor"', provenance="equation_derived"),
        GlobalVariableSpec(name="T_Link_Arm", value=t_arm, unit="mm", equation=f'max({t_arm}, 0.75 * "D_Hinge_Pin")', provenance="equation_derived"),
        GlobalVariableSpec(name="W_Boss_Min", value=2.2 * d_pin, unit="mm", equation='2.2 * "D_Hinge_Pin"', provenance="equation_derived", description="Minimum clevis boss OD around hinge bore (>= 2.2x pin)."),
        GlobalVariableSpec(name="Clearance_Axial", value=0.25, unit="mm", provenance="handbook_iso", description="Thrust washer/endplay gap per clevis arm."),
    ]

    bom = [
        BomItem(
            part_id="frame_front_u",
            name="Front_U_Frame",
            category="custom",
            subsystem="Primary_Frame",
            quantity=1,
            functional_role="Grounded structural front leg & backrest upright weldment/machined frame.",
            material_or_spec=f"6061-T6 ({target_process})",
            grounded=True,
            driven_by_variables=["W_Seat", "H_Seat", "D_Bore_Clevis", "W_Boss_Min"],
            depends_on=[],
        ),
        BomItem(
            part_id="rear_scissor_leg",
            name="Rear_Scissor_Leg_Frame",
            category="custom",
            subsystem="Scissor_Linkage",
            quantity=1,
            functional_role="Pivoting rear leg pair crossing Front_U_Frame at central scissor fulcrum.",
            material_or_spec=f"6061-T6 ({target_process})",
            driven_by_variables=["W_Seat", "H_Seat", "D_Bore_Clevis", "T_Link_Arm"],
            depends_on=["frame_front_u"],
        ),
        BomItem(
            part_id="seat_pan_frame",
            name="Seat_Support_Subframe",
            category="custom",
            subsystem="Seat_Mechanism",
            quantity=1,
            functional_role="Load-bearing seat frame pivoting on Rear_Scissor_Leg and sliding/latching on Front_U_Frame.",
            material_or_spec=f"6061-T6 ({target_process})",
            driven_by_variables=["W_Seat", "D_Bore_Clevis", "T_Link_Arm", "Clearance_Axial"],
            depends_on=["frame_front_u", "rear_scissor_leg"],
        ),
        BomItem(
            part_id="backrest_brace",
            name="Backrest_Cross_Brace",
            category="custom",
            subsystem="Backrest_Support",
            quantity=1,
            functional_role="Upper ergonomic backrest support rigidly fastened across Front_U_Frame.",
            material_or_spec=f"5052-H32 / 6061-T6 ({target_process})",
            driven_by_variables=["W_Seat", "T_Link_Arm"],
            depends_on=["frame_front_u"],
        ),
        BomItem(
            part_id="bushing_flanged",
            name="Flanged_Sleeve_Bushing",
            category="cots_hardware",
            subsystem="Pivot_Hardware",
            quantity=6,
            functional_role="Low-friction bearing sleeve between clevis pin and aluminum leg bores.",
            material_or_spec="IGUS / SAE 841 Bronze (OD=OD_Bushing, ID=D_Hinge_Pin)",
            driven_by_variables=["D_Hinge_Pin", "OD_Bushing"],
            depends_on=["frame_front_u", "rear_scissor_leg", "seat_pan_frame"],
        ),
        BomItem(
            part_id="hinge_pin_clevis",
            name="Clevis_Hinge_Pin_ISO2341",
            category="cots_hardware",
            subsystem="Pivot_Hardware",
            quantity=6,
            functional_role="Shear pivot pins defining the revolute axes across scissor, seat, and fold joints.",
            material_or_spec="17-4PH / 304 SS (D=D_Hinge_Pin, g6)",
            driven_by_variables=["D_Hinge_Pin", "T_Link_Arm"],
            depends_on=["bushing_flanged"],
        ),
        BomItem(
            part_id="thrust_washer_shim",
            name="Thrust_Washer_DIN988",
            category="cots_hardware",
            subsystem="Pivot_Hardware",
            quantity=12,
            functional_role="Controls axial endplay (Clearance_Axial) and prevents side-face galling during fold.",
            material_or_spec="PTFE / 304 SS Shim (0.25 mm)",
            driven_by_variables=["D_Hinge_Pin", "Clearance_Axial"],
            depends_on=["hinge_pin_clevis"],
        ),
        BomItem(
            part_id="lock_detent_latch",
            name="Folding_Lock_Detent_Bolt",
            category="cots_hardware",
            subsystem="Safety_Latch",
            quantity=2,
            functional_role="Captive M6 shoulder bolt + Nyloc nut engaging seat stop slot in open state.",
            material_or_spec="ISO 7379 M6 Shoulder Screw + DIN 985 Nyloc",
            driven_by_variables=["T_Link_Arm"],
            depends_on=["seat_pan_frame", "frame_front_u"],
        ),
    ]

    contracts = [
        MateContract(
            contract_id="MC-01",
            part_a="frame_front_u",
            part_b="bushing_flanged",
            mate_type="CONCENTRIC + PLANAR_COINCIDENT",
            interface_feature="Scissor pivot clevis bore",
            fit_or_clearance="H7/p6 press fit on OD_Bushing",
            chamfer_lead_in="0.5 mm x 45 deg bore lead-in",
            driven_by_variables=["OD_Bushing", "D_Bore_Clevis"],
        ),
        MateContract(
            contract_id="MC-02",
            part_a="rear_scissor_leg",
            part_b="hinge_pin_clevis",
            mate_type="REVOLUTE",
            interface_feature="Central scissor pivot axis",
            fit_or_clearance="H7/g6 sliding fit on D_Hinge_Pin + Clearance_Axial=0.25 mm",
            chamfer_lead_in="0.8 mm x 45 deg pin tip chamfer",
            driven_by_variables=["D_Hinge_Pin", "Clearance_Axial"],
        ),
        MateContract(
            contract_id="MC-03",
            part_a="seat_pan_frame",
            part_b="rear_scissor_leg",
            mate_type="REVOLUTE",
            interface_feature="Rear seat pivot bracket",
            fit_or_clearance="H7/g6 sliding fit on D_Hinge_Pin",
            chamfer_lead_in="0.5 mm x 45 deg",
            driven_by_variables=["D_Hinge_Pin"],
        ),
        MateContract(
            contract_id="MC-04",
            part_a="seat_pan_frame",
            part_b="frame_front_u",
            mate_type="SLOT / CAM_FOLLOWER",
            interface_feature="Front seat guide slot + lock_detent_latch",
            fit_or_clearance="ISO 273 medium clearance (+0.4 mm slot width) to avoid overconstraining 4-bar loop",
            chamfer_lead_in="0.5 mm x 45 deg slot entry",
            driven_by_variables=["T_Link_Arm"],
            notes="Slot prevents redundant kinematic binding across tolerances.",
        ),
        MateContract(
            contract_id="MC-05",
            part_a="backrest_brace",
            part_b="frame_front_u",
            mate_type="RIGID (2x Concentric + Planar)",
            interface_feature="Upper backrest mounting saddle",
            fit_or_clearance="ISO 273 medium M6 (Ø6.6 mm clearance)",
            chamfer_lead_in="0.5 mm x 45 deg",
            driven_by_variables=["W_Seat", "T_Link_Arm"],
        ),
    ]

    skeleton_desc = (
        "Top-Level Assembly Master Skeleton on Right Plane (sagittal 4-bar fold profile: "
        "Front_U_Frame angle, Rear_Scissor_Leg crossing point, Seat_Support_Subframe open/folded limits) "
        "+ Front Plane width symmetry driven by W_Seat and H_Seat."
    )
    return skeleton_desc, bom, variables, contracts, assumptions


def _flapping_wing_template(
    scale_factor: float,
    overrides: dict[str, float],
    target_process: str,
) -> tuple[str, list[BomItem], list[GlobalVariableSpec], list[MateContract], list[str]]:
    assumptions = [
        "Festo SmartBird-inspired crank-rocker flapping-wing drive (3:1 spur reduction -> dual anti-phase con-rods -> wing spars).",
        "Gear center distance CD_Gear is shared across Fuselage_Chassis_Frame and Gearbox_Cover so bearing bores never desync.",
    ]
    mod = overrides.get("Mod_Gear", 1.0)
    z1 = overrides.get("Z_Pinion", 16.0)
    z2 = overrides.get("Z_Gear", 48.0)
    d_pin = overrides.get("D_Crank_Pin", 4.0)
    r_crank = overrides.get("R_Crank_Throw", 18.0)

    variables = [
        GlobalVariableSpec(name="Scale_Factor", value=scale_factor, unit="dimensionless", provenance="user" if scale_factor != 1.0 else "assumed_default"),
        GlobalVariableSpec(name="Mod_Gear", value=mod, unit="mm", provenance="user" if "Mod_Gear" in overrides else "assumed_default", description="Spur gear module."),
        GlobalVariableSpec(name="Z_Pinion", value=z1, unit="dimensionless", provenance="user" if "Z_Pinion" in overrides else "assumed_default"),
        GlobalVariableSpec(name="Z_Gear", value=z2, unit="dimensionless", provenance="user" if "Z_Gear" in overrides else "assumed_default"),
        GlobalVariableSpec(name="CD_Gear", value=mod * (z1 + z2) / 2.0, unit="mm", equation='"Mod_Gear" * ("Z_Pinion" + "Z_Gear") / 2.0', provenance="equation_derived", description="Shared spur gear center distance across chassis and cover."),
        GlobalVariableSpec(name="D_Crank_Pin", value=d_pin, unit="mm", provenance="user" if "D_Crank_Pin" in overrides else "assumed_default"),
        GlobalVariableSpec(name="R_Crank_Throw_Base", value=r_crank, unit="mm", provenance="user" if "R_Crank_Throw" in overrides else "assumed_default"),
        GlobalVariableSpec(name="R_Crank_Throw", value=r_crank * scale_factor, unit="mm", equation='"R_Crank_Throw_Base" * "Scale_Factor"', provenance="equation_derived"),
        GlobalVariableSpec(name="L_ConRod", value=3.2 * r_crank * scale_factor, unit="mm", equation='3.2 * "R_Crank_Throw"', provenance="equation_derived", description="Connecting rod length preventing toggle singularity."),
        GlobalVariableSpec(name="Span_Wing_Pivot", value=4.0 * r_crank * scale_factor, unit="mm", equation='4.0 * "R_Crank_Throw"', provenance="equation_derived"),
        GlobalVariableSpec(name="D_Bearing_OD", value=16.0, unit="mm", equation='max(16.0, 2.5 * "D_Crank_Pin" + 6.0)', provenance="equation_derived", description="625ZZ/608 bearing seat OD."),
        GlobalVariableSpec(name="T_Chassis_Wall", value=3.0, unit="mm", equation='max(2.0, 0.08 * "CD_Gear")', provenance="equation_derived"),
    ]

    bom = [
        BomItem(
            part_id="fuselage_chassis",
            name="Fuselage_Chassis_Frame",
            category="custom",
            subsystem="Primary_Chassis",
            quantity=1,
            functional_role="Grounded main frame holding motor bulkhead, bull-gear bearing bore (CD_Gear), and wing root pivots.",
            material_or_spec=f"7075-T6 / Carbon-Nylon ({target_process})",
            grounded=True,
            driven_by_variables=["CD_Gear", "Span_Wing_Pivot", "D_Bearing_OD", "T_Chassis_Wall"],
            depends_on=[],
        ),
        BomItem(
            part_id="gearbox_cover",
            name="Gearbox_Bearing_Cover",
            category="custom",
            subsystem="Gearbox_Train",
            quantity=1,
            functional_role="Removable cover supporting opposing bearing bores at exact CD_Gear spacing.",
            material_or_spec=f"6061-T6 ({target_process})",
            driven_by_variables=["CD_Gear", "D_Bearing_OD", "T_Chassis_Wall"],
            depends_on=["fuselage_chassis"],
        ),
        BomItem(
            part_id="bldc_motor",
            name="BLDC_Drive_Motor_36mm",
            category="cots_hardware",
            subsystem="Actuation",
            quantity=1,
            functional_role="Primary electric drive motor bolted to fuselage bulkhead.",
            material_or_spec="36 mm Outrunner / Inrunner BLDC, Ø5 mm shaft",
            driven_by_variables=["CD_Gear"],
            depends_on=["fuselage_chassis"],
        ),
        BomItem(
            part_id="pinion_z16",
            name="Spur_Pinion_Z16",
            category="cots_hardware",
            subsystem="Gearbox_Train",
            quantity=1,
            functional_role="Input pinion keyed/set-screwed onto motor shaft.",
            material_or_spec="Hardened Steel Module 1.0, Z=16",
            driven_by_variables=["Mod_Gear", "Z_Pinion"],
            depends_on=["bldc_motor"],
        ),
        BomItem(
            part_id="bull_gear_z48",
            name="Spur_Bull_Gear_Z48",
            category="cots_hardware",
            subsystem="Gearbox_Train",
            quantity=1,
            functional_role="3:1 reduction output gear driving the dual crank eccentrics.",
            material_or_spec="7075-T6 / Steel Module 1.0, Z=48",
            driven_by_variables=["Mod_Gear", "Z_Gear", "CD_Gear"],
            depends_on=["fuselage_chassis", "pinion_z16"],
        ),
        BomItem(
            part_id="bearing_625zz",
            name="Ball_Bearing_625ZZ",
            category="cots_hardware",
            subsystem="Gearbox_Train",
            quantity=4,
            functional_role="Supports bull-gear shaft and crank rotor inside chassis & cover.",
            material_or_spec="ISO 625-2Z (Ø5xØ16x5 mm)",
            driven_by_variables=["D_Bearing_OD"],
            depends_on=["fuselage_chassis", "gearbox_cover"],
        ),
        BomItem(
            part_id="crank_disc",
            name="Eccentric_Crank_Disc",
            category="custom",
            subsystem="Flapping_Linkage",
            quantity=1,
            functional_role="Converts bull-gear rotation into crank throw R_Crank_Throw for symmetrical wing drive.",
            material_or_spec=f"7075-T6 ({target_process})",
            driven_by_variables=["R_Crank_Throw", "D_Crank_Pin"],
            depends_on=["bull_gear_z48", "bearing_625zz"],
        ),
        BomItem(
            part_id="con_rod_pair",
            name="Flapping_Connecting_Rod_Pair",
            category="custom",
            subsystem="Flapping_Linkage",
            quantity=2,
            functional_role="Links eccentric crank pin to left and right wing spar rockers.",
            material_or_spec=f"7075-T6 / CFRP ({target_process})",
            driven_by_variables=["L_ConRod", "D_Crank_Pin"],
            depends_on=["crank_disc"],
        ),
        BomItem(
            part_id="wing_spar_rocker",
            name="Wing_Spar_Rocker_Arm",
            category="custom",
            subsystem="Wing_Articulation",
            quantity=2,
            functional_role="Flapping wing root rocker pivoting on fuselage at Span_Wing_Pivot.",
            material_or_spec=f"6061-T6 ({target_process})",
            driven_by_variables=["Span_Wing_Pivot", "D_Crank_Pin", "T_Chassis_Wall"],
            depends_on=["fuselage_chassis", "con_rod_pair"],
        ),
        BomItem(
            part_id="crank_pin_fasteners",
            name="Crank_Pins_And_M3_Hardware",
            category="cots_hardware",
            subsystem="Fasteners_And_Pins",
            quantity=8,
            functional_role="Precision shoulder pins (D_Crank_Pin) + M3 SHCS cover bolts.",
            material_or_spec="ISO 7379 Shoulder Screws + DIN 912 M3 SHCS",
            driven_by_variables=["D_Crank_Pin"],
            depends_on=["crank_disc", "con_rod_pair", "wing_spar_rocker", "gearbox_cover"],
        ),
    ]

    contracts = [
        MateContract(
            contract_id="MC-01",
            part_a="pinion_z16",
            part_b="bull_gear_z48",
            mate_type="GEAR (3:1) + DISTANCE(CD_Gear)",
            interface_feature="Involute pitch circles",
            fit_or_clearance="Exact pitch center distance CD_Gear + 0.08 mm backlash",
            chamfer_lead_in="0.4 mm x 45 deg tooth-tip chamfer",
            driven_by_variables=["Mod_Gear", "Z_Pinion", "Z_Gear", "CD_Gear"],
        ),
        MateContract(
            contract_id="MC-02",
            part_a="fuselage_chassis",
            part_b="bearing_625zz",
            mate_type="CONCENTRIC + PLANAR_COINCIDENT",
            interface_feature="Gearbox output bearing seat",
            fit_or_clearance="H7/j6 light transition fit on D_Bearing_OD",
            chamfer_lead_in="0.5 mm x 45 deg housing lead-in",
            driven_by_variables=["D_Bearing_OD", "CD_Gear"],
        ),
        MateContract(
            contract_id="MC-03",
            part_a="crank_disc",
            part_b="con_rod_pair",
            mate_type="SPHERICAL / REVOLUTE_PIN",
            interface_feature="Eccentric crank throw pin",
            fit_or_clearance="H7/g6 sliding pin fit on D_Crank_Pin (or spherical rod end)",
            chamfer_lead_in="0.5 mm x 45 deg",
            driven_by_variables=["R_Crank_Throw", "D_Crank_Pin"],
        ),
        MateContract(
            contract_id="MC-04",
            part_a="con_rod_pair",
            part_b="wing_spar_rocker",
            mate_type="SPHERICAL / REVOLUTE",
            interface_feature="Wing rocker clevis eye",
            fit_or_clearance="H7/g6 on D_Crank_Pin + 0.2 mm axial shim clearance",
            chamfer_lead_in="0.5 mm x 45 deg",
            driven_by_variables=["L_ConRod", "D_Crank_Pin"],
        ),
        MateContract(
            contract_id="MC-05",
            part_a="fuselage_chassis",
            part_b="gearbox_cover",
            mate_type="RIGID (2x Dowel Concentric + Planar)",
            interface_feature="Gearbox split flange + M3 bolt pattern",
            fit_or_clearance="ISO 273 medium M3 (Ø3.4 mm) + H7/m6 dowel alignment",
            chamfer_lead_in="0.5 mm x 45 deg",
            driven_by_variables=["CD_Gear", "T_Chassis_Wall"],
            notes="Keep cover removable in Stage 2 so internal crank pins retain Stage 1 socket/hex access.",
        ),
    ]

    skeleton_desc = (
        "Top-Level Assembly Master Skeleton on Front Plane (Gear pitch circles at CD_Gear, "
        "symmetric Wing_Spar_Rocker pivots at +/- Span_Wing_Pivot/2, crank circle R_Crank_Throw, "
        "and connecting-rod triangle L_ConRod)."
    )
    return skeleton_desc, bom, variables, contracts, assumptions


def _generic_mechanism_template(
    assembly_name: str,
    archetype: str,
    scale_factor: float,
    overrides: dict[str, float],
    target_process: str,
) -> tuple[str, list[BomItem], list[GlobalVariableSpec], list[MateContract], list[str]]:
    assumptions = [
        f"Structured hierarchical decomposition for '{assembly_name}' ({archetype}) with assumed_default interface sizing.",
    ]
    d_pin = overrides.get("D_Interface_Pin", 6.0)
    span = overrides.get("L_Mechanism_Span", 120.0)
    t_wall = overrides.get("T_Frame_Wall", 6.0)

    variables = [
        GlobalVariableSpec(name="Scale_Factor", value=scale_factor, unit="dimensionless", provenance="user" if scale_factor != 1.0 else "assumed_default"),
        GlobalVariableSpec(name="L_Span_Base", value=span, unit="mm", provenance="user" if "L_Mechanism_Span" in overrides else "assumed_default"),
        GlobalVariableSpec(name="L_Mechanism_Span", value=span * scale_factor, unit="mm", equation='"L_Span_Base" * "Scale_Factor"', provenance="equation_derived"),
        GlobalVariableSpec(name="D_Interface_Pin", value=d_pin, unit="mm", provenance="user" if "D_Interface_Pin" in overrides else "assumed_default"),
        GlobalVariableSpec(name="D_Bearing_Seat", value=max(16.0, 2.5 * d_pin + 4.0), unit="mm", equation='max(16.0, 2.5 * "D_Interface_Pin" + 4.0)', provenance="equation_derived"),
        GlobalVariableSpec(name="T_Frame_Wall", value=t_wall, unit="mm", equation=f'max({t_wall}, 0.05 * "L_Mechanism_Span")', provenance="equation_derived"),
        GlobalVariableSpec(name="Clearance_Slip", value=0.2, unit="mm", provenance="handbook_iso"),
    ]

    bom = [
        BomItem(
            part_id="base_frame",
            name="Grounded_Base_Frame",
            category="custom",
            subsystem="Primary_Frame",
            quantity=1,
            functional_role="Grounded structural frame establishing primary datums and bearing seats.",
            material_or_spec=f"6061-T6 ({target_process})",
            grounded=True,
            driven_by_variables=["L_Mechanism_Span", "D_Bearing_Seat", "T_Frame_Wall"],
            depends_on=[],
        ),
        BomItem(
            part_id="input_driver_link",
            name="Input_Drive_Link",
            category="custom",
            subsystem="Drive_Stage",
            quantity=1,
            functional_role="Primary rotary/linear input member coupled to base_frame.",
            material_or_spec=f"6061-T6 ({target_process})",
            driven_by_variables=["L_Mechanism_Span", "D_Interface_Pin", "T_Frame_Wall"],
            depends_on=["base_frame"],
        ),
        BomItem(
            part_id="output_follower_link",
            name="Output_Follower_Subassembly",
            category="custom",
            subsystem="Output_Stage",
            quantity=1,
            functional_role="Driven output link executing mechanism stroke/angle.",
            material_or_spec=f"6061-T6 ({target_process})",
            driven_by_variables=["L_Mechanism_Span", "D_Interface_Pin", "Clearance_Slip"],
            depends_on=["base_frame", "input_driver_link"],
        ),
        BomItem(
            part_id="guard_cover",
            name="Service_Cover_Plate",
            category="custom",
            subsystem="Enclosure_Guard",
            quantity=1,
            functional_role="Removable protective guard installed in final assembly stage.",
            material_or_spec=f"5052-H32 / 6061-T6 ({target_process})",
            driven_by_variables=["L_Mechanism_Span", "T_Frame_Wall"],
            depends_on=["base_frame"],
        ),
        BomItem(
            part_id="pivot_bearings",
            name="Flanged_Ball_Bearings",
            category="cots_hardware",
            subsystem="Bearings_And_Pins",
            quantity=4,
            functional_role="Low-friction support on primary pivot shafts.",
            material_or_spec="ISO Deep-Groove Ball Bearing (OD=D_Bearing_Seat, ID=D_Interface_Pin)",
            driven_by_variables=["D_Interface_Pin", "D_Bearing_Seat"],
            depends_on=["base_frame", "input_driver_link"],
        ),
        BomItem(
            part_id="dowel_and_pivot_pins",
            name="Precision_Pivot_Pins_And_Fasteners",
            category="cots_hardware",
            subsystem="Bearings_And_Pins",
            quantity=6,
            functional_role="Ground pivot pins (g6) and M5/M6 ISO 4762 socket head fasteners.",
            material_or_spec="17-4PH / Class 12.9 Alloy Steel",
            driven_by_variables=["D_Interface_Pin"],
            depends_on=["pivot_bearings", "output_follower_link", "guard_cover"],
        ),
    ]

    contracts = [
        MateContract(
            contract_id="MC-01",
            part_a="base_frame",
            part_b="pivot_bearings",
            mate_type="CONCENTRIC + PLANAR_COINCIDENT",
            interface_feature="Primary frame bearing bore",
            fit_or_clearance="H7/j6 transition fit on D_Bearing_Seat",
            chamfer_lead_in="0.5 mm x 45 deg",
            driven_by_variables=["D_Bearing_Seat"],
        ),
        MateContract(
            contract_id="MC-02",
            part_a="input_driver_link",
            part_b="output_follower_link",
            mate_type="REVOLUTE",
            interface_feature="Coupler pivot pin",
            fit_or_clearance="H7/g6 on D_Interface_Pin + Clearance_Slip=0.2 mm",
            chamfer_lead_in="0.5 mm x 45 deg",
            driven_by_variables=["D_Interface_Pin", "Clearance_Slip"],
        ),
        MateContract(
            contract_id="MC-03",
            part_a="base_frame",
            part_b="guard_cover",
            mate_type="RIGID (2x Concentric + Planar)",
            interface_feature="Perimeter cover flange",
            fit_or_clearance="ISO 273 medium M5/M6 clearance",
            chamfer_lead_in="0.5 mm x 45 deg",
            driven_by_variables=["T_Frame_Wall"],
        ),
    ]

    skeleton_desc = (
        f"Top-Level Assembly Master Skeleton on Front/Top Planes defining datum pivots across "
        f"L_Mechanism_Span and shared interface variable D_Interface_Pin."
    )
    return skeleton_desc, bom, variables, contracts, assumptions


def plan_assembly_blueprint(
    mechanism_request: str,
    *,
    assembly_name: str | None = None,
    mode: MentorMode = "engineering",
    target_process: str = "cnc_3axis",
    scale_factor: float = 1.0,
    variable_overrides: dict[str, float] | None = None,
    store: KnowledgeStore | None = None,
    use_embeddings: bool = True,
) -> AssemblyBlueprint:
    """Decompose a multi-part mechanism into BOM, shared equations, mate contracts, and build order."""
    archetype = _classify_mechanism_archetype(mechanism_request)
    resolved_name = assembly_name or f"{archetype}_assembly"
    overrides = dict(variable_overrides or {})

    if archetype == "folding_chair":
        skeleton_desc, bom, raw_vars, contracts, assumptions = _folding_chair_template(
            scale_factor=scale_factor,
            overrides=overrides,
            target_process=target_process,
        )
    elif archetype == "flapping_wing":
        skeleton_desc, bom, raw_vars, contracts, assumptions = _flapping_wing_template(
            scale_factor=scale_factor,
            overrides=overrides,
            target_process=target_process,
        )
    else:
        skeleton_desc, bom, raw_vars, contracts, assumptions = _generic_mechanism_template(
            assembly_name=resolved_name,
            archetype=archetype,
            scale_factor=scale_factor,
            overrides=overrides,
            target_process=target_process,
        )

    solved_vars = _solve_equations(raw_vars)
    eq_text = _render_equations_text(solved_vars)
    prop_map = _build_propagation_map(solved_vars, bom)
    build_order = _topological_sort_bom(bom)

    custom_bom = [b for b in bom if b.category == "custom"]
    cots_bom = [b for b in bom if b.category == "cots_hardware"]
    subsystems = list(dict.fromkeys(b.subsystem for b in bom))
    total_part_instances = sum(max(1, b.quantity) for b in bom)
    subassembly_rule_enforced = total_part_instances > 8 or len(subsystems) >= 2
    subassembly_policy = ""
    subassembly_decomposition_plan: list[dict[str, Any]] = []
    if subassembly_rule_enforced:
        subassembly_policy = (
            "MANDATORY SUB-ASSEMBLY DECOMPOSITION (>8 parts or multi-subsystem mechanism): "
            "Build & verify each modular sub-assembly individually (capture_solidworks_visual + GetWhatsWrong == 0), "
            "then assemble at top level using execute_solidworks_batch, Transform2 reference poses (transform_matrix / "
            "rotation_deg), and set_component_solving(flexible=True) for moving/articulating sub-assemblies."
        )
        kinematic_hints = ("linkage", "scissor", "seat", "wing", "drive", "gear", "stage", "flap", "arm", "output")
        for idx_s, sub in enumerate(subsystems, start=1):
            sub_items = [b for b in bom if b.subsystem == sub]
            is_moving = any(tok in sub.lower() for tok in kinematic_hints) and not any(b.grounded for b in sub_items)
            subassembly_decomposition_plan.append(
                {
                    "subassembly_name": f"{sub}_SubAsm",
                    "order": idx_s,
                    "subsystem": sub,
                    "part_ids": [b.part_id for b in sub_items],
                    "instance_count": sum(max(1, b.quantity) for b in sub_items),
                    "solving_mode": "flexible" if is_moving else "rigid",
                    "top_level_action": (
                        "Insert pre-oriented via Transform2 (execute_solidworks_batch), mate deterministically, "
                        + ("then call set_component_solving(flexible=True)." if is_moving else "keep rigid.")
                    ),
                    "verification_gate": "capture_solidworks_visual + GetWhatsWrong == 0 before top-level insertion",
                }
            )

    owns_store = store is None
    active_store = store or KnowledgeStore(db_path=":memory:")
    try:
        active_store.ensure_starter_ingested(use_embeddings=use_embeddings)
        hits = active_store.search(
            f"{mechanism_request} {archetype} master skeleton cross-part equations mate contract",
            top_k=4,
            use_embeddings=use_embeddings,
        )
    finally:
        if owns_store:
            active_store.close()

    citations = [
        {
            "source_path": h.source_path,
            "section_title": h.section_title,
            "score": h.score,
            "search_mode": h.search_mode,
        }
        for h in hits
    ]

    return AssemblyBlueprint(
        assembly_name=resolved_name,
        mechanism_archetype=archetype,
        mode=mode,
        target_process=target_process,
        master_skeleton_sketch=skeleton_desc,
        subsystems=subsystems,
        custom_bom=custom_bom,
        cots_hardware_bom=cots_bom,
        shared_global_variables=solved_vars,
        shared_equations_text=eq_text,
        cross_part_propagation_map=prop_map,
        mate_contracts=contracts,
        topological_build_order=build_order,
        subassembly_rule_enforced=subassembly_rule_enforced,
        subassembly_policy=subassembly_policy,
        subassembly_decomposition_plan=subassembly_decomposition_plan,
        assumptions_log=assumptions,
        rag_citations=citations,
    )
