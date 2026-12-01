# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-01

### Added
- **Repository & Packaging:** Initialized Git on `main`, added MIT `LICENSE`, `.gitignore`, `ARCHITECTURE.md`, and `pyproject.toml` (`sw-cad-ai`, `src/sw_cad_ai/` layout, `sw-cad-ai` CLI entry point).
- **Layer 1 (`sw_cad_ai.intent`):** Implemented `DesignIntentIR` with EARS `DEMAND`/`WISH` tagging, `SpecParameter` confirmation & provenance tracking, Suh FR–DP coupling analyzer (`UNCOUPLED` / `DECOUPLED` / `COUPLED`), `assert_ready_for_cad()` raising `SpecPoisoningError` on unconfirmed critical specs, and high-EVPI `ClarifierEngine`.
- **Layer 2 (`sw_cad_ai.solvers`):** Implemented clean-room ISO 286 fit analysis (`isofits`) with Type III Hardcoat Anodize 50/50 coating fit-trap detection, embedded DuckDB `StandardsStore` (ISO 273 clearance holes M3–M16, DIN 338 metric drills, common engineering alloys), CNC/DFM checker (130% internal corner radius rule, thin-wall check, hole $L/D$ ratio), Z3 worst-case tolerance stack solver with `unsat_core` conflict explanation, and SHA-256 `CalculationReceipt` generator with mandatory `"Decision Support Only — Requires Licensed PE Verification"` banner.
- **Layer 3 (`sw_cad_ai.bridge`):** Implemented `HeadlessBridge` kernel discovery and fail-closed `SolidWorksBridge` (`ok` / `unavailable` / `blocked`) verifying `SLDWORKS.exe` status, inspecting active document metadata/units/`GetWhatsWrong` items, and exporting active documents to STEP with `swStepAP` preference restoration.
- **Layers 4 & 5 (`sw_cad_ai.auditor`):** Implemented parametric `build123d` clean and flawed STEP assembly fixtures and multi-engine `audit_step_file()` (`build123d`/OCCT + `quiddity` Rust STEP AFR + `trimesh`) checking B-Rep/watertightness, multi-solid interference ($\text{mm}^3$), coaxial empty fastener holes, sharp/under-radiused internal corners, and thin walls (`< 1.0 mm`), returning Red/Yellow/Green `AuditReport` (JSON + Markdown).
- **MCP Surface (`sw_cad_ai.mcp_server`):** Wired `mcp` 2.x `MCPServer` stdio server exposing `clarify_design_intent`, `check_fit_and_dfm`, `audit_step_file`, `generate_sample_step`, and `inspect_solidworks_active`.
- **Samples & Verification:** Generated demo artifacts in `samples/` (`clean_bracket_assembly.step`, `flawed_bracket_assembly.step`, `flawed_audit_report.md`) and full `pytest` suite (`tests/test_smoke.py`, `tests/test_intent_and_solvers.py`, `tests/test_step_auditor.py`, `tests/test_mcp_and_bridge.py`).
