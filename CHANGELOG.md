# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.3.1] - 2026-12-27

### Added
- **Tool Profiles (`--profile core|read-only|full`):** Added `core` profile (14 multiplexed tools, 12,471 bytes, ~3,118 est. tokens — **77.8% smaller** schema overhead than `full`) and `read-only` CLI alias while retaining access to all 248 typed actions.
- **Windows Desktop Launcher (`dotnet/SwdMcp.Launcher/`):** Single-file `.NET 8` WinForms tray manager with DPAPI-encrypted pairing token storage, `SWD_DEVICE_TOKEN` env-var passing, `SLDWORKS.exe` status polling, auto-start toggle, and `-EncodedCommand` CLI installer with `uv pip` fallback.
- **CI Build Provenance (`.github/workflows/build-launcher.yml`):** Free GitHub Actions build for `SwdMcp.Launcher.exe` with `SHA256SUMS.txt` and `actions/attest-build-provenance@v2`.

### Fixed
- **MCP `2026-07-28` Header Forwarding (`relay_client.py`):** Forward all safe `mcp-*` headers (`mcp-method`, `mcp-name`, `mcp-param-*`, `mcp-protocol-version`, `mcp-session-id`) and `last-event-id` through the in-memory ASGI bridge so ChatGPT (`openai-mcp/1.0.0`) connects cleanly.
- **Installer Extras (`install.ps1`):** Install `.[cad,remote]` instead of base package so fresh installs include `websockets`, `build123d`, `cadquery-ocp-novtk`, `isofits`, and `quiddity`.

## [0.5.0-dotnet] - 2026-12-01

### Added
- **Early-Bound C# / .NET 8 SolidWorks COM Sidecar (`dotnet/SwCadAi.DotNetBridge/`):** Built `SwCadAi.DotNetBridge` against official SolidWorks 2026 interop assemblies (`SolidWorks.Interop.sldworks.dll`, `SolidWorks.Interop.swconst.dll`) with dedicated STA thread, `IOleMessageFilter` (`StaMessageFilter.cs`), Win32 `#32770` modal dialog watchdog (`DialogWatchdog.cs`), early-bound `SolidWorksDriver.cs` (`AddToDB=True`, MMGS conversions, `IEquationMgr`, `GetWhatsWrong` + `EditUndo2` rollback), and local JSON/HTTP server on `127.0.0.1:8788` (`Program.cs`).
- **Python <-> .NET Backend Toggle (`sw_cad_ai.bridge.dotnet_bridge`):** Added `DotNetSolidWorksBridge` and `SW_CAD_AI_BACKEND=python|dotnet` toggle across `SolidWorksExecutor`, `capture_solidworks_visual`, and `mcp_server/server.py` (`inspect_solidworks_active`, `inspect_assembly_context`, `execute_solidworks_action`, `capture_solidworks_visual`).
- **Verification:** Added `tests/test_dotnet_bridge.py` exercising live compiled `SwCadAi.DotNetBridge.exe` and HTTP/MCP backend switching.

## [0.5.0] - 2026-12-01

### Added
- **Unified SolidWorks Action Catalog (`sw_cad_ai.bridge.sw_catalog`):** Added 54 structured action definitions across all 8 workbenches (`document`, `sketch_2d_3d`, `solid_features`, `surface_and_ref`, `equations_parametric`, `sheet_metal`, `assembly_mates`, `visual_and_analysis`) with `discover_solidworks_actions()` for low-token dynamic discovery.
- **Hardened Live SolidWorks Executor (`sw_cad_ai.bridge.sw_executor`):** Implemented `SolidWorksExecutor` on top of fail-closed `SolidWorksBridge` (`GetActiveObject` + `Dispatch` fallback) covering document lifecycle, 2D/3D sketching (`AddToDB=True` enforced), solid & surface features (`InsertFeatureChamfer`, `HoleWizard5`, `FeatureExtrusion2`, `FeatureCut4`, `FeatureRevolve2`, `FeatureFillet3`, patterns, sweeps, lofts, ref planes/axes), `IEquationMgr` + `ForceRebuild3`, sheet metal flanges/flat-pattern, assembly mates (`coincident`/`concentric`/`parallel`/`perpendicular`/`distance`/`angle`/`gear`/`limit`) & `InterferenceDetectionManager`, and view controls — enforcing MMGS `mm -> m` and `deg -> rad` conversions, post-action `GetWhatsWrong` verification, and automatic `EditUndo2` rollback (`ExecutionStatus.ROLLED_BACK`).
- **Live Visual Lookback (`sw_cad_ai.bridge.sw_visual`):** Implemented `capture_solidworks_visual()` cycling standard views with `ViewZoomtofit2` + `GraphicsRedraw2`, `SaveBMP` -> PNG conversion (via Pillow), `IBody2::GetMassProperties`, bounding box (`GetPartBox`/`GetBox`), and `GetWhatsWrong` summary.
- **MCP Surface (`sw_cad_ai.mcp_server.server`):** Exposed `discover_solidworks_actions`, `execute_solidworks_action`, and `capture_solidworks_visual` (16 total tools) and updated `senior_solidworks_mentor` prompt to drive the Plan -> Discover -> Execute Live -> Visual Lookback -> Rollback/Fix -> Audit loop.
- **Verification:** Added comprehensive suite `tests/test_sw_executor_and_visual.py`.

