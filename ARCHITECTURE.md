# `sw-cad-ai` v0.1.0 Architecture Specification

Distilled from [03_Deep_Architecture_Synthesis_And_Build_Blueprints.md](./03_Deep_Architecture_Synthesis_And_Build_Blueprints.md).

## Design Principles

1. **Neuro-Symbolic Separation:** Separate intent elicitation, deterministic engineering math/rules, geometry compilation, and multi-tier B-Rep/kinematic auditing. Never pass unconfirmed or guessed design intent directly to CAD generation.
2. **Clean-Room Permissive Stack:** Core runtime and dependencies stay strictly MIT / Apache-2.0 / BSD-compatible (e.g., `pydantic`, `pint`, `z3-solver`, `duckdb`, `mcp`, `build123d`, `trimesh`, `isofits`, `quiddity`). Copyleft tools (e.g., CalculiX, Gmsh, PyMeshLab) are isolated behind CLI subprocess boundaries if added later.
3. **Datum-First & TNP-Safe Execution:** Build models against explicit datums and persistent geometric references rather than brittle transient topological indices.

---

## System Data Flow

```text
User / Client
     │
     ▼
mcp_server  (MCP tool surface & structured receipts)
     │
     ├──► intent   (3-tier elicitation -> EARS requirements -> DesignIntentIR)
     │
     ├──► solvers  (DuckDB standards + Pint units + Z3 QF_NRA constraint checks)
     │
     ├──► bridge   (Headless Code-CAD / STEP & SolidWorks COM / MCP execution)
     │
     └──► auditor  (Multi-tier STEP/B-Rep, interference, fastener & DFM checks)
```

---

## v0.1.0 Module Breakdown (`src/sw_cad_ai/`)

### 1. `intent` — Proactive Elicitation & Digital Thread
- **Role (Layer 1):** Transforms ambiguous engineering prompts into validated, unambiguous specifications before any geometry is generated.
- **Responsibilities:**
  - 3-tier clarification state machine (`DEMAND` vs. `WISH` EARS requirements).
  - Strongly typed Pydantic `DesignIntentIR` schema capturing envelope, loads, materials, interfaces, fits, and manufacturing constraints.
  - Design rationale / ADR ("tunnel link") stubs so critical walls, clearances, and features retain why they exist across edits.
  - Guardrail: block downstream generation when required `DEMAND` fields remain unconfirmed.

### 2. `solvers` — Engineering Knowledge & Deterministic Constraint Core
- **Role (Layer 2):** Replaces LLM arithmetic guesswork with deterministic units, standards lookups, and formal feasibility proofs.
- **Responsibilities:**
  - **Unit safety:** `pint` unit registry and dimensional consistency checks.
  - **Standards store:** `duckdb`-backed lookup tables (ISO 273 clearance holes, ISO 286 shaft/hole fits, DIN 338 drills, material properties).
  - **Constraint solving:** `z3-solver` (`QF_NRA`) feasibility verification for coupled tolerances, stack-ups, wall thickness, and interference bounds with unsat conflict explanations.
  - Emits verified parameters and structured calculation receipts.

### 3. `auditor` — Multi-Tier B-Rep, Assembly & DFM Auditing
- **Role (Layers 4 & 5):** Audits exported STEP/B-Rep geometry and assemblies for manufacturing, structural, and hardware defects.
- **Responsibilities:**
  - **Tier A (ms):** Fast STEP feature recognition / PMI & gate checks (`quiddity`, `isofits`, schema/CI gates).
  - **Tier B (sec):** Geometric & mesh inspection (`build123d`/OCCT when available, `trimesh` fallback checks for watertightness/bounds/clearance, coaxial empty-hole detection, internal corner radius vs. tool radius, thin-wall checks).
  - Produces structured Red/Yellow/Green findings keyed to persistent face/feature descriptors and human-readable remediation suggestions.

### 4. `bridge` — Dual-Engine CAD Execution Plane
- **Role (Layer 3):** Abstracts headless geometric execution from live Windows SolidWorks automation.
- **Responsibilities:**
  - **Headless lane:** Parametric execution and STEP AP214/AP242 export via open Python CAD kernels (`build123d` / `trimesh` where installed) for fast verification without COM hangs.
  - **SolidWorks lane:** Clean adapter interface targeting typed out-of-process SolidWorks MCP/COM (`soheil-mp/solidworks-mcp` pattern) or in-process `SwPy`/`xCAD.NET` bridges with STA/dialog safety and persistent reference tracking (`GetPersistReference3`).

### 5. `mcp_server` — Model Context Protocol Surface
- **Role (Surface / Orchestration):** Exposes `intent`, `solvers`, `auditor`, and `bridge` capabilities as well-typed MCP tools and resources over `mcp` (`MCPServer`).
- **Responsibilities:**
  - Tool registration for intent validation, tolerance/fit solving, STEP/part auditing, and CAD bridge dispatch.
  - Structured JSON outputs and provenance/calculation receipts suitable for IDE agents, SolidWorks Task Pane (`WebView2`), or CLI clients.
