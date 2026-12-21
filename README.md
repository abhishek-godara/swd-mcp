# SolidWorks MCP (`swd-mcp`)

Complete, source-verified, clean-room neuro-symbolic Mechanical CAD AI & SolidWorks MCP system (`v0.5.0`) — paired with the full discovery corpus and architectural blueprints.

> **Engineering Notice:** All solver outputs and calculation receipts are **Decision Support Only — Requires Licensed PE Verification**.

---

## Quick Start (`v0.5.0`)

### 1. Environment Setup (Windows, Python >= 3.11)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev,cad]"
```

### 2. Run the Test Suite

```powershell
.\.venv\Scripts\pytest.exe -v
```

### 3. Run the MCP Server (`stdio`)

The `swd-mcp` CLI entry point launches an `mcp` 2.x `MCPServer` over stdio exposing 29 tools and the `senior_solidworks_mentor` MCP prompt:
- `discover_solidworks_actions` — Searches the 78-action catalog across 8 SolidWorks workbenches for low-token parameter & pitfall discovery
- `get_sw_health_and_memory` — Reports `SLDWORKS.exe` PIDs, visible tabs vs internally loaded refs (`<= 2` visible-tab cap), process/system RAM, hang state, and active dialogs
- `list_sw_dialogs` / `respond_sw_dialog` — Enumerates stuck SolidWorks `#32770`/warning popups (body text, buttons, risk level, optional BMP crop) and clicks an explicit button safely
- `inspect_assembly_mates` — Traverses live assembly components and every `IMate2` with connected `IMateEntity2` geometry, alignment, limits, dims, and error codes (no STEP export required)
- `inspect_assembly_tree` / `inspect_component_features` / `inspect_sketch_status` — Live hierarchy, FeatureManager parent/child tree, and sketch constrained status with unconstrained points/DOFs
- `capture_mate_focus` / `capture_labeled_overview` — Isolates/highlights a mate's connected entities and captures color-legend overviews, restoring visibility/colors in `finally`
- `list_installed_addins` — Discovers installed SolidWorks add-ins from Windows Registry and bound SolidWorks revision
- `execute_solidworks_action` — Executes live SolidWorks COM actions with MMGS `mm->m`/`deg->rad` conversions, `AddToDB=True`, `GetWhatsWrong` checks, and automatic `EditUndo2` rollback
- `capture_solidworks_visual` — Captures multi-view SolidWorks PNG/BMP renders (`ViewZoomtofit2` + `GraphicsRedraw2`), mass properties, bounding box, and `GetWhatsWrong` status for visual self-correction
- `ingest_knowledge_folder` — Indexes `.md`/`.txt`/`.pdf` guides in `knowledge/` into DuckDB (`models/gemini-embedding-001` + offline BM25) with SHA-256 deduplication and `25.0 GB` budget tracking
- `consult_design_guide` — Senior SolidWorks Mentor (`engineering` / `quick` modes) with RAG grounding, plain-English reframing, and loose relatable size anchors when users say `"I don't know"`
- `finalize_design_plan` — Emits an Equation-Driven SolidWorks Build Blueprint with `global_variables`, `Tools -> Equations` text, datum-first feature steps, and `assumptions_log`
- `adjust_design_equations` — Scales or tweaks Global Variables (e.g., `"scale 1.5x"`) and re-evaluates dependent equations in-place without rebuilding
- `plan_assembly_blueprint` — Decomposes complex multi-part mechanisms into `custom` vs `cots_hardware` BOMs, Shared Master Skeleton cross-part equations, Mate Contracts, and topological build order
- `inspect_assembly_context` — Maps any pre-made STEP assembly (solids, adjacency graph, holes/shafts, aligned/misaligned coaxial interfaces) and optionally live SolidWorks mates
- `plan_assembly_change` — Computes ripple effects across parts, holes, coaxial alignments, and mate conflicts before editing an assembly
- `clarify_design_intent` — `DesignIntentIR` validation, Suh FR–DP coupling check, `SpecPoisoningError` guardrail, and high-EVPI clarifying questions
- `check_fit_and_dfm` — ISO 286 fits (`isofits`) with Type III Hardcoat Anodize 50/50 fit-trap detector, CNC DFM checks (130% corner radius, thin walls, $L/D$ ratio), DuckDB ISO 273 / DIN 338 lookups, and SHA-256 PE Calculation Receipt
- `audit_step_file` — Multi-engine STEP audit (`build123d`/OCCT + `quiddity` Rust AFR + `trimesh`) returning Red/Yellow/Green JSON & Markdown reports
- `generate_sample_step` — Parametric `clean` and intentionally `flawed` STEP assembly generator
- `inspect_solidworks_active` — Fail-closed SolidWorks COM inspection (`ok` / `unavailable` / `blocked`) with `GetWhatsWrong` diagnostics and STEP AP214/AP242 export
- `audit_kinematics_and_access` — Screw-Theory Constraint Jacobian SVD diagnostics ($M = 6(N-1) - \operatorname{rank}(J_c)$, nullspace DOFs, benign redundancy vs contradictory mates) and two-stage OCCT socket/hex-key clearance sweep (`install_order` vs `final_assembly`)

```powershell
.\.venv\Scripts\swd-mcp.exe
```

### 4. Optional `.NET 8` Early-Bound COM Sidecar (`dotnet/solidworks-bridge` branch)