## [0.4.0] - 2026-12-01

### Added
- **Hierarchical Assembly Blueprint Planner (`sw_cad_ai.assembly.blueprint`):** Implemented `plan_assembly_blueprint()` decomposing complex multi-part mechanisms (such as folding chair scissor linkages and Festo SmartBird-style flapping-wing drives) into `custom` vs `cots_hardware` BOMs, Shared Master Skeleton / cross-part Global Equations with propagation map, explicit Interface & Mate Contract Tables (`Part A <-> Part B`, mate type, ISO fit/clearance, lead-in chamfers), and `graphlib.TopologicalSorter` build order.
- **Pre-Made Assembly Context & Change-Impact Engine (`sw_cad_ai.assembly.takeover`):** Implemented `inspect_assembly_context()` (`build123d`/OCCT + `quiddity`) extracting solids, centroids, volumes, pairwise `INTERFERING`/`TOUCHING`/`CLEARANCE` adjacency edges, cylindrical holes/shafts, and `ALIGNED`/`MISALIGNED`/`DIAMETER_MISMATCH` coaxial interfaces; plus `plan_assembly_change()` tracing ripple effects across parts, holes, coaxial alignments, and mate conflicts.
- **Live SolidWorks Assembly Mate Inspection (`sw_cad_ai.bridge.solidworks_bridge`):** Added fail-closed `SolidWorksBridge.inspect_assembly_mates()` traversing `GetComponents()` and `MateGroup` sub-features (`IMate2`) to report mate errors and conflict resolution guidance.
- **Knowledge Store Deduplication & Disk Budget (`sw_cad_ai.knowledge.store`):** Upgraded `KnowledgeStore` with SHA-256 incremental file deduplication, `max_storage_gb=25.0` budget tracking (`storage_status()`), and added starter guide `knowledge/starter/05_multi_part_mechanisms_and_skeletons.md`.
- **MCP Surface (`sw_cad_ai.mcp_server.server`):** Exposed `plan_assembly_blueprint`, `inspect_assembly_context`, and `plan_assembly_change` (13 total tools) and updated `senior_solidworks_mentor` for multi-part mechanisms and pre-made assembly takeover.
- **Verification:** Added comprehensive suite `tests/test_assembly_blueprint_and_takeover.py`.

## [0.3.0] - 2026-12-01

### Added
- **Starter Clean-Room Knowledge Corpus (`knowledge/starter/`):** Added four engineering & SolidWorks modeling guides (`01_solidworks_parametric_equations.md`, `02_general_mechanical_design_workflow.md`, `03_dfm_across_processes.md`, `04_solidworks_assembly_and_review.md`).
- **DuckDB Hybrid RAG Store (`sw_cad_ai.knowledge.store`):** Implemented `KnowledgeStore` ingesting `.md`/`.txt`/`.pdf` (via optional `pypdf`) from `knowledge/` into DuckDB, supporting Gemini AI Studio embeddings (`models/gemini-embedding-001` via stdlib `urllib` when `GEMINI_API_KEY` is in env/`.env`) combined with built-in offline Okapi BM25 hybrid retrieval.
- **Senior SolidWorks Mentor & Equation-Driven Advisor (`sw_cad_ai.advisor.advisor`):** Implemented `consult_design_guide()`, `finalize_design_plan()`, and `adjust_design_equations()` supporting `mode="engineering"` and `mode="quick"`, plain-language reframing with loose relatable size anchors on `"I don't know"`/`"no idea"`, non-blocking `assumed_default` progression on `"you decide"`, datum-first Equation-Driven SolidWorks Build Blueprints, topological AST equation scaling (`"scale 1.5x"` / variable overrides without rebuilding), and optional Gemini Flash synthesis with deterministic offline fallback.
- **MCP Surface (`sw_cad_ai.mcp_server.server`):** Added 4 new tools (`ingest_knowledge_folder`, `consult_design_guide`, `finalize_design_plan`, `adjust_design_equations` — 10 total tools) plus the `senior_solidworks_mentor` MCP prompt steering clients through the Ask -> Explain/Reframe -> Equation-Driven Build -> Audit loop.
- **Verification & Hygiene:** Added `tests/test_rag_advisor.py` and updated `.gitignore` for `.env`, `knowledge/user_books/`, and `*.duckdb`.

## [0.2.0] - 2026-12-01

