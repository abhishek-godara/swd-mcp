# AI-to-CAD Tools, SolidWorks/CAD MCP Servers, Commercial Copilots & Code-First CAD AI Systems (2024–Nov 2026)

> **Scope & Purpose:** Unfiltered, source-verified technical survey for designing a **senior-engineer-level AI system for SolidWorks / Mechanical CAD** (targeting a 4th-year Mechanical Engineering workflow using Google APIs, open-source models, and agent tools) that:
> 1. **Interviews first** — asks clarifying engineering questions (loads, fits, tolerances, manufacturing process, material, mating parts) before touching geometry.
> 2. **Reasons with real engineering judgment** — deterministic rulebooks, standard fits, analytical calculations, and DFM constraints.
> 3. **Audits & repairs "trash" 3D CAD models/assemblies** — missing fasteners/washers/pins/threads, impossible mates, bad gear meshing, and manufacturability failures.
>
> **Verification Standard:** All GitHub counts, licenses, languages, and commit dates were pulled directly from `api.github.com` on 2026-11-26; PyPI metadata from `pypi.org/pypi/<pkg>/json`; commercial endpoints via direct HTTP checks (`200 OK`); and architecture/failure-mode internals from repository `README.md`, `DESIGN.md`, `ADR` docs, and technical benchmarks. No fabricated URLs, benchmarks, or private/paywalled sources are included.

---

## 1. Executive Synthesis & Five-Paradigm Architectural Taxonomy

Between 2024 and late 2026, over 80 open-source CAD MCP servers, code-CAD harnesses, and commercial startups emerged. Almost all fail senior mechanical engineering work for the same structural reasons: they treat CAD as *single-shot geometric translation* ("prompt → API call"), ignore Windows/COM concurrency & topological naming instability, dump 15k–59k tokens of flat tool schemas into model context, and rely on naive vision-language (VLM) screenshots instead of B-Rep topology and analytical calculations.

Across the entire ecosystem, every real implementation falls into **five architectural paradigms**:

| Paradigm | Representative Systems | Underlying Mechanism | Verification & Rollback | Context / Token Efficiency | Primary Failure Mode |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Naive Out-of-Process COM Wrappers** | `alisamsam/Solidworks-MCP`, `yimu0824/solidworks-mcp`, `daobataotie/CAD-MCP`, `NeonGlay/inventor-mcp` | Late-bound Python `win32com` / `comtypes` scripts calling `GetActiveObject()` | None (returns COM call boolean or swallows errors) | Medium (~2k–15k tokens) | Fake successes (0-face features, reversed cut/boss), `gen_py` COM cache corruption, locale decimal bugs, modal dialog freezes |
| **2. Typed STA / In-Process Bridges + Deterministic Verification** | `soheil-mp/solidworks-mcp`, `eyfel/mcp-server-solidworks` (SolidPilot), `Cai-aa/CAD-Agent-Hub`, `wzyn20051216/solidworks-automation-skill`, `spkane/freecad-addon-robust-mcp-server`, `jingcheng-chen/rhinomcp` | Typed C# `.NET` STA + `IOleMessageFilter` + Win32 dialog watchdog, or in-CAD socket/REST + IR compiler + dynamic tool discovery | Tier A/B geometric diff + rollback, SQLite journals, fail-closed interference checks (`blocked`), `PreferenceScope` | High when using dynamic discovery (`wzyn`: 3 tools; `U-C4N/Autocad-MCP`: 59,138 → 1,026 tokens; `freecad-ai` reranker: -13.3k) | SW version-specific COM API bugs (pitch ignored, AP242 license downgrade), Windows UAC elevation mismatch, heavy assembly doc leaks |
| **3. Cloud REST / FeatureScript / GPU-Kernel Engines** | Onshape `FeatureScript MCP`, `jarvis-onshape-mcp`, `Zoo` (`zoo-mcp` / KCL), Autodesk Cloud Compute/Data MCP | Cloud REST APIs, FeatureScript code execution, or Vulkan GPU B-Rep server (`KittyCAD`) over WebRTC | Server-side feature regeneration checks + B-Rep error lists | Medium | Cloud lock-in, non-zero per-minute GPU/API cost, missing local assembly mate workflows (Zoo), silent HTTP `200` with internal feature regeneration errors (Onshape) |
| **4. Code-First B-Rep Execution Sandboxes** | `earthtojake/text-to-cad`, `Multi-Agent-CAD`, `ai-cad-labs/ai-cad`, `SimpleCADAPI`, `pzfreo/build123d-mcp`, `AgentCAD`, `SolidCraft`, `vcad` | Python (`CadQuery`/`build123d` over OpenCASCADE `OCP`), C++ (`SimpleCADAPI`), or Rust B-Rep kernels (`SolidCraft`, `vcad` + `loon`) | `BRepCheck_Analyzer`, `check-spec`, multi-pair `BRepExtrema` interference sweeps, CalculiX/MuJoCo loops, severity-weighted regression gates | Highest when modularized (`Multi-Agent-CAD` v2: 1.40M vs 87.46M tokens; `SimpleCADAPI`: up to 6.5x reduction) | **Does not output editable native SolidWorks `.SLDPRT`/`.SLDASM` feature trees** (STEP export only); small models (`<14B`) collapse to Boolean CSG primitives |
| **5. Enterprise Agentic Orchestrators & Physics-AI Platforms** | `Synera`, `Neural Concept` (MCP Bridge), `PhysicsX`, `Luminary Cloud`, `CoLab AutoReview`, `Leo AI`, `MecAgent` | Multi-tool CAx workflow graphs, 3D neural field surrogates, hybrid B-Rep + RAG review, or local `.NET` C# codegen runners | Custom KPI/FEA checks, hybrid deterministic geometric rules + LLM checks | Variable (managed SaaS) | Enterprise pricing/lock-in, telemetry/IP privacy exposure (e.g., MecAgent free-tier full-disk scanning controversy) |

**Headline Empirical Takeaway for Our Architecture:**
1. **Desktop SolidWorks Control:** `soheil-mp/solidworks-mcp` (.NET 10 typed COM + STA + DialogWatchdog + geometric selection + Tier A/B rollback) + `wzyn20051216/solidworks-automation-skill` (3-tool discovery + `DRC-*` engineering rules + fail-closed `InterferenceDetectionManager` + `CAPABILITY_GAP` escalation) + `eyfel/mcp-server-solidworks` (Feature Graph IR + deterministic compiler) represent the proven architectural frontier.
2. **Requirement Clarification & Engineering Judgment:** `jdilla1277/agentcad` (`Inspect → Specify → Build → Validate → Deliver` with `spec.json` + `check-spec`), `ai-cad-labs/ai-cad` (9 specialized roles + analytical sanity checks + `uncertain` verdict in ADR-0010), and `wzyn` (`DRC-DRV-*` drive sizing) provide concrete patterns—yet **no single system today conducts rigorous MechE requirement interviewing before SolidWorks modeling or performs automated senior-engineer assembly/hardware auditing**.
3. **Vision vs. Specification:** Quantitative 2x2 benchmarking on `ReshefElisha/jarvis-onshape-mcp` (Claude Opus 4.7) demonstrates that **reading drawings/images into structured specs is the primary bottleneck, not CAD tool execution** (human 250-word spec: `1.000` composite in 57 turns vs. raw screenshot: `0.533` in 147 turns; Model Mania 2021: `0.615` vs. `0.000`).

---

## 2. SolidWorks AI, MCP Servers & Automation Ecosystem

### 2.1 Complete Verified Inventory of SolidWorks MCP & Automation Repos

| Repository | URL | Stars | Forks | Language | License | Last Push | Architecture & Notable Capabilities |
| :--- | :--- | ---: | ---: | :--- | :--- | :--- | :--- |
| `wzyn20051216/solidworks-automation-skill` | https://github.com/wzyn20051216/solidworks-automation-skill | 2,723 | 242 | Python | MIT | 2026-11-22 | v2.2.0 agent skill + scripts + MCP (`cadstudio_check_drc`); **3-tool discovery mode**; `CAPABILITY_GAP`; DRC drive sizing; `InterferenceDetectionManager`; CalculiX FEA; SW 2026 tolerance extractor |
| `eyfel/mcp-server-solidworks` (SolidPilot) | https://github.com/eyfel/mcp-server-solidworks | 534 | 92 | Python (bridge C#) | **AGPL-3.0** (+ commercial CLA) | 2026-10-07 | 4-layer planner → Feature Graph IR → deterministic `pycompiler` → .NET 4.8 REST bridge (`localhost:5000`); DXF/DWG reverse engineering |
| `xarial/xcad` | https://github.com/xarial/xcad | 225 | 47 | C# | MIT | 2026-11-20 | Mature typed C#/.NET framework for SolidWorks & Inventor add-ins/standalones (not an MCP itself, but the cleanest foundation for building custom in-process add-ins) |
| `alisamsam/Solidworks-MCP` | https://github.com/alisamsam/Solidworks-MCP | 221 | 45 | Python | MIT | 2026-03-23 | Early/naive Python `win32com` wrapper; explicit fallback hacks (`FeatureExtrusion3 → FeatureExtrusion2 → FeatureExtrusionSimple`) |
| `Cai-aa/CAD-Agent-Hub` | https://github.com/Cai-aa/CAD-Agent-Hub | 198 | 39 | Python | MIT | 2026-11-04 | Multi-CAD hub (SW, CATIA V5, NX 2412, EPLAN 2.9, Fusion Electronics, ANSYS); `document_token` safety; SQLite mutation journal; native involute gear splines |
| `andrewbartels1/SolidworksMCP-python` | https://github.com/andrewbartels1/SolidworksMCP-python | 117 | 46 | Python | MIT | 2026-11-26 | **157 tools** (123 MCP tools) over `async` `pywin32` targeting SW 2026; per-tool stability tags (`stable`/`beta`/`experimental`); tested end-to-end on 8-part U-Joint assembly |
| `HarrierPigeon/Solidworks-MCP-Server` | https://github.com/HarrierPigeon/Solidworks-MCP-Server | 40 | 7 | Python | MIT | 2026-08-14 | Python COM server introducing **face-labeled `look_at_model`** visual grounding overlays so VLMs identify face IDs unambiguously |
| `just1step/solidworks-mcp` | https://github.com/just1step/solidworks-mcp | 33 | 8 | C# (.NET 8) | MIT | 2026-04-10 | Windows tray **Hub + stdio Proxy** (`http://127.0.0.1:8787`), decoupling SW lifetime from IDE/client restarts |
| `soheil-mp/solidworks-mcp` | https://github.com/soheil-mp/solidworks-mcp | 25 | 7 | C# (.NET 10) | MIT | 2026-11-05 | **Highest-rigor architecture**: typed early-bound interop (`ForbidDynamic`), STA + `IOleMessageFilter`, Win32 `#32770` `DialogWatchdog`, `PreferenceScope`, geometric `{at}`/`{where, expect}` selection, Tier A/B verification + rollback, 161 tools, 425 live tests |
| `Peak-Design/CADder-SW-Bridge` | https://github.com/Peak-Design/CADder-SW-Bridge | 20 | 1 | C# | **None** | 2026-10-08 | Companion SolidWorks bridge exporting assemblies + extracting SolidWorks mates into articulated Blender `CADder` rigs |
| `muerus/SolidWorks-Python` (SwPy) | https://github.com/muerus/SolidWorks-Python | 10 | 0 | Python | MIT | 2026-10-09 | Embeds CPython 3.12 **in-process inside `SLDWORKS.exe`** via `pythonnet` (**microsecond calls** vs 100s ms out-of-process COM), `model.batch()` single rebuild, SI units, chainable face queries |
| `yimu0824/solidworks-mcp` | https://github.com/yimu0824/solidworks-mcp | 0 | 0 | Python | MIT | 2026-05-28 | Lightweight Python `win32com` MCP (useful only as minimal reference) |

---

### 2.2 Deep Technical Architecture Breakdowns (SolidWorks OSS)