To compare early-bound C# `.NET 8` COM automation (`IOleMessageFilter` STA + Win32 `#32770` dialog watchdog) side-by-side against pure-Python `pywin32`:

```powershell
dotnet build dotnet/SwCadAi.DotNetBridge/SwCadAi.DotNetBridge.csproj -c Release
.\dotnet\SwCadAi.DotNetBridge\bin\Release\net8.0-windows\SwCadAi.DotNetBridge.exe http://127.0.0.1:8788/
```

Then switch any tool or session to the `.NET` backend via `SW_CAD_AI_BACKEND=dotnet` (or `backend="dotnet"`):

```powershell
$env:SW_CAD_AI_BACKEND = "dotnet"
.\.venv\Scripts\swd-mcp.exe
```

### 5. Sample Demo Artifacts (`./samples/`)

- [`samples/clean_bracket_assembly.step`](./samples/clean_bracket_assembly.step) — Clean parametric bolted bracket assembly (passes all audits: `0 RED`).
- [`samples/flawed_bracket_assembly.step`](./samples/flawed_bracket_assembly.step) — Intentionally flawed assembly with 2.0 mm Z-overlap solid interference, 0.6 mm thin wall, sharp `R=0` internal pocket corners, and empty coaxial M6 bolt holes.
- [`samples/flawed_audit_report.md`](./samples/flawed_audit_report.md) — Generated Red/Yellow/Green audit report for the flawed assembly (`5 RED | 0 YELLOW | 1 GREEN`).

See [ARCHITECTURE.md](./ARCHITECTURE.md) and [CHANGELOG.md](./CHANGELOG.md) for full module details.

---

## Start Here (Master Synthesis Reports)

1. **[01_Everything_That_Already_Exists.md](./01_Everything_That_Already_Exists.md)** — Verified inventory and technical breakdowns of SolidWorks/CAD MCP servers, commercial platforms, ECAD-MCAD/PLM/slicer/WebCAD tools, 200+ academic papers & runnable open weights, official SolidWorks APIs, and open geometry/solver/DFM stacks.
2. **[02_Unexpected_Technologies_And_Hidden_Methods.md](./02_Unexpected_Technologies_And_Hidden_Methods.md)** — Deep dive into hidden mechanisms, mathematical methods, CAD failure traps, CS architectures, and legal/copyright/TOS guardrails discovered beyond the prompt.
3. **[03_Deep_Architecture_Synthesis_And_Build_Blueprints.md](./03_Deep_Architecture_Synthesis_And_Build_Blueprints.md)** — Unified 5-layer neuro-symbolic architecture, 5 concrete ways to build the system (student MVP to local RTX GPU to native SolidWorks `xCAD.NET` + `SwPy` + `WebView2` to RLVR), clean-room legal matrix, 15+ newly unlocked capabilities, and a 4-phase roadmap.

## Full Domain Research Dossiers (`./research/`)

- **[01_cad_agents_mcp.md](./research/01_cad_agents_mcp.md)** — Existing AI-to-CAD tools, SolidWorks/FreeCAD/Fusion/Onshape/Rhino MCPs, commercial copilots, ECAD-MCAD & PLM/slicer MCPs, WebCAD viewers.
- **[02_cad_papers_models.md](./research/02_cad_papers_models.md)** — Academic literature (2018–Nov 2026), B-Rep & code-CAD foundation models, datasets & license ledger, student GPU/VRAM feasibility & single-GPU RLVR recipes.
- **[03_sw_kernels_apis.md](./research/03_sw_kernels_apis.md)** — SolidWorks COM internals & 2025/2026 traps, Design Checker/Utilities/Document Manager/PDM Pro APIs, `SwPy` vs `xCAD.NET`, OCCT 8.0.1 `BRepGraph`, `quiddity`, `specify-core`, `cadtokens`, CircuitWorks/IDX, WebCAD WASM kernels.
- **[04_eng_rules_dfm.md](./research/04_eng_rules_dfm.md)** — Legal clean-room standards, KBE (`MOKA`, `DRed`), ontologies (`IOF`, `QUDT`, `STP2OWL`), rule engines (`zen-engine`, `z3-solver`, `pySHACL`), ISO 286/GD&T/bearings/gears/fasteners/O-rings/coatings, CNC workholding & ToolBit snapping, ECAD clearances, OSHA guarding & AI liability.
- **[05_assembly_audit.md](./research/05_assembly_audit.md)** — Screw-theory Jacobian SVD diagnostics, ASP/DBG/NDBG/`ASAP`, two-stage wrench access, missing hardware/gear-mesh/sheet-metal/weldment/running-state audits, B-Rep diff/dedup (`SpectraBRep`), 3-2-1 workholding, `potpourri3d` 3D creepage, `ISO 13854` finger-pinch sweeps, and TNP-safe write-back.
- **[06_agent_arch_ux.md](./research/06_agent_arch_ux.md)** — Proactive clarification (`EVPI`, `ClarifyGPT`, `SAGE-Agent`, `Pahl & Beitz`, `Suh Axiomatic Design`, `EARS`, `SysML v2`), neuro-symbolic IR, `OpenEvolve`, Google Gemini/ADK vs local hybrid stacks, Red/Yellow/Green WebCAD UX, should-costing & EU AI Act receipts.
- **[07_verification_and_gaps.md](./research/07_verification_and_gaps.md)** — Independent verification log across all 3 waves (`12/12` factual/ToS catches resolved; legal & license hygiene confirmed).
