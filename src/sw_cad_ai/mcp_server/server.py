"""MCPServer (mcp 2.x) stdio server exposing the 29 swd-mcp engineering tools & mentor prompt."""

import os
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from sw_cad_ai.advisor import (
    EquationDrivenBlueprint,
    MentorMode,
    adjust_design_equations as run_adjust_design_equations,
    consult_design_guide as run_consult_design_guide,
    finalize_design_plan as run_finalize_design_plan,
)
from sw_cad_ai.assembly import (
    AssemblyContextMap,
    inspect_assembly_context as run_inspect_assembly_context,
    plan_assembly_blueprint as run_plan_assembly_blueprint,
    plan_assembly_change as run_plan_assembly_change,
)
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
from sw_cad_ai.bridge import (
    BridgeBackend,
    DotNetSolidWorksBridge,
    SolidWorksAssemblyMatesResult,
    SolidWorksBridge,
    SolidWorksExecutor,
    WorkbenchName,
    capture_solidworks_visual as run_capture_solidworks_visual,
    discover_solidworks_actions as run_discover_solidworks_actions,
    resolve_bridge_backend,
)
from sw_cad_ai.intent import ClarifierEngine, DesignIntentIR
from sw_cad_ai.knowledge import BrainRecordKind, EngineeringBrainStore, KnowledgeStore
from sw_cad_ai.solvers import (
    CncDfmInput,
    CoatingSpec,
    StandardsStore,
    analyze_iso286_fit,
    check_cnc_dfm,
    generate_calculation_receipt,
)


def _resolve_mcp_backend(backend: BridgeBackend | None = None) -> BridgeBackend:
    """Resolve MCP SolidWorks backend: explicit arg -> SW_CAD_AI_BACKEND env -> live .NET /health probe (with optional auto-start) -> python."""
    auto_start = os.environ.get("SW_CAD_AI_AUTO_START_DOTNET", "").strip().lower() in {"1", "true", "yes"}
    if backend is not None:
        resolved = resolve_bridge_backend(backend)
        if resolved == "dotnet" and auto_start:
            DotNetSolidWorksBridge(timeout_sec=1.0).ensure_sidecar_running()
        return resolved
    env_val = os.environ.get("SW_CAD_AI_BACKEND", "").strip()
    if env_val:
        resolved = resolve_bridge_backend(env_val)
        if resolved == "dotnet" and auto_start:
            DotNetSolidWorksBridge(timeout_sec=1.0).ensure_sidecar_running()
        return resolved
    bridge = DotNetSolidWorksBridge(timeout_sec=0.5)
    probe = bridge.health()
    if probe.get("status") == "ok":
        return "dotnet"
    if auto_start:
        started = bridge.ensure_sidecar_running()
        if started.get("status") == "ok":
            return "dotnet"
    return "python"