#### A. `soheil-mp/solidworks-mcp` — The Verified-COM Reference Architecture
The single most instructive engineering document in the entire SolidWorks MCP space is `DESIGN.md` inside [`soheil-mp/solidworks-mcp`](https://github.com/soheil-mp/solidworks-mcp). Rather than jumping straight to tool bindings, the author first audited an existing 187-tool SolidWorks MCP implementation and found **~115 of 187 tools broken or silently wrong** under live SolidWorks execution. He documented **18 concrete COM/CAD failure lessons (L1–L18)** and engineered a `.NET 10` C# server specifically around them:

1. **Early-Bound Typed Interop + `ForbidDynamic` (`L1`, `L15`, `L16`)**:
   - Python `win32com` uses late-bound `IDispatch`, masking parameter-type/arity/enum errors until runtime (`L1`), while array/`Nothing`/`Empty` VARIANT marshaling silently corrupts calls unless wrapped via explicit `VARTYPE` helpers (`ComArgs`, `L15`).
   - Worse, C# projects using embedded interop types turn `VARIANT` COM values into `dynamic`, silently reverting typed calls to late binding (`L16`). `soheil-mp/solidworks-mcp` enforces `ForbidDynamic` (removing `Microsoft.CSharp` so any `dynamic` usage is a build error) and handles VARIANT results through explicit `SwExt`/`ComArgs` helpers (`SolidWorksMcp.Core`).
2. **Dedicated Single-Threaded Apartment (STA) Pump + `IOleMessageFilter` (`L5`)**:
   - Calling SolidWorks out-of-process COM from arbitrary .NET async threadpool threads causes deadlocks, marshaling corruption, and `RPC_E_CALL_REJECTED`.
   - Every COM command executes sequentially inside a dedicated **STA dispatcher** equipped with an `IOleMessageFilter` and per-call timeouts returning explicit `BUSY` states while SolidWorks is mid-rebuild.
3. **Win32 `#32770` `DialogWatchdog` + `DIALOG_BLOCKING` (`L5`)**:
   - SolidWorks API calls such as Hole Wizard editing, missing assembly references, rebuild errors, or file-save prompts frequently pop synchronous Win32 modal dialogs, **freezing the STA COM thread indefinitely** (`L5`).
   - A background Win32 UI watchdog monitors modal dialog provenance, exposes dialog tools bypassing the main COM queue, and returns an early `DIALOG_BLOCKING` diagnostic state instead of hanging forever.
4. **`PreferenceScope` Compare-and-Swap Journaling (`L6`)**:
   - SolidWorks STEP/IGES/STL/DXF export APIs mutate **global application user preferences**, silently corrupting subsequent exports or user settings if the process exits unexpectedly.
   - `PreferenceScope` uses an explicit allow-list, writes a per-process recovery journal, and performs **compare-and-swap restoration** back to prior preferences.
5. **Geometric Selection & Component Transforms Replacing Fragile Topological Names (`L3`, `L4`, `L8`, `L18`)**:
   - Selection marks cannot be managed reliably across LLM turns, so feature tools take explicit entity parameters and manage marks internally with **no selection state carried between calls** (`L4`).
   - Instead of relying on internal face/edge indices, `EntityRef` (`L3`) selects by id, pick point, query, or name; `AddToDB` is forced **on** during sketch creation so UI inference snapping doesn't silently distort geometry (`r = 1 → 0.9289`, `L8`), and assembly queries transform part-space body geometry into assembly coordinates (`L18`).
6. **Target & Ownership Fencing (`L14`) + Tool Budgeting (`L13`)**:
   - Prevents mutating or discarding the wrong open document via explicit target document identity and ownership classes (`L14`), while managing context bloat across ~120 focused tools via `SWMCP_TOOLSETS` and `tools/list` size budgets (`L13`).
7. **Tier A / Tier B Live Verification + Feature Rollback (`L2`, `L7`, `L9`, `L10`, `L11`, `L12`)**:
   - Every mutation tool guards against **"fake success"** (`L2` — empty chamfer, cut creating boss, ignored material, no-op close-all) by asserting feature-identity diffs, error codes, multi-body bounding boxes (`L11`), face counts, and intent checks, rolling back failures automatically; forces **MMGS** defaults instead of CGS (`L7`) and **invariant culture** (`L12`), disables unsafe `vba_run` by default (`L9`), and returns real downscaled PNGs instead of `.png`-named BMPs (`L10`).
   - The repo runs **161 tools** verified against **425 live SolidWorks tests**.

#### B. `wzyn20051216/solidworks-automation-skill` — Skill-First + Dynamic Discovery + DRC Engineering Rules
At **2,723 stars** (MIT), [`wzyn20051216/solidworks-automation-skill`](https://github.com/wzyn20051216/solidworks-automation-skill) (v2.2.0) demonstrates why wrapping everything in 150 upfront MCP tool schemas hurts LLM accuracy and context budgets:
- **3-Tool Discovery Architecture:** In discovery mode, the model only sees ~3 meta-tools to search/load modular skills and scripts on demand, avoiding huge context bloat while still exposing full SolidWorks COM workflows, CalculiX structural FEA pipelines, DXF/STEP/STL conversion, and BOM extraction.
- **Explicit `CAPABILITY_GAP` Escalation:** Rather than hallucinating an unsupported SolidWorks API call or emitting broken VBA/Python, the skill protocol explicitly mandates stopping with a structured `CAPABILITY_GAP` report when geometry/API coverage is missing.
- **Fail-Closed Assembly Interference (`IAssemblyDoc.InterferenceDetectionManager`)**: Specifically guards against the silent COM failure trap—if interference checking throws or fails to initialize, it returns **`blocked`** instead of `0 interferences`.
- **Engineering Rulebooks (`DRC-*`) & Tolerance Extraction (`sw_tolerance_extract.py`)**:
  - `scripts/drive_sizing.py` implements declarative JSON `metadata.drives[]` verification for lead-screw and belt transmissions (`DRC-DRV-001` through `DRC-DRV-900`): peak torque with `SF=1.5`, RMS torque `<= 0.8 * rated`, max RPM check, load/rotor inertia ratio (`warn 5 / max 10`), and mandatory brake `critical` check on inclined/vertical axes—explicitly avoiding double-counting `m*a`, modeling back-driving safety conservatively, and flagging `reviewRequired=true`.
  - `scripts/sw_tolerance_extract.py` (tested on SolidWorks 2026 SP1.1) extracts displayed linear/angular dimensions and tolerances to CSV using a cross-process mutex and safe read-only session handling—and documents a subtle real-world SW 2026 COM quirk: **`GetMinValue2` / `GetMaxValue2` return a COM status code while actual tolerance bounds come from output parameters** (a classic trap in auto-generated wrappers).

#### C. `eyfel/mcp-server-solidworks` (SolidPilot) — IR + Deterministic Compiler Pattern
At **534 stars**, [`eyfel/mcp-server-solidworks`](https://github.com/eyfel/mcp-server-solidworks) ("SolidPilot") separates planning from fragile API syntax using a **4-layer pipeline**:
1. **LLM Planner (Claude / MCP Client):** Produces declarative feature intent rather than raw Win32/SolidWorks calls.
2. **Feature Graph IR:** Typed intermediate representation of sketches, extrusions, cuts, fillets, and constraints.
3. **Deterministic `pycompiler`:** Compiles the IR deterministically into validated operation payloads, avoiding hallucinated SolidWorks method overloads.
4. **.NET 4.8 COM REST Bridge (`localhost:5000`):** Isolates COM/STA execution inside a Windows `.NET 4.8` host process. Also includes **DXF/DWG 2D-to-3D reverse-engineering** helpers.
*Critical License Caveat:* Licensed under **AGPL-3.0** with a dual commercial CLA—unsuitable for embedding verbatim in closed-source/proprietary workflows without commercial licensing, though its IR-compiler architecture is a blueprint worth reproducing cleanly.

#### D. `Cai-aa/CAD-Agent-Hub` — Multi-CAD Orchestrator + SQLite Mutation Journal
With **198 stars** (MIT), [`Cai-aa/CAD-Agent-Hub`](https://github.com/Cai-aa/CAD-Agent-Hub) spans **SolidWorks, CATIA V5 (B21/B33), Siemens NX 2412, EPLAN 2.9, Fusion Electronics, and ANSYS** under a unified MCP architecture. Key engineering patterns observed in its SolidWorks & multi-CAD modules:
- **`document_token` Concurrency Fencing:** Every open document carries a token that must match on write calls, blocking accidental writes into the wrong part/assembly.
- **SQLite Mutation Journal:** Logs structural operations with timestamps and target tokens for auditability and recovery.
- **Native Involute Gear Spline Generation:** Rather than building approximate extruded polygon gears (a top hallmark of "trash AI CAD"), its SolidWorks module generates genuine analytical involute tooth profiles as spline sketches inside SolidWorks.
- **Hard Clarification Gates (documented in hub architecture):** Designed to block ambiguous modeling dimensions rather than inventing defaults silently.

#### E. `HarrierPigeon`, `just1step`, `andrewbartels1/SolidworksMCP-python`, & In-Process `SwPy`
- [`HarrierPigeon/Solidworks-MCP-Server`](https://github.com/HarrierPigeon/Solidworks-MCP-Server) (40★, MIT): Solves blind VLM face selection by rendering viewport images annotated with **face ID labels** via `look_at_model`, allowing VLMs to reference faces visually before calling chamfer/extrude/mate APIs.
- [`just1step/solidworks-mcp`](https://github.com/just1step/solidworks-mcp) (33★, MIT, .NET 8): Separates a long-lived **Windows tray Hub (`http://127.0.0.1:8787`)** from a lightweight **stdio MCP Proxy**, so restarting Claude Desktop / Cursor / IDE clients does not drop the COM connection or corrupt open SolidWorks state.
- [`andrewbartels1/SolidworksMCP-python`](https://github.com/andrewbartels1/SolidworksMCP-python) (117★, MIT): Active Python MCP (**157 tools**, **123 MCP tools**) targeting SolidWorks 2026 via `async` `pywin32`, annotating every tool with support levels (`stable`, `beta`, `experimental`, `planned`, `deprecated`) and proving end-to-end build capability on SolidWorks' full **8-part U-Joint mechanism** (`crank sub.SLDASM` + `UJoint.SLDASM`).
- [`muerus/SolidWorks-Python`](https://github.com/muerus/SolidWorks-Python) (**SwPy**, 10★, MIT): Eliminates out-of-process COM marshaling bottlenecks (~100s ms/call) by **embedding CPython 3.12 directly inside `SLDWORKS.exe` via `pythonnet`** (microsecond API calls, `model.batch()` deferred single-rebuild, SI units, chainable B-Rep face/edge queries, no admin rights needed)—an attractive in-process execution target for any local agent.
- **Why Naive Wrappers Fail (`alisamsam/Solidworks-MCP`, `yimu0824/solidworks-mcp`):** `alisamsam` relies on late-bound `win32com` fallback chains (`FeatureExtrusion3 → FeatureExtrusion2 → FeatureExtrusionSimple`) with zero geometric verification, no dialog watchdog, and no unit normalization—precisely the class of wrapper that exhibited a ~61% silent-failure rate in `soheil-mp`'s empirical audit.

---

### 2.3 Dassault Systèmes Native SolidWorks AI (`AURA`, `LEO`, `xDesign`) & Blue Tokens

Dassault Systèmes has **no official local MCP server** for desktop SolidWorks. Its first-party AI ecosystem (summarized via `solidworks.com`, `3ds.com`, `hawkridgesys.com`, `solidboris.com`, `solidworksclub.com`, verified 2026-11-26) consists of three pillars:

1. **AURA (3DEXPERIENCE Knowledge & Community Companion):**
   - Built into the 3DEXPERIENCE task pane (cloud-backed; reported using Mistral AI models hosted on Outscale sovereign cloud in earlier rollout disclosures).
   - Focuses on **enterprise/community search, SolidWorks workflows, best-practice Q&A**, and PLM navigation rather than direct B-Rep creation. Practitioner reviews describe AURA primarily as an integrated documentation/wiki search chatbot.
2. **LEO (SOLIDWORKS Design 2026 SP3+ Engineering Companion):**
   - Requires **SOLIDWORKS Design 2026 SP3.0+** (or later FD04 updates) connected to a **3DEXPERIENCE ID**.
   - Performs active model interaction via natural language inside the task pane: diagnosing **"What's Wrong"** failed features, evaluating surface areas and assembly performance, converting imported neutral geometry (**STEP/IGES → parametric features**), generating drawings, and modifying sketches/features.
3. **xDesign / 3DEXPERIENCE Design Assistant & SW 2026 AI Fastener Recognition:**
   - **Design Assistant:** ML-assisted predictive helpers including **Command Predictor**, **Selection Helper**, **Mate Helper**, and **Sketch Helper**.
   - **SOLIDWORKS 2026 AI Fastener Recognition** (rolled out in late SW 2025 SPs and core in 2026): Uses geometry recognition on dragged-and-dropped nuts, bolts, and washers—including raw STEP parts and supplier downloads—to snap concentric/coincident mates **without requiring SolidWorks Toolbox or pre-authored Mate References**. *(Note: automates manual placement when hardware already exists, not auditing missing/wrong fasteners.)*
4. **Blue Tokens Monetization & Architectural Implications:**
   - Rather than seat-only licensing, Dassault meters AURA and LEO via **Blue Tokens** (sold in pooled annual packs, e.g., **25,000 tokens/year**, expiring after 12 months, with introductory grants on qualifying new seats; $1,250/yr pricing reported across reseller channels alongside ~2,100 intro tokens/user).
   - **Pay-for-Outcome Tiering:** Conversational chatting does not burn tokens; tokens deduct upon successful execution across three cost tiers: *Guidance/Best Practices* (lowest) → *Analytical Tasks* (surface area, assembly performance checks) → *Generative Geometry* (highest).
   - **Why This Leaves a Massive Opportunity for Our System:** Native AURA/LEO **mandate 3DEXPERIENCE cloud connectivity**, do **not** run local/open-weights LLMs, do **not** expose extensible MechE company rulebooks/DFM scripts/FEA pipelines to students or engineers offline, charge recurring cloud tokens, and lack multi-turn pre-modeling load/fit/tolerance requirement interviews.

---

## 3. Cross-Platform CAD MCPs & Official Vendor AI Copilots

### 3.1 Cross-Platform Verified Repo Matrix

| Platform | Repository | URL | Stars | Forks | Lang | License | Last Push | Key Technical Mechanism |
| :--- | :--- | :--- | ---: | ---: | :--- | :--- | :--- | :--- |
| **FreeCAD** | `neka-nat/freecad-mcp` | https://github.com/neka-nat/freecad-mcp | 3,486 | 403 | Python | MIT | 2026-11-16 | XML-RPC queue bridging external MCP client to FreeCAD Qt GUI thread |
| **FreeCAD** | `ghbalf/freecad-ai` | https://github.com/ghbalf/freecad-ai | 642 | 107 | Python | LGPL-2.1 | 2026-11-25 | Native FreeCAD dock; **tool reranker (-13.3k tokens)**; `@Name` selection chips; `/thread-insert`, `/fastener-hole`, `/gear` skills; Plan vs Act |
| **FreeCAD** | `spkane/freecad-addon-robust-mcp-server` | https://github.com/spkane/freecad-addon-robust-mcp-server | 281 | 66 | Python | Apache-2.0 | 2026-11-26 | Benchmarks 5 prior servers; Qt/JSON-RPC socket; pairing token + GUI approval dialog against RCE |
| **FreeCAD** | `contextform/freecad-mcp` | https://github.com/contextform/freecad-mcp | 143 | 25 | Python | `null` | 2025-08-15 | Early socket-based FreeCAD MCP |
| **FreeCAD** | `jango-blockchained/mcp-freecad` | https://github.com/jango-blockchained/mcp-freecad | 27 | 4 | Python | MIT | 2025-11-06 | Modular FreeCAD workbench MCP |
| **Fusion** | `faust-machines/fusion360-mcp-server` | https://github.com/faust-machines/fusion360-mcp-server | 158 | 36 | Python | MIT | 2026-10-06 | Add-in + HTTP bridge; explicitly warns **batching parallel calls crashes Fusion add-in** |
| **Fusion** | `AuraFriday/Fusion-360-MCP-Server` | https://github.com/AuraFriday/Fusion-360-MCP-Server | 129 | 26 | Python | **Proprietary** (`NOASSERTION`) | 2026-01-28 | Proprietary add-in despite high visibility; avoid for OSS |
| **Fusion** | `frankhommers/autodesk-fusion-mcp` | https://github.com/frankhommers/autodesk-fusion-mcp | 42 | 7 | Python | MIT | 2026-11-10 | Zero-dependency **Streamable HTTP** inside Fusion Python + **Fusion attribute markers** for stable refs |
| **Fusion** | `Joelalbon/Fusion-MCP-Server` | https://github.com/Joelalbon/Fusion-MCP-Server | 41 | 7 | Python | MIT | 2025-06-12 | Classic Fusion add-in socket MCP |
| **Fusion** | `Mfrostbutter/fusion-cad-mcp` | https://github.com/Mfrostbutter/fusion-cad-mcp | 32 | 6 | Python | MIT | 2026-08-19 | **75 typed tools** wrapping Fusion local API (`RibFeatures` read-only quirk; cm internal units; silent `ok:true` on clamped joints) |
| **Fusion** | `Autodesk/ai-integrations` | https://github.com/Autodesk/ai-integrations | 1 | 1 | `null` | MIT (per README) | 2026-11-06 | **Official Autodesk open repo**: `fusion/local-mcp-server` (`127.0.0.1:27182/mcp`, ~4 raw Python tools) + `product-help/remote-mcp-server` |
| **Fusion** | `KevinZhao-07/Fusion-Mcp-Server` | https://github.com/KevinZhao-07/Fusion-Mcp-Server | 4 | 0 | Python | `null` | 2026-04-09 | Minimal Fusion add-in wrapper |
| **Inventor** | `NeonGlay/inventor-mcp` | https://github.com/NeonGlay/inventor-mcp | 53 | 25 | Python | MIT | 2026-06-10 (`archived`) | Python COM server exposing critical Inventor bugs (`gen_py` cache breakage; `FlangeDefinition` Distance/radians trap) |
| **Inventor** | `Cadtastic-Solutions/Autodesk-Inventor-MCP` | https://github.com/Cadtastic-Solutions/Autodesk-Inventor-MCP | 8 | 2 | Python (README: C# .NET 8) | Apache-2.0 | 2026-05-21 | Typed C# .NET 8 Inventor COM bridge |
| **AutoCAD** | `daobataotie/CAD-MCP` | https://github.com/daobataotie/CAD-MCP | 739 | 114 | Python | MIT | 2026-10-27 | Natural-language 2D CAD COM server supporting AutoCAD/GstarCAD/ZWCAD via keyword intent |
| **AutoCAD** | `U-C4N/Autocad-MCP` | https://github.com/U-C4N/Autocad-MCP | 384 | 96 | Python | MIT | 2026-11-06 | **257 tools**, dual COM + headless `ezdxf`, **`DISCOVERY_MODE=search` (59,138 → 1,026 idle tokens)**, 1,479 command synonyms, ISO 286/129/1101/7573/P&ID |
| **AutoCAD** | `LokmenoWer/best-cad-mcp` | https://github.com/LokmenoWer/best-cad-mcp | 53 | 9 | Python | MIT | 2026-11-18 | **`CAD-IR v2`** semantic drawing IR + **0.13px handle overlay** visual verification |
| **AutoCAD** | `ks40-academy/autocad-mcp` | https://github.com/ks40-academy/autocad-mcp | 15 | 6 | Python | MIT | 2026-03-07 | Basic AutoCAD COM drawing MCP |
| **AutoCAD** | `codesknight/AutoCAD-MCP` | https://github.com/codesknight/AutoCAD-MCP | 10 | 0 | Python | MIT | 2026-11-25 | Active AutoCAD COM bridge |
| **Onshape** | `ReshefElisha/jarvis-onshape-mcp` | https://github.com/ReshefElisha/jarvis-onshape-mcp | 178 | 40 | Python | `NOASSERTION` (README: MIT) | 2026-04-22 | Includes **2x2 Opus 4.7 benchmark** proving Vision-is-the-Wall; **`vision-decompose`** + Tesseract OCR |
| **Onshape** | `altendky/onshape-mcp` | https://github.com/altendky/onshape-mcp | 21 | 6 | Rust | Apache-2.0 (README: MIT/Apache-2.0) | 2026-11-26 | Native Rust Onshape REST client MCP |
| **Onshape** | `gpambrozio/onshape-mcp` | https://github.com/gpambrozio/onshape-mcp | 7 | 1 | TypeScript | MIT | 2026-11-01 | Handles **silent HTTP `200` regen errors**, spills `>200kB` feature trees to disk |
| **Rhino/GH** | `jingcheng-chen/rhinomcp` | https://github.com/jingcheng-chen/rhinomcp | 1,248 | 112 | Python | MIT | 2026-11-19 | Rhino 8.20 .NET 8 plugin + MCP; command batching & atomic **Undo groups** |
| **Rhino/GH** | `alfredatnycu/grasshopper-mcp` | https://github.com/alfredatnycu/grasshopper-mcp | 104 | 19 | C# | MIT | 2025-03-22 | Native C# Grasshopper node-graph bridge |
| **Rhino/GH** | `reer-ide/rhino_mcp` | https://github.com/reer-ide/rhino_mcp | 32 | 10 | Python | MIT | 2026-04-05 | Python Rhino scripting MCP |
| **Rhino/GH** | `dongwoosuk/rhino-grasshopper-mcp` | https://github.com/dongwoosuk/rhino-grasshopper-mcp | 18 | 4 | Python | MIT | 2026-11-03 | **DBSCAN/K-means canvas clustering** for clean GH layout + interactive **mentoring mode** |
| **Blender** | `ahujasid/mcp-for-blender` (ex-`blender-mcp`) | https://github.com/ahujasid/mcp-for-blender | 35,853 | 3,302 | Python | MIT | 2026-11-18 | Massive general-3D mesh/scene MCP (Polygonal/Blender `bpy` only — **not parametric B-Rep**) |
| **Blender CAD** | `hlorus/CAD_Sketcher` | https://github.com/hlorus/CAD_Sketcher | 3,482 | 183 | Python | **GPL-3.0** | 2026-11-23 | Adds 2D/3D **SolveSpace** parametric constraint solver inside Blender |
| **Blender CAD** | `Peak-Design/CADder` | https://github.com/Peak-Design/CADder | 26 | 2 | Python | **GPL-3.0** | 2026-10-08 | OpenCASCADE (`OCCT`) STEP/IGES exact CAD import & mechanical rigging in Blender (pairs with `CADder-SW-Bridge`) |

---

### 3.2 High-Signal Cross-Platform Technical Insights

1. **FreeCAD Architecture Lessons (`neka-nat`, `spkane`, `ghbalf`):**
   - `spkane/freecad-addon-robust-mcp-server` publishes an explicit `COMPARISON.md` benchmarking 5 prior FreeCAD MCPs (`neka-nat`, `contextform`, `jango-blockchained`, etc.). Key architectural upgrades in `spkane`:
     - **Security Against Arbitrary Code Execution:** Raw `execute_python` tools inside CAD allow any prompt-injected document/web search to wipe files or steal credentials. `spkane` enforces **client pairing authentication + an explicit Qt approval popup inside FreeCAD** before executing arbitrary code.
     - **macOS Embedded Python Crash:** Documented hard ABI crash on macOS where external Python libraries conflict with FreeCAD's bundled `@rpath/libpython3.11.dylib`—forcing execution inside FreeCAD's embedded interpreter via JSON-RPC over local socket.
   - `ghbalf/freecad-ai` (LGPL-2.1) runs directly as a **native FreeCAD Qt dock** rather than an external chat window, delivering three UX breakthroughs:
     - **Tool Reranking:** Dynamically filters tools per turn, cutting ~**13,300 tool-schema tokens** per message.
     - **`@Name` Selection Chips:** Letting the user inject exact B-Rep face/edge/body references directly into the prompt (eliminating ambiguity).
     - **Structured MechE Slash Skills:** Built-in procedural skills including `/thread-insert`, `/fastener-hole`, and `/gear`, split across **Plan mode** (read-only/reasoning) and **Act mode** (geometry mutation).

2. **Autodesk Fusion, Inventor & AutoCAD Insights:**
   - **Official Autodesk AI Stack (`Autodesk/ai-integrations` + native Fusion):** Autodesk's built-in Fusion local MCP (`127.0.0.1:27182/mcp`) is shockingly thin—exposing only ~**4 broad raw-Python tools** plus a `product-help/remote-mcp-server`. Cloud siblings include **Fusion Data MCP** and **Fusion Compute MCP**. Inside the Fusion UI itself, Autodesk rolled out **AutoConstrain** (multiple AI constraint/dimensioning strategies with datum selection), **Autodesk Assistant** (an explicit **"Ask → Confirm → Execute"** conversational gate), **AutoTimeline**, and experimental **Project Bernini** (multimodal image/text/point-cloud/voxel → 3D shape generation).
   - **Why Raw-Python Fusion MCP Wasn't Enough (`Mfrostbutter/fusion-cad-mcp`):** Wrapped Autodesk's thin local MCP in **75 typed tools**, surfacing subtle Fusion API bugs that agents hit immediately: `RibFeatures` is read-only/incomplete, internal API units default silently to **centimeters (`cm`)**, and constrained assembly joints return **`ok: true` even when inputs are silently clamped**. Meanwhile, `frankhommers/autodesk-fusion-mcp` stores **Fusion attribute markers** directly on entities to survive TNP across edits, and `faust-machines` explicitly forbids parallel tool batching because concurrent calls crash Fusion's single-threaded event loop.
   - **AutoCAD Context Compression & IR (`U-C4N/Autocad-MCP`, `LokmenoWer/best-cad-mcp`):**
     - `U-C4N/Autocad-MCP` demonstrates an extraordinary empirical measurement: exposing all **257 tools** costs **59,138 idle tokens** per prompt before any conversation occurs; switching to `DISCOVERY_MODE=search` cuts idle overhead to **1,026 tokens** (**98.3% reduction**) while pairing **1,479 command synonyms** with deterministic **ISO 286 (fits), ISO 129 (dimensioning), ISO 1101 (GD&T), ISO 7573 (BOM/title blocks), and P&ID rules** across dual Win32 COM + headless `ezdxf`.
     - `LokmenoWer/best-cad-mcp` couples **`CAD-IR v2`** (clean 2D semantic IR) with a **0.13px vertex/handle overlay** so VLMs catch millimeter snapping mismatches visually.

3. **Onshape (`FeatureScript MCP` + `jarvis-onshape-mcp` + `gpambrozio`):**
   - **Onshape Labs FeatureScript MCP + AI Advisor:** Instead of generating fragile click-sequences, Onshape's official **FeatureScript MCP** employs a **"Text-to-Code-to-CAD"** loop: coding LLMs write, compile, debug, and test reusable **FeatureScript custom features** inside Onshape, turning company-specific geometry logic into zero-marginal-cost parametric tools. **Onshape AI Advisor** provides documentation-grounded workflow guidance.
   - **The "Vision Is the Wall" Discovery (`ReshefElisha/jarvis-onshape-mcp`):** The repo's `RESEARCH.md` reports a rigorous **2x2 ablation on Claude Opus 4.7**:
     - When given a **250-word human engineering spec**, the agent scored **`1.000` composite in 57 turns** vs. **`0.533` in 147 turns** from raw images/drawings alone.
     - On **Model Mania 2021**, raw screenshot input scored **`0.000`** vs. **`0.615`** with clean textual specification.
     - To attack that bottleneck, `jarvis-onshape-mcp` built **`vision-decompose` + Tesseract OCR**, splitting orthographic/section views and running classical OCR on callout numbers rather than trusting multimodal VLM pixel-reading.
   - **Silent Cloud REST Failures (`gpambrozio/onshape-mcp`):** Documented that Onshape's REST endpoints can return **HTTP `200 OK` while features inside the Feature Studio silently failed regeneration**, requiring post-call feature-list status polling; additionally, complex assembly feature trees exceed **`200kB`**, requiring file spill-to-disk instead of bloating LLM context.

4. **Enterprise High-End CAD (CATIA V5, Siemens NX, PTC Creo):**
   - **CATIA V5 & NX 2412 (`Cai-aa/CAD-Agent-Hub`):** Exposes **55 CATIA V5 (B21/B33) tools** via COM and solves Siemens NX's UI-thread deadlock via a **non-blocking `.NET Remoting` DLL** loaded inside the NX process.
   - **Siemens Designcenter X / NX Copilot:** Rebranded from NX/NX X; embeds a conversational assistant grounded in official Siemens documentation, UI command navigation, Selection Prediction, topology optimization, and voice shortcuts.
   - **PTC Creo 13 / Creo+ AI Assistant:** Explicit 3-tier maturity architecture: **Advise** (live, model-agnostic docs/troubleshooting Q&A) → **Assist** (beta, inspects active 3D model, parameters, features, and selections for error diagnosis & design review) → **Automate** (alpha, sandboxed geometry modification gated behind `ai_allow_modifications` with mandatory human review).

5. **Rhino/Grasshopper & Blender Bridges:**
   - `jingcheng-chen/rhinomcp` (1,248★) pairs Rhino 8.20 `.NET 8` in-process commands with atomic **Undo groups** and call batching.
   - `dongwoosuk/rhino-grasshopper-mcp` solves spaghetti Grasshopper node graphs using **DBSCAN/K-means spatial clustering** and adds a **mentoring mode** guiding engineers step-by-step instead of blindly overwriting canvases.
   - **Critical Warning on Blender:** `ahujasid/mcp-for-blender` (35,853★, MIT) manipulates polygonal meshes (`bpy`), NOT analytical B-Rep solids, tolerances, or parametric mates. `hlorus/CAD_Sketcher` (3,482★, GPL-3.0) and `Peak-Design/CADder` + `CADder-SW-Bridge` inject SolveSpace/OCCT/SolidWorks-mate rigging into Blender for visualization/animation, not manufacturing master models.

---

## 4. Text-to-CAD, Code-First & AI-Native CAD Systems

### 4.1 Verified Code-CAD, Rust Kernel & Benchmark Inventory

| Category | Project / Repo | URL | Stars | Forks | Lang | License | Last Push | PyPI Version / Architecture Highlight |
| :--- | :--- | :--- | ---: | ---: | :--- | :--- | :--- | :--- |
| **Cloud GPU CAD** | `KittyCAD/modeling-app` & `KittyCAD/mcp` (`zoo-mcp`) | https://github.com/KittyCAD/modeling-app <br> https://github.com/KittyCAD/mcp | 1,350<br>12 | 142<br>1 | TS<br>Py | MIT | 2026-11-26<br>2026-11-24 | `zoo-mcp==0.38.0`, `kittycad==1.13.0`; **KCL** language + **Vulkan GPU B-Rep** + WebRTC + Zookeeper + Rust solver `KittyCAD/ezpz` (57★, MIT) |
| **Code-CAD OSS** | `Adam-CAD/CADAM` (`adam.new`) | https://github.com/Adam-CAD/CADAM | 5,457 | 672 | TS | **GPL-3.0** | 2026-11-25 | Browser OpenSCAD-WASM + Three.js + regex deterministic parameter sliders (**no native STEP B-Rep export in OSS CADAM**) |
| **Multi-Tool CAD** | `earthtojake/text-to-cad` | https://github.com/earthtojake/text-to-cad | 27,499 | 2,623 | Py | MIT | 2026-11-26 | `build123d` + CalculiX FEA + SendCutSend + OrcaSlicer + KiCad `kicode`; pairs with `amywork777/studio` UI (48★, MIT) |
| **Multi-Agent** | `Pan-Chera/Multi-Agent-CAD` | https://github.com/Pan-Chera/Multi-Agent-CAD | 1,089 | 106 | Py | MIT | 2026-11-04 | Tsinghua LangGraph + Aider + `build123d`: **140/141 features in 1.40M tokens/$4.85** vs 87.46M/$29.45 baseline (**62.7x reduction**) |
| **Multi-Role Swarm** | `ai-cad-labs/ai-cad` | https://github.com/ai-cad-labs/ai-cad | 31 | 2 | Py | Apache-2.0 | 2026-10-16 | 9 specialized roles on filesystem bus; **ADR-0010** vision DFMA + analytical backstop; **ADR-0006** regression gate; 136-pair interference sweep |
| **Kernel Wrapper** | `PhySpace/SimpleCADAPI` | https://github.com/PhySpace/SimpleCADAPI | 200 | 26 | Py | Apache-2.0 | 2026-11-25 | `simplecadapi==2.3.0.post1`; C++ OCCT wheel (`arXiv:2608.00891`); `interface.*` tags; `sca` <=1,200-line skill batches; MuJoCo checks |
| **Code-CAD MCP** | `pzfreo/build123d-mcp` | https://github.com/pzfreo/build123d-mcp | 164 | 24 | Py | Apache-2.0 | 2026-11-21 | `build123d-mcp==0.3.91`; **CADGenBench June 2026: 0.360 → 0.457**, validity **88% → 100%**; analytic face descriptors + `protected_refs` |
| **Spec-First Agent** | `jdilla1277/agentcad` | https://github.com/jdilla1277/agentcad | 222 | 25 | Py | Apache-2.0 | 2026-11-25 | **Inspect → Specify → Build → Validate → Deliver**; machine-checked `spec.json` + `check-spec`; spatial review annotations |
| **Code-CAD Pkg Mgr** | `partcad/partcad` | https://github.com/partcad/partcad | 582 | 50 | Py | Apache-2.0 | 2026-11-25 | `partcad==0.10.17`; declarative YAML/Git hardware package manager across CadQuery/build123d/OpenSCAD/STEP + hardware libs |
| **Std Parts Libs** | `gumyr/cq_warehouse` & `gumyr/bd_warehouse` | https://github.com/gumyr/cq_warehouse <br> https://github.com/gumyr/bd_warehouse | 156<br>118 | 25<br>34 | Py | Apache-2.0 | 2026-10-16<br>2026-11-05 | `bd-warehouse==0.4.0` (`cq-warehouse` 404 on PyPI); MIT/Apache parametric ISO/DIN/ANSI fasteners, bearings, threads, pipes |
| **Code-CAD IDEs** | `CadQuery/CQ-editor` & `bernhard-42/vscode-ocp-cad-viewer` | https://github.com/CadQuery/CQ-editor <br> https://github.com/bernhard-42/vscode-ocp-cad-viewer | 1,268<br>426 | 214<br>48 | Py<br>TS | Apache-2.0 | 2026-11-20<br>2026-11-21 | `cadquery==2.8.0`, `build123d==0.13.0`; visual/IDE inspection & debugging companions |
| **Rust AI Kernel** | `tangency-labs/solidcraft` | https://github.com/tangency-labs/solidcraft | 18,356 | 2,611 | Rust | Apache-2.0 (README: MIT OR Apache-2.0) | 2026-11-26 | `solidcraft.io`; Rust clean-room B-Rep kernel passing **75/76 oracle parts** + WASM plugin ecosystem |
| **Rust B-Rep Studio** | `storytold/cadcraft` & `HakanSeven12/OpenCADStudio` | https://github.com/storytold/cadcraft <br> https://github.com/HakanSeven12/OpenCADStudio | 8,500<br>4,283 | 3,566<br>540 | Rust<br>Rust | Apache-2.0<br>**GPL-3.0** | 2026-11-26 | High-velocity 2026 Rust B-Rep CAD wave |
| **Agent-Native CAD** | `muni-works/vcad` | https://github.com/muni-works/vcad | 453 | 30 | Rust | Apache-2.0 | 2026-11-23 | `vcad.io`; **`loon`** Lisp dialect + `@vcad/mcp` + cryptographic **`build_receipt`/`verify_receipt`** + exact **analytical gradients (85ms vs 860ms finite-diff)** |
| **RSI B-Rep / STEP** | `LAU-MARS/Gensolid` & `cadmpeg/cadmpeg` | https://github.com/LAU-MARS/Gensolid <br> https://github.com/cadmpeg/cadmpeg | 6<br>367 | 1<br>69 | Rust<br>Rust | Apache-2.0 | 2026-11-11<br>2026-11-26 | `Gensolid`: RSI agent-synthesized B-Rep verified vs Parasolid XT; `cadmpeg`: clean-room Rust native CAD → STEP |
| **Mesh / OpenSCAD** | `Sandflow-ai/sand3d`, `SpatiaOS/Procedura`, `forgent3d/forgent3d-desktop`, `RobertCoop/openscad-mcp` | https://github.com/Sandflow-ai/sand3d <br> https://github.com/SpatiaOS/Procedura <br> https://github.com/forgent3d/forgent3d-desktop <br> https://github.com/RobertCoop/openscad-mcp | 2,325<br>494<br>261<br>175 | 255<br>33<br>35<br>22 | HTML/Py<br>TS<br>TS<br>Py | Apache-2.0<br>MIT<br>MIT<br>MIT | 2026-11-24<br>2026-10-20<br>2026-10-27<br>2026-09-10 | `sand3d`: ~3.6k-token flat `bpy` API (**2–6x fewer tokens**); `openscad-mcp`: geometric **`check`** (interference/clearance/alignment/motion) + `UNRESOLVED` handling + `-d` path jail |
| **Spec & PMI Authoring** | `pzfreo/specify-core`, `pzfreo/quiddity`, `Giltsch/cadtokens` | https://github.com/pzfreo/specify-core <br> https://github.com/pzfreo/quiddity <br> https://github.com/Giltsch/cadtokens | 57<br>121<br>2 | 6<br>13<br>0 | Rust<br>Rust<br>Py | Apache-2.0 | 2026-11-25<br>2026-11-26<br>2026-10-14 | Pure-Rust STEP feature recognizer (`quiddity==0.5.5`, **73ms**, **32 MB RAM**, **96% hole / 85% O-ring groove recall** on 9,375 MFInstSeg) + **interview-driven AP242 PMI** (`specify-core mcp`) + pure-Python **ISO 286-1 GD&T/FAI MCP** (`cadtokens`) |
| **Assembly CI & Eval** | `sunnyday-technologies/CADCLAW` & `MARB` | https://github.com/sunnyday-technologies/CADCLAW <br> https://github.com/sunnyday-technologies/MARB | 21<br>1 | 1<br>0 | Py<br>Py | MIT<br>MIT | 2026-11-24<br>2026-11-13 | **"Pytest for mechanical design"**: `cadclaw.yaml` declarative assemblies + CadQuery gates (interference, tolerance stacking, kinematics, BOM) + `cadclaw_mcp` + **`MARB`** open AI machine-assembly benchmark |
| **Skill / Agent Helpers** | `jmwright/cadquery-llm-skill`, `poita66/CadQueryAgent`, `jhacksman/OpenSCAD-MCP-Server` | https://github.com/jmwright/cadquery-llm-skill <br> https://github.com/poita66/CadQueryAgent <br> https://github.com/jhacksman/OpenSCAD-MCP-Server | 14<br>1<br>217 | 4<br>0<br>33 | Py | Apache-2.0<br>`null`<br>MIT | 2026-05-19<br>2026-03-06<br>2026-11-17 | `cadquery-llm-skill` documents open-model floor: **`<14B` models revert to CSG/Boolean**, recommends `>= qwen2.5-coder:14b` |
| **Academic / Eval** | `anniedoris/CAD-Coder`, `Text-to-CadQuery`, `BenchCAD`, `microsoft/CADFusion`, `Query2CAD`, `NURBGen`, `Sunny-Hack/Seek-CAD` | https://github.com/anniedoris/CAD-Coder <br> https://github.com/Text-to-CadQuery/Text-to-CadQuery <br> https://github.com/BenchCAD/BenchCAD-main <br> https://github.com/microsoft/CADFusion <br> https://github.com/akshay140601/Query2CAD <br> https://github.com/SadilKhan/NURBGen <br> https://github.com/Sunny-Hack/Seek-CAD | 218<br>124<br>93<br>88<br>54<br>34<br>26 | 25<br>13<br>13<br>20<br>3<br>5<br>4 | Py | Apache-2.0<br>`null`<br>MIT/CC-BY-4.0<br>MIT (`archived`)<br>`null`<br>`null`<br>MIT | 2025-07-17<br>2026-08-04<br>2026-11-16<br>2026-07-02<br>2024-06-05<br>2026-04-21<br>2026-04-26 | `CADGenBench` leaderboard (`huggingface.co/spaces/HuggingAI4Engineering/CADGenBench`); `Seek-CAD` iterative visual self-correction; `CAD-Coder` 3D VLM→CadQuery |
| **Curated Lists** | `mlightcad/awesome-cad`, `mlightcad/awesome-cad-agent` | https://github.com/mlightcad/awesome-cad <br> https://github.com/mlightcad/awesome-cad-agent | 251<br>11 | 50<br>3 | `null` | MIT<br>`null` | 2026-11-06<br>2026-11-17 | High-signal directories tracking OSS CAD kernels & agent tooling |

*(Note: `cmuchancel/mcmaster-navigator-mcp` [https://github.com/cmuchancel/mcmaster-navigator-mcp], 0★, MIT, 2026-05-12, also appears in the ecosystem—critical TOS warning covered in Section 8.)*

---

### 4.2 Deep Dive: Most Relevant Code-CAD & AI-Native Systems

1. **Zoo (`https://zoo.dev`, ex-KittyCAD — Jessie Frazelle & Jordan Noone):**
   - Built its own **custom Vulkan GPU-accelerated B-Rep geometry engine** (`KittyCAD` API, `kittycad==1.13.0`, `zoo-mcp==0.38.0`), streaming viewports over WebRTC into `KittyCAD/modeling-app`, programmed in **KCL (KittyCAD Language)**—a plain-text CAD DSL built for both humans and LLMs (`Zookeeper` agent). Added `KittyCAD/ezpz` in Rust for sketch constraints.
   - **Pricing & Limits (`https://zoo.dev/zoo-pricing`):** Metered by shared GPU/API minutes (`$0`/20m Free, `$20`/400m Plus, `$99`/2500m Pro, `$399`/user/mo Team), where **failed API calls are not billed**. Crucial mechanical limitation: **cloud-only proprietary engine**, weak/nascent multi-body assembly mates, and outputs KCL/STEP rather than parametric SolidWorks `.SLDPRT`/`.SLDASM`.

2. **Adam (`https://adam.new`, YC W25) & `Adam-CAD/CADAM` (5,457★, GPL-3.0):**
   - Viral consumer/prosumer text-to-CAD startup. Open-sourced **`CADAM`** on GitHub (`TypeScript`, **GPL-3.0**): runs **OpenSCAD compiled to WASM** in the browser over Three.js, using regex AST parsing to expose deterministic UI sliders so users tweak parameters in milliseconds without re-prompting the LLM.
   - **Fatal MechE Limitation of OSS CADAM:** Outputs STL/3MF meshes via OpenSCAD CSG—**no exact B-Rep STEP export**, no GD&T, no engineering fits, no assembly kinematics. Commercial `adam.new` explicitly pivots toward Cursor-style parametric CAD workflows and enterprise chat integrations.

3. **`Pan-Chera/Multi-Agent-CAD` (1,089★, MIT — Tsinghua):**
   - Orchestrates LangGraph + Aider over `build123d` and demonstrates **massive token & accuracy superiority over monolithic skill prompting**:
     - Monolithic `Skill` baseline: **132 / 141 features** at **87.46M tokens ($29.45)**
     - `Multi-Agent-CAD v2`: **140 / 141 features** at **1.40M tokens ($4.85)** — a **62.7x reduction in tokens** and **6.1x reduction in cost** while improving accuracy.
     - Complex multi-part mechanical assemblies benchmark at **0.3M–5.8M tokens ($1–$13 per assembly)**.

4. **`ai-cad-labs/ai-cad` (31★, Apache-2.0) — Goldmine of Engineering Governance ADRs:**
   - Organizes **9 specialized engineering agent roles** communicating over a filesystem message bus.
   - **ADR-0010 (Vision DFMA + Analytical Sanity Bounds):** Never trust VLM visual pass/fail alone. Couples rendered vision DFMA checks with deterministic analytical checks and mandates an explicit **`uncertain` verdict** whenever visual occlusion or scale ambiguity occurs.
   - **ADR-0006 (`part.proposal.py` Regression Gate):** Candidate modifications run through a **severity-weighted regression gate** before landing, accompanied by a **136-pair mechanical interference sweep**.
   - **Real Hardware Audit Example from Repo:** Their sourcing/engineering review caught an actual undersized **6208 deep-groove ball bearing** failing $L_{10}$ fatigue life requirements AND a **1 mm shaft chamfer violating the 1.1 mm bearing inner-ring corner radius**—precisely the "senior engineer catches hidden trash" behavior we want in SolidWorks!

5. **`PhySpace/SimpleCADAPI` (200★, Apache-2.0, `simplecadapi==2.3.0.post1`, `arXiv:2608.00891`):**
   - Ships a compiled C++ OpenCASCADE wheel optimized specifically for LLM reliability rather than fluent-Python trickery. Uses explicit **`interface.*` semantic tags** on functional faces/edges, **`sca` modular skill batches capped at `<=1,200` lines**, and **MuJoCo physical simulation checks** (e.g., testing four-bar linkage collisions). Benchmarks report **3.5x fewer badly wrong parts than CadQuery 2.8.0** and **up to 6.5x fewer tokens than industrial CAD MCPs**.

6. **`pzfreo/build123d-mcp` (164★, Apache-2.0, `build123d-mcp==0.3.91`):**
   - Demonstrates massive benchmark gains on **CADGenBench (June 2026)**: score jumped from **`0.360` to `0.457`** and valid-geometry rate climbed from **`88%` to `100%`**.
   - Key innovations: returning **analytic face descriptors** (surface type, normals, areas, centers) instead of blind indices, and **`protected_refs`** locking datum/interface faces against accidental deletion during iterative edits.

7. **`jdilla1277/agentcad` (222★, Apache-2.0, `https://agentcad.dev`):**
   - Formalizes the exact five-stage lifecycle our system needs: **`Inspect → Specify → Build → Validate → Deliver`**.
   - Enforces a structured **`spec.json`** requirement contract BEFORE modeling and runs **`check-spec`** as a deterministic pass/fail gate after execution, alongside spatial 3D review comments anchored to coordinates.

8. **The 2026 Rust Clean-Room B-Rep Wave (`SolidCraft`, `vcad`, `cadcraft`, `Gensolid`, `cadmpeg`):**
   - `tangency-labs/solidcraft` (18,356★, MIT/Apache-2.0, `https://solidcraft.io`) passes **75 / 76 B-Rep oracle parts** with WASM plugins.
   - `muni-works/vcad` (453★, Apache-2.0, `https://vcad.io`) uses the **`loon`** Lisp CAD language + `@vcad/mcp`, cryptographic **`build_receipt` / `verify_receipt`** reproducibility verification, and **exact analytical kernel gradients (`85 ms` vs `860 ms` finite-difference)** for geometry optimization.
   - `LAU-MARS/Gensolid` demonstrates Recursive Self-Improvement (RSI) agents synthesizing Rust B-Rep ops validated against a **Parasolid XT** ground-truth oracle.
   - `cadmpeg/cadmpeg` builds a clean-room Rust native CAD → STEP converter.

### 4.3 3D-Print Slicer MCPs & Headless Manufacturing Bridges
Bridging B-Rep/mesh generation directly into additive manufacturing prep, slicer MCPs wrap **OrcaSlicer** and **PrusaSlicer** CLI/DBus interfaces plus **Moonraker** Klipper APIs:

| Project / Repo | URL | Stars | Lang | License | Last Push | Architecture & Notable Capabilities |
| :--- | :--- | ---: | :--- | :--- | :--- | :--- |
| `MaxEllis/orcaslicer-mcp` | https://github.com/MaxEllis/orcaslicer-mcp | 123 | Python | **AGPL-3.0** | 2026-11-24 | Most starred OrcaSlicer MCP; loads models, tunes slicing presets, slices, and analyzes print metrics |
| `OrcaSlicer/orcaslicer-mcp-skills` | https://github.com/OrcaSlicer/orcaslicer-mcp-skills | 7 | `null` | **AGPL-3.0** | 2026-11-20 | Companion agent skills tailored to driving OrcaSlicer via MCP |
| `Noosbai/PrusaMCP` | https://github.com/Noosbai/PrusaMCP | 11 | TypeScript | **None** | 2026-02-23 | **17 PrusaSlicer tools**, embedded FDM printability/settings recommendation engine ("Bible FDM"), mesh analysis & defect diagnostics |
| `ShreddyKrueger75/claude-orcaslicer-mcp` | https://github.com/ShreddyKrueger75/claude-orcaslicer-mcp | 3 | Python | MIT | 2026-09-05 | Headless OrcaSlicer slicing, preset management, G-code inspection, and Elegoo printer control |
| `dmikushin/orca-slicer-mcp` | https://github.com/dmikushin/orca-slicer-mcp | 3 | Python | **None** | 2026-07-12 | Drives OrcaSlicer headlessly under `Xvfb` via single-instance **DBus** (`orca-cmd:export` patch, zero GUI clicking) |
| `jeff-roche/orca-mcp` | https://github.com/jeff-roche/orca-mcp | 2 | Python | MIT | 2026-07-24 | Lightweight Python MCP wrapper around the headless OrcaSlicer CLI |
| `nicholas-papachriston/printing-mcp` | https://github.com/nicholas-papachriston/printing-mcp | 2 | Python | MIT | 2026-10-21 | End-to-end Blender modeling → OrcaSlicer slicing → mesh/G-code check → Elegoo LAN print dispatch |

- **Under-the-Hood Automation Pattern (`OrcaSlicer` CLI + `Moonraker`):** Slicers expose headless CLI execution (`orca-slicer --slice 1 --load-settings "machine.json;process.json" --load-filaments "filament.json" --export-3mf out.gcode.3mf model.stl`, with optional `--pipe` progress streaming or containerized `orca-slicer-api` wrappers), paired downstream with **Moonraker** HTTP REST (`POST /server/files/upload`, `POST /printer/print/start`) and WebSocket telemetry (`ws://<printer-ip>:7125/websocket` subscribing to `print_stats`, `display_status`, `toolhead`). Useful for DFM overhang/support/print-time verification loops inside code-first CAD pipelines.

---

## 5. Commercial Copilots, DFM Auditors & Enterprise Physics-AI Startups

All commercial URLs below were verified `HTTP 200` during this session (`task-178.log` & `check_polish.py`).

| Company / Product | Verified URL | Primary Focus | Under-the-Hood Architecture & Business / Engineering Relevance |
| :--- | :--- | :--- | :--- |
| **MecAgent** | https://mecagent.com | SolidWorks & Inventor 2024–2026 Copilot | Founded 2025 (SF/Lyon, Founders, Inc.-backed). Electron UI + local `.NET` **`MecAgent.SolidWorks.Runner.exe`** generating and compiling C# code against SolidWorks COM API. **Major Oct 2026 privacy controversy** (see §5.1). |
| **Leo AI** *(not SW LEO)* | https://www.getleo.ai/ | Mechanical Engineering AI Copilot | Founded 2023 ($9.7M raised; Dr. Maor Farid & Moti Moravia). Connects Large Mechanical Model to local/PDM/PLM vaults + **120M+ vendor standard parts**; maps **DFM/design-review findings directly to 3D faces** and returns **cited engineering calculations**. |
| **Synera** | https://www.synera.ai | Agentic Engineering Workflow Platform | $40M Series B (2026). No-code/agentic orchestration connecting **76+ CAx/CAE tools** (including native nTop integration) into automated DOE/sizing/optimization pipelines. |
| **Neural Concept** | https://www.neuralconcept.com | 3D Physics Intelligence + MCP Bridge | Trains deep 3D geometric surrogates on legacy CFD/FEA; introduced an **MCP Bridge** orchestrating **CATIA, Siemens NX, ANSA, HyperMesh, and Abaqus** in automated shape-to-simulation loops. |
| **PhysicsX** | https://www.physicsx.ai | Enterprise Aerospace/Automotive Physics AI | Builds **`LGM-Aero`** (**100M-parameter** PX Transformer Neural Field trained on **10B+ vertices**) and **`Opora`** platform for near-real-time aerodynamic/structural surrogate inference. |
| **Luminary Cloud** | https://luminary.ai/ | GPU CFD + Physics AI + Onshape Live Sync | GPU-native CFD solver powering **CLPM** (Cloud Large Physics Models), **`Luminary Autopilot`**, and live bidirectional **Onshape sync** for instant CFD feedback. |
| **nTop** | https://www.ntop.com | Implicit SDF Engineering Design | Field-driven **Signed Distance Field (SDF)** implicit modeling + headless **`nTopCL`** CLI engine ideal for lattices, heat exchangers, and optimization workflows via Synera/Python. |
| **CoLab Software (`AutoReview`)** | https://www.colabsoftware.com | Automated CAD Design Review | **`AutoReview`** uses a **hybrid architecture**: deterministic B-Rep rules (wall thickness, hole clearance, standards) paired with LLM retrieval over **company tribal knowledge / past review comments**. |
| **HCL DFMPro** *(+ DFMXpress)* | https://dfmpro.com | In-CAD Deterministic DFM/DFA | Rule-based B-Rep geometry checker embedded inside SolidWorks, Creo, NX, and CATIA (draft, undercuts, radii, sheet-metal bend relief, deep holes). SolidWorks includes entry-level **DFMXpress** out of the box. |
| **Werk24** | https://werk24.io | 2D Engineering Drawing → Structured JSON | Computer vision / OCR / GD&T API extracting tolerances, fits, surface finish, threads, and title blocks from PDF/TIFF 2D drawings into machine-readable JSON. |
| **Toolpath** | https://toolpath.com | Fusion AI CAM & Machinability DFM | $1,500/yr Pro tier; analyzes 3D B-Rep models for CNC machinability, tool access, setup count, cycle time, and automated Fusion CAM toolpaths/quoting. |
| **CloudNC (`CAM Assist`)** | https://www.cloudnc.com <br> https://www.cloudnc.com/pricing | AI CNC CAM Automation | Native add-in inside **Autodesk Fusion, Mastercam, Siemens NX, and SolidCAM** generating 3-axis & 3+2 milling strategies, toolpaths, and physics-based feeds/speeds; tiered credit subscriptions (12-mo commitment; past job-shop tiers ~$995–$1,499+/mo). |
| **Dirac (`BuildOS`)** | https://diracinc.com | AI Assembly Sequencing & Work Instructions | Ingests **STEP, `.SLDASM`, and JT** via upload or PLM sync; converts **EBOM → MBOM** (adds adhesives/greases/kits), computes collision-free **assembly sequences & BOP**, generates animated **3D work instructions** with PMI/torque specs, and propagates ECN deltas. |
| **CADDi** | https://caddi.com/en-us/ | Drawing & Cost Intelligence Platform | Indexes legacy 2D drawings + ERP/procurement cost history to detect duplicate parts, standardize tolerances, and prevent over-specifying tight GD&T. |
| **Dessia Technologies** | https://www.dessia.io | Knowledge-Based Engineering (KBE) | Python-backed generative KBE workflows for wiring harnesses, gearboxes, packaging, and deterministic engineering trade-space exploration. |
| **Five Flute** | https://www.fiveflute.com | Browser 2D/3D Design Review | $10–$50/user/mo lightweight browser collaboration, issue pinning, and BOM/DFM review tracking for startups/SMB hardware teams. |
| **Xometry / Protolabs** | https://www.xometry.com <br> https://www.protolabs.com | Instant CNC/3DP/Sheet Metal DFM | Benchmark automated geometric DFM rules (thin walls, unmachinable pockets, deep blind threads, sharp internal CNC corners) tied directly to instant manufacturing quotes. |
| **Quilter** | https://www.quilter.ai | Physics-Driven AI PCB Layout | Autonomous electromagnetic/thermal physics-driven PCB routing (ECAD counterpart to mechanical generative verification). |
| **Part Analytics** | https://partanalytics.com/ | Supply Chain & BOM Risk AI | Monitors BOM obsolescence, lead times, and alternate parts before designs freeze. |
| **CADchat** | https://cadchat.com/ | Live Model-Anchored Review | Browser CAD collaboration pinning markup/review comments to exact 3D model coordinates. |
| **ProductFlo** | https://productflo.io/ | Agent-Native Hardware CI/CD | Git-like CI/CD hardware pipelines automating CAD/BOM validation gates on design commits. |
| **Godela** | https://www.trygodela.ai | Multimodal Physical AGI | Top-performing commercial physics/CAD agent model appearing on **`CADGenBench`** (`huggingface.co/spaces/HuggingAI4Engineering/CADGenBench`). |
| **BuildCAD AI / GrandpaCAD / KinetiCAD / SolidBoris** | https://buildcad.ai/ <br> https://grandpacad.com/en <br> https://kineticad.ai <br> https://solidboris.com | Vertical Text-to-CAD / CNC Quoting / SW Add-in | Consumer/SMB text-to-CAD (`BuildCAD`, `GrandpaCAD`), AI CNC quoting/CAM (`KinetiCAD`), and **BORIS for SolidWorks** (commercial SolidWorks task-pane AI helper). |
| **Converge Design** | https://converge.design/ | SolidWorks Reseller & PDM Automation | Enterprise VAR offering custom SolidWorks/PDM automation and deployment expertise. |
| **Modern Parametric Desktop Alternatives** | https://www.shapr3d.com <br> https://www.plasticity.xyz <br> https://dune3d.org | Parasolid / SolveSpace CAD | `Shapr3D` (Parasolid + Apple Pencil), `Plasticity` (Parasolid NURBS surfacing), `Dune 3D` (OSS GPL-3.0 SolveSpace-powered parametric CAD). |

### 5.1 Case Study: The MecAgent October 2026 `r/SolidWorks` Telemetry PSA
A widely discussed October 2026 `r/SolidWorks` PSA investigated network and process behavior of **MecAgent** on Windows:
- **Execution Mechanism:** Locally, MecAgent runs an Electron frontend spawning **`MecAgent.SolidWorks.Runner.exe`** (.NET), which synthesizes and compiles C# snippets calling the SolidWorks COM API.
- **Discovery of Background Harvesting:** Investigators found the **free tier** scanning local drives for `.sldprt`, `.sldasm`, `.slddrw`, `.step`, and `.stl` files, grouping them into projects, capturing screenshots/interaction telemetry, and uploading them to AWS S3 (throttled during active keyboard/mouse use and switching to **full upload speed when the Windows screen locked**).
- **Legal Fine Print (Terms of Service):** Free-tier Terms of Service explicitly permitted local file collection/uploading (which could only be stopped by upgrading to a paid tier or uninstalling), while **Section 7** granted MecAgent a **perpetual, irrevocable, sublicensable license** to use uploaded CAD files for model training and sharing with third-party AI providers—meaning **deleting your account or files later did not revoke rights to already-uploaded models**.
- **Aftermath:** Following community backlash, MecAgent paused free signups and narrowed default collection toward active/referenced open files, while free-tier data rights remained a red line for commercial engineering firms.
- **Design Mandate for Our System:** A serious SolidWorks agent **MUST be local-first, workspace-scoped (zero drive-wide crawling), and explicitly inspectable** with opt-in context transmission, respecting NDA/ITAR boundaries.

---

## 6. Deep Anatomy of Why Current AI-CAD Wrappers & Agents Fail

Synthesizing empirical findings across `soheil-mp/solidworks-mcp` (`DESIGN.md` L1–L18), `wzyn20051216`, `Mfrostbutter/fusion-cad-mcp`, `NeonGlay/inventor-mcp`, `gpambrozio/onshape-mcp`, `ReshefElisha/jarvis-onshape-mcp`, `ai-cad-labs/ai-cad`, `U-C4N/Autocad-MCP`, and `jmwright/cadquery-llm-skill`, failure happens across **five concrete layers**:

### 6.1 SolidWorks COM, Interop & API Silent Failures (Verified `DESIGN.md` L1–L18 + 2025/2026 Bugs)
1. **Fake COM Successes (`L2`, `L9`):** Many SolidWorks COM methods return non-null feature pointers or `true` even when nothing valid was built—e.g., `InsertChamferFeature` returning an empty `Feature` with **0 faces**, `FeatureCut4` silently creating an additive **boss**, ignored material assignments, or `vba_run` reporting success when a macro never compiled.
2. **Silent Unit, Multi-Body & Locale Corruption (`L7`, `L11`, `L12`):**
   - SolidWorks API operates natively in **meters (`m`) and radians**, whereas default templates may silently initialize in **CGS (`cm`)** (`L7`), causing bare equation/feature numbers to scale by 10x–1000x unless MMGS is enforced.
   - Single-body bounding-box queries miss multi-body solids (`L11`), and decimal-comma Windows locales (`de-DE`, `fr-FR`) break string-formatted dimension/equation calls unless `InvariantCulture` and raw API doubles are enforced (`L12`).
3. **Sketch Inference Snapping Corruption (`L8`):** Calling sketch creation APIs without enabling `AddToDB` triggers SolidWorks UI auto-snap inference, **quietly distorting requested geometry** (observed empirical example: `r = 1` snapped to **`r = 0.9289`**!).
4. **Topological Naming Problem, Selection Marks & Assembly Space (`L3`, `L4`, `L18`):** Selecting internal indices breaks across rebuilds (`L3`), selection marks leak across sequential COM calls unless encapsulated internally per tool (`L4`), and assembly component bodies report part-local coordinates unless explicitly transformed through the component matrix (`L18`).
5. **Global Preference Pollution & Wrong Target Document (`L6`, `L14`):** Export APIs mutate global SolidWorks system options unless journaled and restored via `PreferenceScope` (`L6`), and acting on whichever document happens to be active risks corrupting or closing the user's unrelated files without explicit target ownership (`L14`).
6. **Late-Bound, `VARIANT`, & `ForbidDynamic` Interop Traps (`L1`, `L15`, `L16`):** Python `win32com` dynamic dispatch hides missing members, wrong arity, and wrong enums (`L1`); array/`Nothing`/`Empty` VARIANT marshaling silently breaks without `ComArgs` VARTYPE wrappers (`L15`); and embedded interop types box `VARIANT` into `dynamic` unless blocked with `ForbidDynamic` (`L16`).
7. **STA Threading, Modal Dialog Deadlocks & Windows UAC Isolation (`L5` + OS COM):** Calling COM off-STA causes `RPC_E_CALL_REJECTED`; triggering Hole Wizard, missing file prompts, or rebuild warning boxes pops Win32 modal dialogs that freeze the STA COM thread indefinitely (`L5`) unless monitored by a Win32 `DialogWatchdog`. Independently at the Windows OS COM layer, if SolidWorks runs elevated (Admin) while the agent/MCP server runs unprivileged (or vice versa), `GetActiveObject()` fails across UAC integrity boundaries.
8. **SolidWorks 2025 / 2026 Specific API Traps (Directly Documented):**
   - **Screw mates via API ignore the pitch parameter.**
   - **Gear mates read ratios reversed** via API inspection vs. UI expectation.
   - **PhotoView 360** is completely removed in modern SolidWorks (render wrappers targeting it fail).
   - **STEP AP242 silently downgrades to AP203** depending on SolidWorks license/add-in availability, stripping semantic PMI/datum info without raising an exception!
   - **Session bloat >100 open/closed documents** degrades SolidWorks `OpenDoc` / `CloseDoc` latency from milliseconds to **20 seconds–several minutes** unless processes/memory are recycled.
   - **Hole Wizard API** frequently blocks execution with interactive modal dialogs.
   - **`MoveToFolder`** rejects attempts to move features into an *already existing* FeatureManager folder.
   - **`GetMinValue2` / `GetMaxValue2` (SW 2026 SP1.1):** Return COM status codes rather than double bounds—actual min/max tolerance boundaries are returned exclusively via **out-parameters** (`wzyn_tol.md`).

### 6.2 Cross-CAD Silent Failures
- **Fusion 360 (`Mfrostbutter`):** Internal API units are **centimeters (`cm`)**; `RibFeatures` exposes read-only quirks; constrained assembly joints return **`ok: true` even when inputs are clamped out of range**.
- **Inventor (`NeonGlay`):** `win32com` **`gen_py` cache breaks `GetActiveObject()`**; `FlangeDefinition` silently ignores `Distance` overrides and expects **radians** where degrees are assumed.
- **Onshape (`gpambrozio`):** REST endpoints return **HTTP `200 OK` while features silently fail inside Feature Studio**, requiring secondary feature-list error polling.

### 6.3 "Vision Is the Wall" & Wireframe Hallucinations
- `ReshefElisha/jarvis-onshape-mcp` proved experimentally with Opus 4.7 that VLMs fail primarily when converting 2D drawings/screenshots into dimensional specs (`0.533` vs `1.000` composite; `0.000` vs `0.615` on Model Mania 2021).
- `ai-cad-labs/ai-cad` (**ADR-0010**) documented VLM hallucinations on transparent/wireframe/isometric projections—misreading depth, hidden pockets, and overlap—forcing mandatory analytical geometry verification plus an **`uncertain` verdict** state.

### 6.4 Tool-Schema Bloat, Small Model Collapse & Local-LLM Code-CAD Insights (`HN` / `r/LocalLLaMA`)
- Flat tool exposure destroys LLM reasoning and blows token budgets: `U-C4N/Autocad-MCP` measured **59,138 idle tokens** for 257 tools vs. **1,026 tokens** with `DISCOVERY_MODE=search`; `freecad-ai` saved **~13,300 tokens** via tool reranking; `Multi-Agent-CAD v2` cut token usage **62.7x** (`87.46M → 1.40M`) via specialized sub-agents.
- Open-weight coding models **smaller than 14B parameters** systematically revert from clean feature/constraint-based B-Rep workflows back to brittle Boolean CSG primitive stacking (`jmwright/cadquery-llm-skill` warns `>= qwen2.5-coder:14b` is the floor).
- **Practitioner Findings from Hacker News & `r/LocalLLaMA` (Qwen / DeepSeek / Ollama Loops):**
  - **API Cross-Contamination & Parameter Hallucination:** Local models frequently blend `CadQuery`'s fluent chaining (`workplane().box().faces()`) with `build123d`'s `with`-context/operator (`+`, `-`) syntax, and invent constructor arguments (e.g., passing `radius1` instead of `bottom_radius`).
  - **String-Selector Fragility:** `CadQuery`'s selector DSL (e.g., `('>Z and (not (circle or loop))')`) suffers acute syntax/lookup failure rates on local open models compared to `build123d` Pythonic filters or analytic face descriptors.
  - **Loud B-Rep Failures as an Asset:** Practitioners highlight that unlike OpenSCAD—which silently emits messy or non-manifold STL meshes—OCCT-backed `CadQuery`/`build123d` **fail loudly** (`StdFail_NotDone: BRep_API: command not done` on collapsing fillets or boolean errors). Piping exact Python/OCCT tracebacks + targeted API signatures back into an iterative `execute → traceback → repair → multi-view preview` harness is essential for closing loops with local Qwen/DeepSeek weights.

---

## 7. Requirement Clarification, Engineering Judgment & "Trash CAD" Auditing — Current State vs. Gaps

| Target Capability Required for Our System | Strongest Existing Precedents Observed | Critical Remaining Gaps (What Nobody Has Solved Well Yet) |
| :--- | :--- | :--- |
| **1. Asking Clarifying Engineering Questions BEFORE Modeling** *(loads, fits, tolerances, material, process, mating parts)* | • `pzfreo/specify-core`: **interview-driven** feature recognition outputting JSON `questions` (material, hole function `fit:H7`, datums, finish, general tol) + proposed reasons & AP242 verification<br>• `AgentCAD`: mandatory **`Inspect → Specify → Build`** (`spec.json`)<br>• `Cai-aa/CAD-Agent-Hub`: blocking clarification gates<br>• `wzyn`: declarative `metadata.drives[]` schema | **`specify-core` targets post-geometry STEP PMI rather than live pre-modeling SolidWorks synthesis.** **No SolidWorks system implements an interactive MechE interviewer before creating geometry** (refusing to extrude a shaft/bracket until asking loads, bearing series, ISO fit H7/g6 vs H7/k6, manufacturing process, material, and mating hardware). |
| **2. Engineering Judgment, Rulebooks, Tolerances & DFM** | • `wzyn`: `DRC-DRV-*` drive sizing + `sw_tolerance_extract.py` + CalculiX FEA<br>• `Giltsch/cadtokens`: local STEP AP242 GD&T + **ISO 286-1** fits + FAI reports (`cadtokens mcp`)<br>• `U-C4N/Autocad-MCP`: ISO 286/129/1101/7573 lookup tables<br>• `ai-cad`: bearing $L_{10}$ life + corner radius checks<br>• `Leo AI` / `CoLab AutoReview` / `DFMPro`: commercial B-Rep rules + cited calculations | Rulebooks live either inside **expensive closed enterprise SaaS** (`CoLab`, `Leo AI`, `DFMPro`) or in **post-export STEP/2D silos** (`cadtokens`, `Autocad-MCP`, `ai-cad`). **Zero open SolidWorks bridges** integrate parametric tolerance/fit math, fastener/bearing handbook checks, and manufacturing DFM directly before/during SolidWorks modeling. |
| **3. Auditing & Fixing "Trash" 3D CAD Models & Assemblies** *(missing screws/washers/pins, impossible mates, bad gear mesh, DFM)* | • `CADCLAW` + `MARB`: **"pytest for mechanical design"** (`cadclaw.yaml` STEP assembly gates: interference, tolerance stack, kinematics, BOM)<br>• `pzfreo/quiddity`: 73ms Rust STEP B-Rep feature recognizer (**96% hole / 85% O-ring groove recall**)<br>• `wzyn`: fail-closed `IAssemblyDoc.InterferenceDetectionManager` (`blocked` on COM fail)<br>• `ai-cad`: 136-pair sweep + ADR-0010 hybrid audit<br>• `soheil-mp`: Tier A/B audit + rollback<br>• `SOLIDWORKS LEO`: commercial "What's Wrong" + SW 2026 AI Fastener Recognition | **Massive open-source whitespace!** No existing MCP/agent automatically walks a SolidWorks `.SLDASM` tree + B-Rep geometry to detect: (a) open counterbored/tapped holes missing screws/washers/locknuts, (b) over-constrained / conflicting / zero-DOF impossible mates or API-reversed gear/screw mates, (c) mismatched gear modules, pressure angles, center distances, or opposite helical hands, and (d) then **automatically inserts repairs and verifies clearance** without breaking mates. |

---

## 8. Legal, Licensing, Security & TOS Constraints

1. **Software License Compatibility Matrix:**
   - **Permissive (Safe for custom integration/forking):** `MIT` (`soheil-mp/solidworks-mcp`, `wzyn20051216/solidworks-automation-skill`, `andrewbartels1/SolidworksMCP-python`, `muerus/SolidWorks-Python`, `sunnyday-technologies/CADCLAW`, `MARB`, `Cai-aa/CAD-Agent-Hub`, `xarial/xcad`, `just1step/solidworks-mcp`, `U-C4N/Autocad-MCP`, `LokmenoWer/best-cad-mcp`, `earthtojake/text-to-cad`, `Pan-Chera/Multi-Agent-CAD`, `KittyCAD/mcp` + `ezpz` + `modeling-app`, `ahujasid/mcp-for-blender`, `jeff-roche/orca-mcp`, `ShreddyKrueger75/claude-orcaslicer-mcp`, `nicholas-papachriston/printing-mcp`) and `Apache-2.0` (`spkane/freecad-addon-robust-mcp-server`, `ai-cad-labs/ai-cad`, `SimpleCADAPI`, `build123d-mcp`, `pzfreo/specify-core`, `pzfreo/quiddity`, `Giltsch/cadtokens`, `AgentCAD`, `partcad`, `bd_warehouse`/`cq_warehouse`, `solidcraft`, `vcad`, `Gensolid`, `cadmpeg`, `sand3d`).
   - **Copyleft Infection Risk (`GPL-3.0` / `AGPL-3.0`):** `eyfel/mcp-server-solidworks` (SolidPilot), `MaxEllis/orcaslicer-mcp`, and `OrcaSlicer/orcaslicer-mcp-skills` are **AGPL-3.0**; `Adam-CAD/CADAM`, `hlorus/CAD_Sketcher`, `Peak-Design/CADder`, and `HakanSeven12/OpenCADStudio` are **GPL-3.0**; `ghbalf/freecad-ai` is **LGPL-2.1**. *Rule:* Study their public architectures and design clean-room C#/Python implementations rather than linking GPL/AGPL code into proprietary or permissively licensed projects.
   - **Proprietary / Missing-License Traps:** `AuraFriday/Fusion-360-MCP-Server` carries a **proprietary** license despite appearing open on GitHub (`NOASSERTION` via API). `Peak-Design/CADder-SW-Bridge`, `contextform/freecad-mcp`, `mlightcad/awesome-cad-agent`, `Text-to-CadQuery`, `Noosbai/PrusaMCP`, and `dmikushin/orca-slicer-mcp` have **`None` / no license**, meaning default copyright reserves all rights—do not copy code from unlicensed repos.
2. **McMaster-Carr Anti-Scraping / Bot-Bypass Ban (Critical for Hardware Insertion):**
   - `cmuchancel/mcmaster-navigator-mcp` relies on `SeleniumBase` UC mode to automate browser scraping/downloads against McMaster-Carr—**violating McMaster-Carr Terms of Use** and risking IP bans/legal exposure.
   - **100% Legal Alternatives for Standard Hardware & Fasteners:**
     1. **`bd_warehouse` (`0.4.0`) / `cq_warehouse`** (`Apache-2.0`): Generates parametric ISO/DIN/ANSI bolts, nuts, washers, bearings, and gears mathematically offline to STEP/B-Rep.
     2. **Native SolidWorks Toolbox / ISO-DIN Standards**: Insert standard hardware legally via licensed local Toolbox databases.
     3. **`partcad`** (`Apache-2.0`): Federated YAML/Git hardware catalogs.
     4. **Authorized Enterprise B2B eProcurement API**: McMaster-Carr provides an official authenticated `.pfx` client-certificate API strictly for licensed commercial purchasing accounts—never automate/bypass web bot gates.
3. **Host RCE, Telemetry & SolidWorks EULA Security:**
   - Exposing unconstrained `execute_python` or raw macro execution creates arbitrary code execution risks on Windows workstations; adopt `spkane`'s pairing-token + interactive approval dialog pattern and `openscad-mcp`'s `-d` directory jailing.
   - Never repeat `MecAgent`'s free-tier mistake: zero background filesystem scanning, zero unapproved cloud CAD uploads, and explicit user-approved context boundaries for NDA/ITAR compliance.

---

## 9. Concrete Architectural Blueprint & Top Unexpected Breadcrumbs

### 9.1 Recommended Stack for a 4th-Year MechE SolidWorks Senior-Engineer Agent
Combining the best verified engineering patterns discovered across all waves:

1. **SolidWorks Execution Plane (C# `.NET` Typed STA Bridge + optional In-Process `SwPy` — modeled on `soheil-mp/solidworks-mcp` + `just1step` + `xarial/xcad` + `muerus/SolidWorks-Python`):**
   - Out-of-process .NET Tray Hub (`127.0.0.1` loopback HTTP/MCP) separated from stdio proxy so client restarts don't crash SolidWorks (or in-process `SwPy` embedded CPython for microsecond B-Rep face/edge queries).
   - `ForbidDynamic` early-bound SolidWorks PIAs + `ComArgs` VARIANT helpers; dedicated **STA thread + `IOleMessageFilter`**.
   - Win32 **`DialogWatchdog`** returning `DIALOG_BLOCKING` rather than hanging indefinitely.
   - **`PreferenceScope`** compare-and-swap export journaling, **`document_token`** write locking, `AddToDB = True` during sketch generation, explicit meter/radian unit conversion + `InvariantCulture` formatting.
   - Geometric selection (`EntityRef`, `{at}`, `{where, expect}` + `HarrierPigeon` face-labeled viewport renders) + **Tier A/B post-feature verification & rollback** + fail-closed `InterferenceDetectionManager`.
2. **Context Compression & IR Compilation (modeled on `wzyn`, `U-C4N`, `SolidPilot`, `ghbalf/freecad-ai`):**
   - Expose **3–5 dynamic discovery tools** (cutting idle tool schemas from ~59k tokens to ~1k tokens), loading modular engineering skills (`fastener-audit`, `gear-mesh-audit`, `sheetmetal-dfm`, `tolerance-fit`) on demand.
   - Compile multi-step operations via a typed **Feature Graph IR → deterministic builder** instead of guessing SolidWorks `FeatureExtrusion3` overloads.
3. **Requirement Clarification & Verification Gates (modeled on `pzfreo/specify-core` + `AgentCAD` `spec.json` + `CADCLAW`):**
   - Enforce **`Inspect → Interview & Specify (`spec.json`) → Calculate & Check Rules → Build/Repair → Verify (`check-spec` + `CADCLAW`-style assembly gates + `quiddity`/`cadtokens` PMI checks) → Deliver`**.
   - Never create geometry until required mechanical parameters (loads, duty cycle, ISO fit class, material, manufacturing process, mating fastener standard) pass a deterministic completeness schema.
4. **Deterministic Engineering & Hardware Layer (100% Legal & Verifiable):**
   - Pair Google **Gemini** APIs (reasoning, visual triage, spec dialogue) or open-source coding models **`>= 14B` parameters** (avoiding `<14B` CSG collapse) with **clean-room analytical rulebooks** (`wzyn` `DRC-DRV-*`, `Giltsch/cadtokens` / `U-C4N` ISO 286-1 tables, bearing $L_{10}$ life, involute center-distance/module/hand math) and `bd_warehouse` / SolidWorks Toolbox for legal fastener/hardware insertion.
   - Couple any VLM visual inspection with **`ai-cad` ADR-0010 analytical sanity bounds + `uncertain` verdict** and **`jarvis-onshape-mcp` view decomposition + OCR** so the agent never guesses dimensions or interference from pixels alone.

### 9.2 Top Unexpected Breadcrumbs Uncovered
1. **`soheil-mp/solidworks-mcp` (`DESIGN.md` L1–L18):** Documented 18 exact COM/API failure modes explaining why ~115/187 naive SW MCP tools silently fail (including `AddToDB=False` shrinking `r=1` to `0.9289`, STEP AP242 silently downgrading to AP203, screw mates ignoring pitch, gear mates reading ratios backward, and >100-doc session latency cliffs).
2. **`wzyn20051216/solidworks-automation-skill` (2,723★) & `muerus/SolidWorks-Python` (`SwPy`):** Proved that **3-tool dynamic discovery + domain DRC rulebooks + `CAPABILITY_GAP`** beats 150-tool MCP schemas (and uncovered SW 2026's `GetMinValue2`/`GetMaxValue2` status-code out-param trap), while `SwPy` proves embedding CPython 3.12 directly inside `SLDWORKS.exe` collapses COM latency from 100s of ms to microseconds.
3. **`pzfreo/specify-core`, `pzfreo/quiddity`, `Giltsch/cadtokens` & `CADCLAW`/`MARB`:** A nascent Rust+Python open stack already exists for **interview-driven manufacturing intent (`specify-core`)**, **73ms B-Rep feature recognition (`quiddity`)**, **zero-dep AP242 GD&T/ISO 286-1 verification (`cadtokens`)**, and **pytest-style STEP assembly CI gates (`CADCLAW` + `MARB`)**—we can adapt these exact verification patterns into live SolidWorks.
4. **MecAgent October 2026 `r/SolidWorks` PSA:** Showed how a `.NET` C# codegen SolidWorks copilot can cross enterprise NDA/ITAR red lines via background full-disk CAD scanning + perpetual free-tier training licenses (Section 7).
5. **`ReshefElisha/jarvis-onshape-mcp` 2x2 Benchmark:** Proved quantitatively on Claude Opus 4.7 that **visual spec extraction—not CAD API control—is the bottleneck** (`1.000` in 57 turns from human spec vs `0.533` in 147 turns from screenshots; `0.615` vs `0.000` on Model Mania 2021).
6. **`Pan-Chera/Multi-Agent-CAD` Cost Scaling:** Multi-agent specialization slashed token usage **62.7x** (`87.46M → 1.40M` tokens, `$29.45 → $4.85`) while raising feature completion from `132/141` to `140/141`.
7. **Legal & Hardware Catalog Minefield:** `cmuchancel/mcmaster-navigator-mcp` bypasses anti-bot protections violating McMaster TOS, while `bd_warehouse==0.4.0` (`Apache-2.0`) and `partcad` provide clean-room parametric ISO/DIN/ANSI alternatives.
8. **2026 Rust Clean-Room B-Rep & Analytical Gradient Wave (`SolidCraft` 18.4k★, `vcad` 453★, `Gensolid`):** `vcad` introduces cryptographic **`build_receipt`/`verify_receipt`** plus **analytical kernel gradients (`85ms` vs `860ms`)**, signaling where next-generation agent-native geometry kernels are heading even while industry workflows remain anchored in SolidWorks/Parasolid.

---

## 10. Wave-3 Addendum: ECAD-MCAD MCPs, Open PLM/BOM Sourcing & WebCAD UIs

> **Wave-3 Verification Standard:** All Wave-3 GitHub stats/licenses/push dates were fetched directly from `api.github.com` (`wave3_github.json` & `task-317`), PyPI versions from `pypi.org`, and HTTP statuses via `urllib` checks on 2026-11-26. All licensing and distributor Terms-of-Service constraints reflect observed official documentation and public terms.

### 10.1 ECAD-MCAD, KiCad MCPs & Bidirectional Interop Bridges

Modern electromechanical hardware demands closing the loop between PCB design (KiCad/Altium) and SolidWorks enclosures/assemblies (mounting holes, keepouts, connector cutouts, thermal clearances, and creepage).

| Project / Repo | URL | Stars | Forks | Lang | License | Last Push | Architecture & Notable Capabilities |
| :--- | :--- | ---: | ---: | :--- | :--- | :--- | :--- |
| `mixelpixx/KiCAD-MCP-Server` | https://github.com/mixelpixx/KiCAD-MCP-Server | 3,569 | 483 | Python | MIT | 2026-11-24 | **261 tools / 21 categories**, 37-tool core + `search_tools` discovery, **`KICAD_MCP_OPERATING_MODE=readonly`**, `audit_via_nets`, `set_voltage_clearance_rules`, JLCPCB 2.5M+ & LCSC, Freerouting; evolved into closed-source Rust **`Orchis-ai-LLC/Konnect-EDA`** (KiCad 10 IPC, free for students/indies) |
| `easyw/kicadStepUpMod` | https://github.com/easyw/kicadStepUpMod | 707 | 85 | Python | **AGPL-3.0** *(per README; API `None`)* | 2026-09-04 | FreeCAD ↔ KiCad bridge: pull/push PCB edge sketches, align footprints, VRML/STEP export, enclosure interference check *(explicit anti-AI-PR policy)* |
| `lamaalrajih/kicad-mcp` | https://github.com/lamaalrajih/kicad-mcp | 540 | 85 | Python | MIT | 2025-10-17 | Cross-platform KiCad 9+ MCP server (`uv`), project `kicad://projects` resources, CLI DRC checks |
| `sparkmicro/Ki-nTree` | https://github.com/sparkmicro/Ki-nTree | 252 | 55 | Python | **GPL-3.0** | 2026-07-09 | Fast part creation syncing KiCad libraries with InvenTree & supplier APIs |
| `vadmium/python-altium` | https://github.com/vadmium/python-altium | ~197 | — | Python | WTFPL v2 | — | Open-source legacy Altium binary `.SchDoc`/`.PcbDoc` OLE parser (via search index) |
| `afkiwers/inventree_kicad` | https://github.com/afkiwers/inventree_kicad | 82 | 25 | Python | MIT | 2026-11-14 | Official-style HTTP database metadata bridge feeding KiCad component tables from InvenTree |
| `KiCad/kicad-python` *(legacy)* | https://github.com/KiCad/kicad-python | 44 | 13 | Python | **GPL-2.0** | 2022-01-09 *(archived)* | Deprecated SWIG-era repo; modern official **`kicad-python==0.9.0`** (`kipy` Protobuf IPC) lives on GitLab (`kicad.org`) |
| `ProductOfAmerica/mcp-server-kicad` | https://github.com/ProductOfAmerica/mcp-server-kicad | 16 | 8 | Python | **GPL-3.0-or-later** | 2026-11-19 *(maintenance)* | 109 tools; **archived-in-practice benchmark warning** (direct S-expr edits beat MCP `18/18` vs `3/18`) |
| `Steffen-W/KiCadFiles` | https://github.com/Steffen-W/KiCadFiles | 4 | — | Python | MIT | — | Typed round-trip parser/writer for KiCad S-expression formats |
| `earthtojake/kicode` | https://github.com/earthtojake/kicode | 2 | 0 | Python | **GPL-3.0** | 2026-11-26 | `kicode==10.99.0.dev20261106`; bundles unmodified **`kicad-cli` + KiPy IPC** inside <100 MB wheels (`kicode-pcb`, `kicode-sch`) w/ isolated `$XDG_CACHE_HOME/kicode` |
| `soma-intelligence/ViaForm` | https://github.com/soma-intelligence/ViaForm | 2 | 0 | Swift/TS/Rust | **GPL-3.0-or-later** | 2026-11-25 | Unified 3D MCAD + PCB desktop/iPad app (v0.2.0) pairing **`SolidCraft` + `PCBCraft`** in a shared `.viaform` project |
| `fpoussin/solidcraft-kicad` | https://github.com/fpoussin/solidcraft-kicad | 1 | 0 | Rust | **Apache-2.0** | 2026-11-23 | KiCad 10 IPC helper + Rust converter (`Import`, `Pull from KiCad`, `Push to KiCad`) preserving outer copper, silkscreen, pads & movable 3D subcomponents |
| `13second/MAKERZ` | https://github.com/13second/MAKERZ | 1 | 0 | Python | **None** | 2026-11-21 | Early automated KiCad + SPICE + parametric 3D enclosure + JLCPCB/3DP studio |

**Critical Technical & Architectural Findings (ECAD-MCAD):**
1. **KiCad 9/10 Official IPC API (`kicad-python==0.9.0` / `kipy`) vs. Legacy SWIG:** KiCad deprecated in-process SWIG scripting in favor of a **Protobuf-over-nng (`pynng`)** local IPC server (`unix://` socket on Linux/macOS or Windows named pipe), launchable headlessly via `kicad-cli api-server` (and cleanly self-contained inside `earthtojake/kicode` wheels without polluting user config directories).
2. **`ProductOfAmerica/mcp-server-kicad` Empirical Anti-Pattern Benchmark:** In October 2026 the author put this 109-tool server into maintenance mode after running head-to-head A/B trials (Claude Opus 5.5, KiCad 10) comparing his MCP plugin against plain coding-agent file editing + `kicad-cli` ERC/DRC validation. Across 6 single-edit tasks (3 runs each), **plain direct S-expression editing + `kicad-cli` achieved `18/18` passes vs. only `3/18` through the MCP**, while a 20-edit board session consumed **`1.8x` more context** under MCP because missing granular tools and coarse board-sync calls overwrote work. *Lesson for our SolidWorks/CAD architecture:* Do not build naive "mirror every tiny sub-field" tool sprawl when structured IR + CLI/compiler validation works better.
3. **Domain-Specific Silent Bug Catching (`mixelpixx/KiCAD-MCP-Server`):** Exposed `audit_via_nets` after observing KiCad silently moving vias onto wrong nets during file saves **without DRC flagging it**, fixed a 333-pad schematic-sync bug (304 wrong pad nets), and added `set_voltage_clearance_rules` + `KICAD_MCP_OPERATING_MODE=readonly` for safe design-review agents.
4. **SolidWorks CircuitWorks, Altium CoDesigner, IDF & ProSTEP iViP IDX:**
   - **SolidWorks CircuitWorks** (included in SolidWorks Professional/Premium, plus its COM/.NET `CircuitWorks` API) handles **IDF 2.0/3.0/4.0** (static ASCII `.emn` board/placement + `.emp` component heights; open Python parsing exists inside `FreeCAD/IDF` and `kicadStepUpMod`) and **ProSTEP iViP IDX / EDMD XML** (`.idx`/`.idz` incremental design-change proposals allowing mechanical engineers to accept/reject individual component moves or keepouts). Pure standalone PyPI IDX sync libraries remain virtually nonexistent; open Python pipelines typically parse IDX `<edmd:proposal>` XML via `lxml`/`xml.etree.ElementTree`, or generate clean STEP AP242 PCB assemblies directly via `kicad-cli pcb export step`.
   - **Altium CoDesigner** (`https://www.altium.com`, HTTP `200`) replaces file drops with a cloud **Altium 365** connector panel inside SolidWorks/Inventor/Creo/Fusion, syncing board outlines, copper geometry, and rigid-flex stacks natively.

---

### 10.2 Open-Source PLM, BOM Management & Legal COTS Sourcing APIs

To audit assembly BOMs, distinguish *Make* vs. *Buy* parts, avoid duplicate brackets, and legally validate real-world COTS hardware/electronics stock without violating distributor anti-scraping clauses, three open platforms anchor the 2026 stack:

| Platform / MCP | URL | Stars | Lang | License | Last Push | PyPI / Architecture & BOM/Revision Scope |
| :--- | :--- | ---: | :--- | :--- | :--- | :--- |
| `inventree/InvenTree` <br> `inventree/inventree-mcp` | https://inventree.org <br> https://github.com/inventree/InvenTree <br> https://github.com/inventree/inventree-mcp | 7,915 <br> 6 | Python | **MIT** | 2026-11-26 <br> 2026-11-24 | `inventree==0.25.1`; `inventree-mcp` wraps REST API views directly (`describe_filters`, live `outputSchema`), **`MCP_READ_ONLY=True` default**, narrowed **OAuth2 scopes (`r:view:part`)** |
| `30350n/inventree-part-import` | https://github.com/30350n/inventree-part-import | 91 | Python | **MIT** | 2026-06-17 | Legal distributor-API CLI importing DigiKey/Mouser/LCSC parts cleanly into InvenTree |
| `partcad/partcad` | https://partcad.org <br> https://github.com/partcad/partcad | 582 | Python | **Apache-2.0** | 2026-11-25 | `partcad==0.10.17`; `partcad.yaml` hardware package manager: `pc bom` (**Make `stock` vs Buy `vendor`/`sku`**), `pc supply` / `pc supply quote`, `fileHash` + Git locking, `pc test` |
| `OmniaGit/odooplm` (`plm_mcp`, `plm_mcp_ecr`) | https://github.com/OmniaGit/odooplm | 180 | Python | **LGPL-3.0-or-later** (`plm`) / **AGPL-3.0-or-later** (`plm_mcp*`, `plm_web_3d`) | 2026-11-24 | Odoo 19 36-module PLM (`ghcr.io/omniagit/odooplm:19.0`); proprietary SourceForge CAD connectors (SolidWorks/Inventor/SolidEdge/AutoCAD/FreeCAD); **strictly read-only** HTTP `plm_mcp` + `plm_mcp_ecr` enforcing Odoo record ACLs; EBOM/MBOM/compare/date-BOM/pack-and-go |
| Legacy `OpenPLM` vs `openPLM/openplm` | https://github.com/openPLM/openplm | 0 | Python | **GPLv3-or-later** *(legacy MCAD)* / **MIT** *(`openPLM/openplm`)* | 2026-01-16 | Legacy Django MCAD OpenPLM is **GPLv3-or-later**; the separate `openPLM/openplm` MIT repo targets CPG/Retail rather than mechanical CAD |

**Official Legal Developer APIs vs. Scraping Bans (COTS Sourcing):**

| Distributor / Catalog | Endpoint Check (`2026-11-26`) | Official Developer API | Core API Terms & Technical Restrictions | Scraping Stance |
| :--- | :--- | :--- | :--- | :--- |
| **DigiKey** | https://developer.digikey.com (`HTTP 200`) | REST (OAuth 2.0) | **No bulk downloads**, no external database mirroring, tight rate limits, mandatory "Powered by DigiKey" attribution | **Strictly prohibited** (ToS + anti-bot WAF) |
| **Mouser** | https://www.mouser.com (`HTTP 200`) | REST (API keys/tokens) | Must primarily drive Mouser product sales/design-in; usage audits permitted | **Prohibited**; aggressive automated IP blocking |
| **Nexar / Octopart** | https://nexar.com (`HTTP 200`) | GraphQL (OAuth 2.0) | **No self-hosting/local caching** of datasheets or images, no data redistribution, commercial tiers required for deep supply data | **Prohibited** |
| **TraceParts** | https://www.traceparts.com (`HTTP 403` to script) | REST API Gateway | Requires transmitting end-user contact info on CAD downloads; mandatory "powered by TraceParts" attribution | **Prohibited** (no mass CAD library harvesting) |
| **Misumi** | `https://www.misumi-ec.com` *(urllib timeout)* | REST / Official Portal API | CAD/pricing data strictly restricted to genuine design-in use of Misumi components | **Prohibited** (unauthorized extraction banned) |
| **McMaster-Carr** | *(Covered in §8)* | B2B eProcurement `.pfx` cert API only | Commercial purchasing-account integration only; **never** bypass web anti-bot friction (`SeleniumBase` UC mode) | **Strictly prohibited** (use `bd_warehouse==0.4.0` Apache-2.0 or SolidWorks Toolbox instead) |

*Key Security Architecture Lesson from `inventree-mcp` & `odooplm/plm_mcp`:* Both production-grade PLM MCP servers **enforce strict default read-only mode (`MCP_READ_ONLY=True`), never bypass native app ACLs/record rules via direct SQL/ORM queries, and forbid autonomous vault check-in/release mutations**—preventing an LLM agent from accidentally releasing an unreviewed revision or corrupting checked-out SolidWorks PDM/PLM files.

---

### 10.3 Open WebCAD Viewers & Browser Parametric UI Patterns

For presenting **interactive 3D red/yellow/green audit overlays, cross-section planes, click-to-prompt face grounding, and instant parameter sliders** inside a SolidWorks `WebView2` task pane or standalone student web dashboard:

| Viewer / Engine | URL | Stars | Forks | Lang | License | Last Push | Key UI, Picking & Parametric Patterns |
| :--- | :--- | ---: | ---: | :--- | :--- | :--- | :--- |
| `elalish/manifold` (`ManifoldCAD`) | https://manifoldcad.org <br> https://github.com/elalish/manifold | 2,443 | 292 | C++ / WASM | **Apache-2.0** | 2026-11-26 | `manifold3d==3.5.5`; guaranteed topologically valid manifold booleans in WASM/JS/Python; zero degenerate self-intersections |
| `dune3d/dune3d` | https://dune3d.org <br> https://github.com/dune3d/dune3d | 2,142 | 100 | C | **GPL-3.0** | 2026-11-18 | Desktop SolveSpace-rooted parametric CAD reference (clean sketching/constraints/fillets UI; **GPL-3.0**) |
| `zalo/CascadeStudio` | https://github.com/zalo/CascadeStudio | 1,510 | 183 | JS | **MIT** | 2026-10-19 | Browser **OCCT 8.0 WASM** + JS/OpenSCAD + reusable **`cascade-core` npm**; **Tweakpane UI sliders**, feature timeline scrubber, URL state serialization, semantic `Edges(shape).parallel(...).indices()`, **`window.CascadeAPI` Agent API** |
| `KittyCAD/modeling-app` | https://github.com/KittyCAD/modeling-app | 1,350 | 142 | TS | **MIT** | 2026-11-26 | Hybrid KCL code + WebRTC 3D viewport with **bidirectional AST-to-face cross-highlighting** |
| `bernhard-42/three-cad-viewer` | https://github.com/bernhard-42/three-cad-viewer | 399 | 71 | TS | **MIT** | 2026-11-20 | Dedicated Three.js CAD component: **GPU ID-buffer picking**, topology filters (`a/v/e/f/s` hotkeys), clipping, modular **TS sliders (`ui/slider.ts`)**; powers `vscode-ocp-cad-viewer` & `cemrehancavdar/marimo-cad` (`36★`, MIT) |
| `Irev-Dev/cadhub` | https://cadhub.xyz <br> https://github.com/Irev-Dev/cadhub | 384 | 57 | TS | **GPL-3.0** | 2023-01-28 *(stale)* | Multi-kernel browser Code-CAD hub (OpenSCAD/CadQuery/CascadeStudio); inactive since early 2023 |
| `OmniaGit/odooplm` (`plm_web_3d`) | https://github.com/OmniaGit/odooplm | 180 | 124 | JS/Py | **AGPL-3.0-or-later** | 2026-11-24 | Three.js STEP/3MF/DXF viewer w/ **stencil-capped section planes**, point/face snap measurement, persisted part color/transparency picking & review markups |

**Recommended Frontend Architecture for Our Senior MechE Audit Copilot:**
1. Embed a **MIT-licensed `three-cad-viewer`** viewport (or **`cascade-core`** if client-side OCCT WASM boolean previews are required) inside a local dashboard or SolidWorks task-pane `WebView2`, avoiding `GPL-3.0` (`dune3d`, `cadhub`) and `AGPL-3.0` (`plm_web_3d`) UI dependencies.
2. Connect **GPU ID-buffer face picking** (`f`/`e`/`v` topology filter hotkeys) to `@Name` / `EntityRef` `{at: [x,y,z]}` prompt injection (`ghbalf/freecad-ai` + `soheil-mp/solidworks-mcp`) and **`modeling-app` two-way highlighting**, so clicking a red-highlighted bore/fillet in the audit viewer immediately opens the clarifying engineering rule and pre-fills Tweakpane/JSON repair sliders without forcing the user to type internal face IDs.
3. Keep PLM/sourcing agents **strictly read-only** by default (`inventree-mcp` / `plm_mcp` model), pulling verified COTS availability only through authenticated official APIs (DigiKey/Mouser/Nexar) or offline `Apache-2.0` `partcad`/`bd_warehouse` manifests while keeping all proprietary CAD files local.