### Added
- **Assembly Kinematics Auditor (`sw_cad_ai.auditor.kinematics`):** Implemented Screw-Theory Constraint Jacobian SVD diagnostics (`analyze_assembly_kinematics`) computing true instantaneous mobility $M = 6(N - 1) - \operatorname{rank}(J_c)$, right-nullspace unrestrained DOFs ($\ker(J_c)$), rank-revealing QR dependent-mate attribution, and classification distinguishing Benign Geometric Redundancy ($r > 0, \|\Phi\| \le \epsilon \rightarrow \text{YELLOW}$) from Impossible Contradictory Mates ($r > 0, \|\Phi\| > \epsilon \rightarrow \text{RED}$).
- **Two-Stage Wrench Access Auditor (`sw_cad_ai.auditor.tool_access`):** Implemented `audit_wrench_access()` using `build123d`/OCCT solid sweeps for axial socket/driver clearance and $360^\circ$ hex-key radial swing arcs across both install-order (RED if obstructed) and final/cover-installed assembly states (YELLOW if obstructed only after cover installation), with automatic B-Rep stepped-fastener detection when explicit fastener specs are omitted.
- **6th MCP Tool (`audit_kinematics_and_access`):** Exposed combined Screw-Theory kinematics and two-stage wrench access auditing on `MCPServer` in `sw_cad_ai.mcp_server.server`.
- **Verification (`tests/test_kinematics_and_access.py`):** Added 7 comprehensive tests covering 4-bar linkage mobility, benign redundancy vs contradictory mates, auto-detected STEP fasteners, two-stage install-order vs cover obstruction, hex-key swing sweeps, and end-to-end MCP tool invocation.

### Fixed
- **SolidWorks COM Bridge (`sw_cad_ai.bridge.solidworks_bridge`):** Updated `_default_connect_com()` to fall back to `win32com.client.Dispatch("SldWorks.Application")` when `SLDWORKS.exe` is confirmed running and `GetActiveObject("SldWorks.Application")` fails with COM ROT error `MK_E_UNAVAILABLE` (`-2147221021`), while remaining strictly fail-closed when `SLDWORKS.exe` is absent, `ActiveDoc` is missing, or `GetWhatsWrong` fails.

## [0.1.0] - 2026-12-01

### Added
- **Repository & Packaging:** Initialized Git on `main`, added MIT `LICENSE`, `.gitignore`, `ARCHITECTURE.md`, and `pyproject.toml` (`sw-cad-ai`, `src/sw_cad_ai/` layout, `sw-cad-ai` CLI entry point).
- **Layer 1 (`sw_cad_ai.intent`):** Implemented `DesignIntentIR` with EARS `DEMAND`/`WISH` tagging, `SpecParameter` confirmation & provenance tracking, Suh FR–DP coupling analyzer (`UNCOUPLED` / `DECOUPLED` / `COUPLED`), `assert_ready_for_cad()` raising `SpecPoisoningError` on unconfirmed critical specs, and high-EVPI `ClarifierEngine`.
- **Layer 2 (`sw_cad_ai.solvers`):** Implemented clean-room ISO 286 fit analysis (`isofits`) with Type III Hardcoat Anodize 50/50 coating fit-trap detection, embedded DuckDB `StandardsStore` (ISO 273 clearance holes M3–M16, DIN 338 metric drills, common engineering alloys), CNC/DFM checker (130% internal corner radius rule, thin-wall check, hole $L/D$ ratio), Z3 worst-case tolerance stack solver with `unsat_core` conflict explanation, and SHA-256 `CalculationReceipt` generator with mandatory `"Decision Support Only — Requires Licensed PE Verification"` banner.
- **Layer 3 (`sw_cad_ai.bridge`):** Implemented `HeadlessBridge` kernel discovery and fail-closed `SolidWorksBridge` (`ok` / `unavailable` / `blocked`) verifying `SLDWORKS.exe` status, inspecting active document metadata/units/`GetWhatsWrong` items, and exporting active documents to STEP with `swStepAP` preference restoration.
- **Layers 4 & 5 (`sw_cad_ai.auditor`):** Implemented parametric `build123d` clean and flawed STEP assembly fixtures and multi-engine `audit_step_file()` (`build123d`/OCCT + `quiddity` Rust STEP AFR + `trimesh`) checking B-Rep/watertightness, multi-solid interference ($\text{mm}^3$), coaxial empty fastener holes, sharp/under-radiused internal corners, and thin walls (`< 1.0 mm`), returning Red/Yellow/Green `AuditReport` (JSON + Markdown).
- **MCP Surface (`sw_cad_ai.mcp_server`):** Wired `mcp` 2.x `MCPServer` stdio server exposing `clarify_design_intent`, `check_fit_and_dfm`, `audit_step_file`, `generate_sample_step`, and `inspect_solidworks_active`.
- **Samples & Verification:** Generated demo artifacts in `samples/` (`clean_bracket_assembly.step`, `flawed_bracket_assembly.step`, `flawed_audit_report.md`) and full `pytest` suite (`tests/test_smoke.py`, `tests/test_intent_and_solvers.py`, `tests/test_step_auditor.py`, `tests/test_mcp_and_bridge.py`).
