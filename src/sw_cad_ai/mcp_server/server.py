"""MCPServer (mcp 2.x) stdio server exposing the 6 sw-cad-ai engineering tools."""

from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from sw_cad_ai.auditor import (
    AssemblyBody,
    AssemblyMate,
    AuditFinding,
    AuditReport,
    FastenerAccessSpec,
    analyze_assembly_kinematics,
    audit_step_file as run_step_audit,
    audit_wrench_access,
    build_clean_assembly_step,
    build_flawed_assembly_step,
    run_basic_intent_audit,
)
from sw_cad_ai.bridge import SolidWorksBridge
from sw_cad_ai.intent import ClarifierEngine, DesignIntentIR
from sw_cad_ai.solvers import (
    CncDfmInput,
    CoatingSpec,
    StandardsStore,
    analyze_iso286_fit,
    check_cnc_dfm,
    generate_calculation_receipt,
)


def create_server() -> MCPServer:
    """Create and configure the sw-cad-ai MCPServer with 6 core tools."""
    mcp = MCPServer("sw-cad-ai")

    @mcp.tool()
    def clarify_design_intent(
        intent_payload: dict[str, Any],
        max_questions: int = 5,
    ) -> dict[str, Any]:
        """Validate DesignIntentIR, evaluate Suh coupling, and return high-EVPI questions."""
        intent = DesignIntentIR.model_validate(intent_payload)
        audit = run_basic_intent_audit(intent)
        suh_report = intent.check_suh_coupling()
        questions = ClarifierEngine().generate_questions(intent, max_questions=max_questions)
        return {
            "part_name": intent.part_name,
            "ready_for_generation": intent.is_ready_for_generation(),
            "unconfirmed_demands": [r.id for r in intent.unconfirmed_demands()],
            "unconfirmed_critical_parameters": intent.unconfirmed_critical_parameters(),
            "suh_coupling": suh_report.model_dump(),
            "intent_audit": audit.model_dump(),
            "clarifying_questions": [q.model_dump() for q in questions],
        }

    @mcp.tool()
    def check_fit_and_dfm(
        nominal_mm: float = 20.0,
        hole_fit: str = "H7",
        shaft_fit: str = "g6",
        coating_type: Literal["none", "type_iii_hardcoat_anodize"] = "none",
        coating_thickness_um: float = 25.0,
        coated_member: Literal["none", "hole", "shaft", "both"] = "none",
        material_category: Literal["metal", "plastic"] = "metal",
        internal_corner_radius_mm: float | None = None,
        tool_diameter_mm: float | None = None,
        min_wall_thickness_mm: float | None = None,
        hole_diameter_mm: float | None = None,
        hole_depth_mm: float | None = None,
        fastener_nominal_mm: float | None = None,
    ) -> dict[str, Any]:
        """Analyze ISO 286 fits (with Type III anodize trap), CNC DFM, and emit PE receipt."""
        fit_result = analyze_iso286_fit(
            nominal_mm=nominal_mm,
            hole_fit=hole_fit,
            shaft_fit=shaft_fit,
            coating=CoatingSpec(
                coating_type=coating_type,
                thickness_um=coating_thickness_um,
                coated_member=coated_member,
            ),
        )
        dfm_result = check_cnc_dfm(
            CncDfmInput(
                material_category=material_category,
                internal_corner_radius_mm=internal_corner_radius_mm,
                tool_diameter_mm=tool_diameter_mm,
                min_wall_thickness_mm=min_wall_thickness_mm,
                hole_diameter_mm=hole_diameter_mm,
                hole_depth_mm=hole_depth_mm,
            )
        )

        standards_lookup: dict[str, Any] = {}
        store = StandardsStore()
        try:
            if fastener_nominal_mm is not None:
                standards_lookup["iso273_medium_clearance_mm"] = (
                    store.get_iso273_clearance(fastener_nominal_mm, "medium")
                )
            if hole_diameter_mm is not None:
                standards_lookup["snapped_din338_drill_mm"] = store.snap_din338_drill(
                    hole_diameter_mm
                )
        finally:
            store.close()

        passed = (not fit_result.coating_fit_trap_detected) and dfm_result.passed
        outputs = {
            "iso286_fit": fit_result.model_dump(),
            "cnc_dfm": dfm_result.model_dump(),
            "standards_lookup": standards_lookup,
        }
        receipt = generate_calculation_receipt(
            solver_name="check_fit_and_dfm",
            inputs={
                "nominal_mm": nominal_mm,
                "hole_fit": hole_fit,
                "shaft_fit": shaft_fit,
                "coating_type": coating_type,
                "coating_thickness_um": coating_thickness_um,
                "coated_member": coated_member,
                "material_category": material_category,
                "internal_corner_radius_mm": internal_corner_radius_mm,
                "tool_diameter_mm": tool_diameter_mm,
                "min_wall_thickness_mm": min_wall_thickness_mm,
                "hole_diameter_mm": hole_diameter_mm,
                "hole_depth_mm": hole_depth_mm,
            },
            outputs=outputs,
            passed=passed,
        )
        return receipt.model_dump()

    @mcp.tool()
    def audit_step_file(
        step_path: str,
        tool_diameter_mm: float = 6.0,
        min_wall_mm: float = 1.0,
    ) -> dict[str, Any]:
        """Run multi-engine B-Rep, interference, fastener, and DFM audit on a STEP file."""
        report = run_step_audit(
            step_path=step_path,
            tool_diameter_mm=tool_diameter_mm,
            min_wall_mm=min_wall_mm,
        )
        return {
            "passed": report.passed,
            "red_count": report.red_count,
            "yellow_count": report.yellow_count,
            "green_count": report.green_count,
            "report": report.model_dump(),
            "markdown": report.to_markdown(),
        }

    @mcp.tool()
    def generate_sample_step(
        output_path: str,
        variant: Literal["clean", "flawed"] = "clean",
    ) -> dict[str, Any]:
        """Generate a parametric clean or intentionally flawed STEP assembly fixture."""
        out = Path(output_path)
        if variant == "clean":
            written = build_clean_assembly_step(out)
        else:
            written = build_flawed_assembly_step(out)
        return {
            "variant": variant,
            "output_path": str(written.resolve()),
            "size_bytes": written.stat().st_size,
        }

    @mcp.tool()
    def inspect_solidworks_active() -> dict[str, Any]:
        """Inspect active SolidWorks document via fail-closed COM bridge."""
        result = SolidWorksBridge().inspect_active_document()
        return result.model_dump()

    @mcp.tool()
    def audit_kinematics_and_access(
        bodies: list[dict[str, Any]] | None = None,
        mates: list[dict[str, Any]] | None = None,
        expected_mobility: int | None = None,
        residual_eps: float = 1e-3,
        step_path: str | None = None,
        fasteners: list[dict[str, Any]] | None = None,
        part_stages: dict[str, int] | None = None,
        cover_labels: list[str] | None = None,
        target_name: str = "assembly",
    ) -> dict[str, Any]:
        """Run Screw-Theory Jacobian SVD kinematics and two-stage OCCT wrench access audits."""
        if bodies is None and step_path is None:
            raise ValueError(
                "Provide assembly bodies/mates for kinematics, a step_path for tool access, or both."
            )

        kin_report = None
        access_report = None
        combined_findings: list[AuditFinding] = []
        metadata: dict[str, Any] = {}

        if bodies is not None:
            body_objs = [AssemblyBody.model_validate(b) for b in bodies]
            mate_objs = [AssemblyMate.model_validate(m) for m in (mates or [])]
            kin_report = analyze_assembly_kinematics(
                bodies=body_objs,
                mates=mate_objs,
                target_name=target_name,
                residual_eps=residual_eps,
                expected_mobility=expected_mobility,
            )
            combined_findings.extend(kin_report.audit_report.findings)
            metadata["kinematics"] = kin_report.audit_report.metadata

        if step_path is not None:
            fastener_objs = (
                [FastenerAccessSpec.model_validate(f) for f in fasteners]
                if fasteners is not None
                else None
            )
            access_report = audit_wrench_access(
                step_path=step_path,
                fasteners=fastener_objs,
                part_stages=part_stages,
                cover_labels=cover_labels,
                target_name=target_name,
            )
            combined_findings.extend(access_report.audit_report.findings)
            metadata["tool_access"] = access_report.audit_report.metadata

        combined_report = AuditReport(
            target=target_name,
            findings=combined_findings,
            metadata=metadata,
        )
        return {
            "passed": combined_report.passed,
            "red_count": combined_report.red_count,
            "yellow_count": combined_report.yellow_count,
            "green_count": combined_report.green_count,
            "kinematics": kin_report.model_dump() if kin_report is not None else None,
            "tool_access": access_report.model_dump() if access_report is not None else None,
            "report": combined_report.model_dump(),
            "markdown": combined_report.to_markdown(),
        }

    return mcp


def main() -> None:
    """Run the sw-cad-ai MCP server over stdio."""
    server = create_server()
    server.run()


if __name__ == "__main__":
    main()