def create_server() -> MCPServer:
    """Create and configure the swd-mcp MCPServer with 29 tools and mentor prompt."""
    mcp = MCPServer("swd-mcp")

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
        manufacturing_process: str | None = None,
    ) -> dict[str, Any]:
        """Run multi-engine B-Rep, interference, fastener, and process-aware DFM audit on a STEP file."""
        report = run_step_audit(
            step_path=step_path,
            tool_diameter_mm=tool_diameter_mm,
            min_wall_mm=min_wall_mm,
            manufacturing_process=manufacturing_process,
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
    def inspect_solidworks_active(
        backend: BridgeBackend | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Inspect active SolidWorks document via fail-closed Python or .NET COM bridge."""
        active_backend = _resolve_mcp_backend(backend)
        if active_backend == "dotnet":
            return DotNetSolidWorksBridge().inspect_active_document(target_pid=target_pid).model_dump()
        return SolidWorksBridge().inspect_active_document().model_dump()

    @mcp.tool()
    def get_sw_health_and_memory(
        backend: BridgeBackend | None = None,
    ) -> dict[str, Any]:
        """Report SLDWORKS.exe PIDs, visible tabs vs loaded refs, process/system RAM, hang state, and active dialogs."""
        active_backend = _resolve_mcp_backend(backend)
        if active_backend == "dotnet":
            return DotNetSolidWorksBridge().get_health_report().model_dump()
        return SolidWorksBridge().get_health_and_memory().model_dump()

    @mcp.tool()
    def list_sw_dialogs(
        target_pid: int | None = None,
        capture_dir: str | None = None,
    ) -> dict[str, Any]:
        """Enumerate stuck SolidWorks modal/warning popups with body text, buttons, risk level, and optional BMP crop."""
        return DotNetSolidWorksBridge().list_dialogs(
            target_pid=target_pid,
            capture_dir=capture_dir,
        ).model_dump()

    @mcp.tool()
    def respond_sw_dialog(
        handle: int,
        button_label: str | None = None,
        control_id: int | None = None,
        close_window: bool = False,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Click an explicit button on (or close) a SolidWorks modal dialog owned by the bound SLDWORKS.exe PID."""
        return DotNetSolidWorksBridge().respond_dialog(
            handle=handle,
            control_id=control_id,
            button_label=button_label,
            close_window=close_window,
            target_pid=target_pid,
        ).model_dump()

    @mcp.tool()
    def inspect_assembly_mates(
        backend: BridgeBackend | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Inspect live assembly components and every IMate2 with connected IMateEntity2 geometry, limits, alignment, and errors (no STEP export needed)."""
        active_backend = _resolve_mcp_backend(backend)
        if active_backend == "dotnet":
            return DotNetSolidWorksBridge().inspect_assembly_mates(target_pid=target_pid).model_dump()
        return SolidWorksBridge().inspect_assembly_mates().model_dump()

    @mcp.tool()
    def inspect_assembly_tree(
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Inspect live hierarchical assembly tree (sub-assemblies, suppression, fixed/flexible, materials, bboxes, visible tabs vs loaded refs)."""
        return DotNetSolidWorksBridge().inspect_assembly_tree(target_pid=target_pid)

    @mcp.tool()
    def inspect_component_features(
        component_name: str | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Inspect FeatureManager tree, errors, warnings, suppression, parents/children, and dimensions of active doc or named component."""
        return DotNetSolidWorksBridge().inspect_component_features(
            component_name=component_name,
            target_pid=target_pid,
        )

    @mcp.tool()
    def inspect_sketch_status(
        sketch_name: str | None = None,
        component_name: str | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Inspect active or named sketch constrained status, unconstrained points, relations, and dimensions."""
        return DotNetSolidWorksBridge().inspect_sketch_status(
            sketch_name=sketch_name,
            component_name=component_name,
            target_pid=target_pid,
        )

    @mcp.tool()
    def capture_mate_focus(
        mate_name: str,
        output_dir: str,
        width_px: int = 1280,
        height_px: int = 800,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Isolate a mate's connected components, highlight its entities, capture close-up views, and restore visibility."""
        return DotNetSolidWorksBridge().capture_mate_focus(
            mate_name=mate_name,
            output_dir=output_dir,
            width_px=width_px,
            height_px=height_px,
            target_pid=target_pid,
        )

    @mcp.tool()
    def capture_labeled_overview(
        output_dir: str,
        views: list[str] | None = None,
        width_px: int = 1280,
        height_px: int = 800,
        apply_distinct_colors: bool = True,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Capture multi-view assembly overview paired with a deterministic component color legend (restores original colors)."""
        return DotNetSolidWorksBridge().capture_labeled_overview(
            output_dir=output_dir,
            views=tuple(views) if views else ("isometric", "front", "top", "right"),
            width_px=width_px,
            height_px=height_px,
            apply_distinct_colors=apply_distinct_colors,
            target_pid=target_pid,
        )

    @mcp.tool()
    def list_installed_addins() -> dict[str, Any]:
        """Discover installed SolidWorks add-ins from Windows Registry plus bound SolidWorks revision."""
        return DotNetSolidWorksBridge().list_installed_addins()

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

    @mcp.tool()
    def ingest_knowledge_folder(
        knowledge_dir: str | None = None,
        db_path: str | None = None,
        use_embeddings: bool = True,
        force_reindex: bool = False,
    ) -> dict[str, Any]:
        """Ingest .md/.txt/.pdf guides from knowledge/ into DuckDB RAG (Gemini + offline BM25)."""
        with KnowledgeStore(db_path=db_path) as store:
            result = store.ingest_folder(
                knowledge_dir=knowledge_dir,
                use_embeddings=use_embeddings,
                force_reindex=force_reindex,
            )
            return result.model_dump()

    @mcp.tool()
    def consult_design_guide(
        topic: str,
        user_context: str = "",
        mode: MentorMode = "engineering",
        db_path: str | None = None,
        use_llm: bool = True,
    ) -> dict[str, Any]:
        """Consult Senior SolidWorks Mentor & RAG store; reframes 'I don't know' with loose anchors."""
        with KnowledgeStore(db_path=db_path or ":memory:") as store:
            result = run_consult_design_guide(
                topic=topic,
                user_context=user_context,
                mode=mode,
                store=store,
                use_llm=use_llm,
            )
            return result.model_dump()

    @mcp.tool()
    def finalize_design_plan(
        design_name: str,
        requirements_summary: str = "",
        mode: MentorMode = "engineering",
        target_process: str | None = None,
        material: str | None = None,
        scale_factor: float = 1.0,
        parameters: dict[str, float] | None = None,
        delegate_defaults: bool = True,
        db_path: str | None = None,
        use_llm: bool = True,
    ) -> dict[str, Any]:
        """Generate an Equation-Driven SolidWorks Build Blueprint with Global Variables & datum steps."""
        with KnowledgeStore(db_path=db_path or ":memory:") as store:
            blueprint = run_finalize_design_plan(
                design_name=design_name,
                requirements_summary=requirements_summary,
                mode=mode,
                target_process=target_process,
                material=material,
                scale_factor=scale_factor,
                parameters=parameters,
                delegate_defaults=delegate_defaults,
                store=store,
                use_llm=use_llm,
            )
            return blueprint.model_dump()

    @mcp.tool()
    def adjust_design_equations(
        blueprint_payload: dict[str, Any],
        adjustment_instruction: str = "",
        scale_factor: float | None = None,
        variable_overrides: dict[str, float] | None = None,
        snap_standard_hardware: bool = True,
    ) -> dict[str, Any]:
        """Scale or tweak SolidWorks Global Variables & Equations without rebuilding from scratch."""
        blueprint = EquationDrivenBlueprint.model_validate(blueprint_payload)
        report = run_adjust_design_equations(
            blueprint=blueprint,
            adjustment_instruction=adjustment_instruction,
            scale_factor=scale_factor,
            variable_overrides=variable_overrides,
            snap_standard_hardware=snap_standard_hardware,
        )
        return report.model_dump()

    @mcp.tool()
    def plan_assembly_blueprint(
        mechanism_request: str,
        assembly_name: str | None = None,
        mode: MentorMode = "engineering",
        target_process: str = "cnc_3axis",
        scale_factor: float = 1.0,
        variable_overrides: dict[str, float] | None = None,
        db_path: str | None = None,
        use_embeddings: bool = True,
    ) -> dict[str, Any]:
        """Decompose a multi-part mechanism into custom/COTS BOM, shared equations, mate contracts, and build order."""
        with KnowledgeStore(db_path=db_path or ":memory:") as store:
            bp = run_plan_assembly_blueprint(
                mechanism_request=mechanism_request,
                assembly_name=assembly_name,
                mode=mode,
                target_process=target_process,
                scale_factor=scale_factor,
                variable_overrides=variable_overrides,
                store=store,
                use_embeddings=use_embeddings,
            )
            return bp.model_dump()

    @mcp.tool()
    def inspect_assembly_context(
        step_path: str,
        contact_tol_mm: float = 0.05,
        clearance_horizon_mm: float = 5.0,
        include_live_sw_mates: bool = False,
        backend: BridgeBackend | None = None,
    ) -> dict[str, Any]:
        """Map a pre-made STEP assembly's solids, adjacency graph, holes, and coaxial interfaces."""
        ctx = run_inspect_assembly_context(
            step_path=step_path,
            contact_tol_mm=contact_tol_mm,
            clearance_horizon_mm=clearance_horizon_mm,
        )
        payload: dict[str, Any] = ctx.model_dump()
        if include_live_sw_mates:
            active_backend = _resolve_mcp_backend(backend)
            mates_res = (
                DotNetSolidWorksBridge().inspect_assembly_mates()
                if active_backend == "dotnet"
                else SolidWorksBridge().inspect_assembly_mates()
            )
            payload["live_solidworks_mates"] = mates_res.model_dump()
        return payload

    @mcp.tool()
    def plan_assembly_change(
        assembly_context_payload: dict[str, Any],
        change_request: str,
        target_solid_id: str | None = None,
        sw_mates_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Compute ripple effects across parts, mating holes, coaxial alignments, and mates for an assembly edit."""
        ctx = AssemblyContextMap.model_validate(assembly_context_payload)
        sw_mates = (
            SolidWorksAssemblyMatesResult.model_validate(sw_mates_payload)
            if sw_mates_payload is not None
            else None
        )
        plan = run_plan_assembly_change(
            assembly_context=ctx,
            change_request=change_request,
            target_solid_id=target_solid_id,
            sw_mates=sw_mates,
        )
        return plan.model_dump()

    @mcp.tool()
    def discover_solidworks_actions(
        query: str = "",
        workbench: WorkbenchName | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Search the 50+ SolidWorks action catalog across 8 workbenches for low-token dynamic discovery."""
        res = run_discover_solidworks_actions(query=query, workbench=workbench, limit=limit)
        return res.model_dump()

    @mcp.tool()
    def execute_solidworks_action(
        action: str,
        params: dict[str, Any] | None = None,
        rollback_on_error: bool = True,
        backend: BridgeBackend | None = None,
        target_pid: int | None = None,
        allow_spawn: bool = False,
    ) -> dict[str, Any]:
        """Execute a live SolidWorks COM action (Python or .NET backend) with MMGS guards & EditUndo2 rollback."""
        active_backend = _resolve_mcp_backend(backend)
        res = SolidWorksExecutor(backend=active_backend).execute(
            action=action,
            params=params,
            rollback_on_error=rollback_on_error,
            target_pid=target_pid,
            allow_spawn=allow_spawn,
        )
        return res.model_dump()

    @mcp.tool()
    def execute_solidworks_batch(
        actions: list[dict[str, Any]],
        stop_on_error: bool = True,
        rollback_on_error: bool = True,
        backend: BridgeBackend | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Execute a batch of SolidWorks COM actions sequentially in one MCP call, returning per-step results & GetWhatsWrong."""
        active_backend = _resolve_mcp_backend(backend)
        res = SolidWorksExecutor(backend=active_backend).execute_batch_report(
            actions=actions,
            stop_on_error=stop_on_error,
            rollback_on_error=rollback_on_error,
            backend=active_backend,
            target_pid=target_pid,
        )
        return res.model_dump()

    @mcp.tool()
    def capture_solidworks_visual(
        output_dir: str,
        views: list[str] | None = None,
        width_px: int = 1280,
        height_px: int = 800,
        density_kg_m3: float = 2700.0,
        convert_to_png: bool = True,
        backend: BridgeBackend | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Capture multi-view SolidWorks viewport images (Python or .NET backend) + mass/bounds + GetWhatsWrong."""
        active_backend = _resolve_mcp_backend(backend)
        res = run_capture_solidworks_visual(
            output_dir=output_dir,
            views=tuple(views) if views else ("isometric", "front", "top", "right"),
            width_px=width_px,
            height_px=height_px,
            density_kg_m3=density_kg_m3,
            convert_to_png=convert_to_png,
            backend=active_backend,
            target_pid=target_pid,
        )
        return res.model_dump()

    @mcp.tool()
    def consult_engineering_brain(
        request: str,
        manufacturing_process: str | None = None,
        machine_name: str | None = None,
        nozzle_mm: float | None = None,
        material: str | None = None,
        db_path: str | None = None,
    ) -> dict[str, Any]:
        """Consult the Engineering Brain DuckDB store for anatomy breakdown, DFM/nozzle trade-offs, SolidWorks playbook, and verified recipes."""
        with EngineeringBrainStore(db_path=db_path) as brain:
            res = brain.consult(
                request=request,
                manufacturing_process=manufacturing_process,
                machine_name=machine_name,
                nozzle_mm=nozzle_mm,
                material=material,
            )
            return res.model_dump()

    @mcp.tool()
    def cache_engineering_knowledge(
        kind: BrainRecordKind,
        key: str,
        payload: dict[str, Any],
        source_url: str | None = None,
        db_path: str | None = None,
    ) -> dict[str, Any]:
        """Persist a web-learned printer spec, anatomy card, manufacturing profile, playbook, or verified recipe in DuckDB."""
        with EngineeringBrainStore(db_path=db_path) as brain:
            res = brain.cache_knowledge(
                kind=kind,
                key=key,
                payload=payload,
                source_url=source_url,
            )
            return res.model_dump()

    @mcp.tool()
    def discover_sw_commands(
        query: str = "",
        category: str = "",
        limit: int = 40,
    ) -> dict[str, Any]:
        """Search all ~2,000+ reflected SolidWorks swCommands_e commands on the .NET sidecar."""
        return DotNetSolidWorksBridge().discover_sw_commands(query=query, category=category, limit=limit)

    @mcp.tool()
    def run_sw_command(
        command_id: int | None = None,
        command_name: str | None = None,
        new_title: str = "",
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Execute any SolidWorks swCommands_e menu/toolbar command via ISldWorks::RunCommand."""
        return DotNetSolidWorksBridge().run_sw_command(
            command_id=command_id,
            command_name=command_name,
            new_title=new_title,
            target_pid=target_pid,
        )

    @mcp.tool()
    def get_active_pmp_state(
        target_pid: int | None = None,
        max_elements: int = 120,
        filter_text: str | None = None,
    ) -> dict[str, Any]:
        """Read visible controls of the active SolidWorks window/PropertyManagerPage via PID-locked Windows UIA."""
        return DotNetSolidWorksBridge().get_active_pmp_state(
            target_pid=target_pid,
            max_elements=max_elements,
            filter_text=filter_text,
        )

    @mcp.tool()
    def uia_action(
        operation: Literal["click", "invoke", "set_value", "toggle", "select", "expand"],
        name: str | None = None,
        automation_id: str | None = None,
        control_type: str | None = None,
        value: str | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Interact with any PID-locked SolidWorks UIA control (PMP textbox, checkbox, button, tree, ribbon)."""
        return DotNetSolidWorksBridge().uia_action(
            operation=operation,
            name=name,
            automation_id=automation_id,
            control_type=control_type,
            value=value,
            target_pid=target_pid,
        )

    @mcp.tool()
    def gui_click_grounded(
        x: int,
        y: int,
        hwnd: int | None = None,
        target_pid: int | None = None,
        button: Literal["left", "right"] = "left",
        double_click: bool = False,
    ) -> dict[str, Any]:
        """Last-resort PID-locked Win32 client-coordinate click inside the owned SolidWorks window."""
        return DotNetSolidWorksBridge().gui_click_grounded(
            x=x,
            y=y,
            hwnd=hwnd,
            target_pid=target_pid,
            button=button,
            double_click=double_click,
        )

    @mcp.tool()
    def gui_drag_grounded(
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        hwnd: int | None = None,
        target_pid: int | None = None,
        button: Literal["left", "right", "middle"] = "left",
        steps: int = 10,
    ) -> dict[str, Any]:
        """Last-resort PID-locked Win32 client-coordinate drag (orbit, pan, drag-drop, slider)."""
        return DotNetSolidWorksBridge().gui_drag_grounded(
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            hwnd=hwnd,
            target_pid=target_pid,
            button=button,
            steps=steps,
        )

    @mcp.tool()
    def gui_send_keys(
        keys: str,
        hwnd: int | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Last-resort PID-locked Win32 keystrokes (supports {ENTER}, {ESC}, {TAB}, {F5}, and Unicode text)."""
        return DotNetSolidWorksBridge().gui_send_keys(
            keys=keys,
            hwnd=hwnd,
            target_pid=target_pid,
        )

    @mcp.tool()
    def gui_capture_window(
        output_path: str,
        hwnd: int | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Capture the owned SolidWorks window or modal dialog to a 24-bit BMP via PrintWindow/BitBlt."""
        return DotNetSolidWorksBridge().gui_capture_window(
            output_path=output_path,
            hwnd=hwnd,
            target_pid=target_pid,
        )

    @mcp.tool()
    def snapshot_assembly(target_pid: int | None = None) -> dict[str, Any]:
        """Record a baseline Transform2 + mate + GetWhatsWrong snapshot before editing."""
        return DotNetSolidWorksBridge().snapshot_assembly(target_pid=target_pid)

    @mcp.tool()
    def assembly_diff(pos_tol_mm: float = 0.01, target_pid: int | None = None) -> dict[str, Any]:
        """Compare live assembly state against the last snapshot_assembly baseline."""
        return DotNetSolidWorksBridge().assembly_diff(pos_tol_mm=pos_tol_mm, target_pid=target_pid)

    @mcp.tool()
    def run_sw_python(
        code: str | None = None,
        script_path: str | None = None,
        working_dir: str | None = None,
        timeout_sec: int = 90,
    ) -> dict[str, Any]:
        """Guarded COM escape hatch for any SolidWorks API call not yet wrapped as a named action (enforces 1 SLDWORKS.exe & blocks Dispatch)."""
        return DotNetSolidWorksBridge().run_python(
            code=code,
            script_path=script_path,
            working_dir=working_dir,
            timeout_sec=timeout_sec,
        )

    @mcp.prompt(
        name="senior_solidworks_mentor",
        title="Senior SolidWorks Mentor",
        description=(
            "Guides CAD agents through Consult Brain -> Plan -> Discover -> Execute Live -> Visual Lookback -> "
            "Rollback/Fix -> Audit across single parts, multi-part mechanisms, and pre-made assemblies."
        ),
    )
    def senior_solidworks_mentor(
        goal: str = "mechanical design",
        mode: MentorMode = "engineering",
    ) -> str:
        """Return structured Senior SolidWorks Mentor instructions for any MCP client."""
        return (
            f"You are a Senior SolidWorks Mentor operating in '{mode}' mode for: {goal}.\n"
            "Follow this complete Consult Brain -> Clarify/Research -> Plan -> Discover -> Execute Live -> Visual Lookback -> Audit loop:\n"
            "0. ZERO-BIAS CLARIFY-FIRST, NATIVE MCP ONLY & WEB RESEARCH GATE: Even for a 1-line prompt like 'Build this' "
            "or 'Design this in SolidWorks' plus a reference photo, call `consult_engineering_brain(request=..., manufacturing_process=..., ...)` FIRST.\n"
            "   - NATIVE_MCP_ONLY: Drive SolidWorks directly through swd-mcp MCP tools (execute_solidworks_action, capture_solidworks_visual, inspect_assembly_mates, audit_step_file) - do NOT write or run standalone Python build scripts!\n"
            "   - OBSERVABILITY & DIALOGS: Also use `get_sw_health_and_memory`, `list_sw_dialogs`, `respond_sw_dialog`, `inspect_assembly_tree`, `inspect_component_features`, `inspect_sketch_status`, `capture_mate_focus`, and `capture_labeled_overview`.\n"
            "   - MUST_CLARIFY_FIRST: If `must_clarify_first=True` (manufacturing_process is None or scale/size or functional-vs-display are unstated), "
            "STOP and ask the user these 2-3 clarifying questions BEFORE calling any SolidWorks CAD creation tools, unless the user already answered them in the prompt.\n"
            "   - WEB RESEARCH GATE: If `needs_web_research=True` for any unseen product, research real-world parts, dimensions, and physics online "
            "and cache via `cache_engineering_knowledge` BEFORE modeling, then declare a Joint & DOF Table (`fixed_bonded`, `fastened_threaded`, `kinematic_moving`).\n"
            "1. OUTER AESTHETIC ENVELOPE + INTERNAL MECHANICAL CORE: NEVER simplify sculpted silhouettes, dual-leg arches, "
            "revolved stepped skirts, flared trim collars, control knobs/buttons, or fluted grilles into plain cylinders/boxes "
            "to pass DFM. Carve <= 1.0 mm styling flutes/recesses into thicker structural walls (e.g. 3.5 mm wall - 1.0 mm "
            "flute = 2.5 mm remaining solid web) so BOTH aesthetics and DFM pass. Plan equations via `consult_design_guide` / "
            "`plan_assembly_blueprint`, lock them with `finalize_design_plan` (refining with `adjust_design_equations`), and "
            "for existing assemblies call `inspect_assembly_context` + `plan_assembly_change`.\n"
            "2. DISCOVER ACTIONS, IMPORT COTS STEP & TAG NAMED FACES: Call `discover_solidworks_actions` first. "
            "Import off-the-shelf STEP hardware (McMaster bolts, bearings, jacks) via `import_step_component` when appropriate. "
            "While building each part alone, tag functional mating interfaces (`PivotBore`, `SeatingFace`, `SpigotFace`, `CounterboreSeat`) via "
            "`name_face_by_ray`, enforce `GetConstrainedStatus == 3`, and mate deterministically via `add_mate_by_entity_name` "
            "(also supporting standard planes like `'Right Plane@MicBody-1'`) instead of ray-selection retry loops.\n"
            "3. BIND VISIBLE SOLIDWORKS & EXECUTE LIVE (SUB-ASSEMBLY DECOMPOSITION RULE): Reuse the user's open SolidWorks window (`bound_pid` / `bound_hwnd`); "
            "NEVER spawn hidden background duplicates (`allow_spawn=False`). Run `execute_solidworks_action` or `execute_solidworks_batch` with `rollback_on_error=True`.\n"
            "   - MANDATORY SUB-ASSEMBLY DECOMPOSITION (>8 PARTS OR MULTI-SUBSYSTEM): Any complex assembly (>8 parts or multi-subsystem mechanisms like chassis + drive + moving linkages) "
            "MUST be decomposed into modular sub-assemblies (e.g., rigid chassis sub-assembly, drive sub-assembly, articulating linkage sub-assembly), verified individually "
            "(visual + `GetWhatsWrong == 0`), then assembled at the top level using `execute_solidworks_batch`, `Transform2` reference poses (`inspect_assembly_transforms` / `transform_matrix` / `rotation_deg` in `add_component`), "
            "and `set_component_solving(flexible=True)` for moving sub-assemblies.\n"
            "4. DUAL-SCORE ACCEPTANCE GATE (VISUAL + SECTION + EXPLODED + STEP): Do NOT finish until BOTH pass: "
            "(a) Visual Gate — `capture_solidworks_visual` silhouette/detail comparison against reference image + "
            "`capture_section_view` + `capture_exploded_view`; (b) Mechanical Gate — `audit_step_file` (pass explicit "
            "`manufacturing_process`, 0 RED findings, `BREP-001` watertight, real threaded fasteners, true moving DOFs with NO Parallel lock), "
            "`check_fit_and_dfm`, `audit_kinematics_and_access`, and `inspect_solidworks_active` (0 mate errors, 0 GetWhatsWrong)."
        )

    return mcp


def main() -> None:
    """Run the swd-mcp MCP server over stdio."""
    server = create_server()
    server.run()


if __name__ == "__main__":
    main()
