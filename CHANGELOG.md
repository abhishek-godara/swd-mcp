# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
