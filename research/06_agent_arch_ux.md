# CS & AI Agent Architectures for Engineering Design, Neuro-Symbolic CAD, Verification Loops & HITL UX

> **Scope:** Deep technical synthesis across (1) Proactive Requirement Elicitation & Formal Design Theory, (2) Neuro-Symbolic & Spec-Driven CAD Agent Architectures, (3) Multi-Agent Verification, Repair & Evolutionary Optimization Loops, (4) Context/Knowledge/Tool Scaling across Google Gemini/ADK & Open-Source Models, and (5) Human-in-the-Loop (HITL) CAD UX, Traceability & Geometric CI.
>
> **Audience & Context:** Written for a 4th-year Mechanical Engineering builder with access to Google APIs (Gemini, ADK, Embeddings), open-source models, and modern agent tooling (`SKILL.md`, MCP, RAG), bridging formal CS/AI architectures with real mechanical engineering rigor.
>
> **Verification Standard:** All cited URLs, arXiv IDs, repositories, licenses, and reported benchmark numbers were directly observed in public documentation, repository listings, or paper abstracts during this research session.

---

## Executive Synthesis: Why "Chat-to-CAD" Fails and What Architecture Replaces It

Most naive "AI for CAD" wrappers follow a flat **single-shot prompt $\rightarrow$ LLM $\rightarrow$ raw CAD script / API tool call** loop (often wrapped in a basic ReAct loop). That architecture fails systematically in mechanical engineering for four structural reasons:

1. **Under-Clarification Bias:** RLHF-trained LLMs are heavily biased toward answering immediately rather than asking clarifying questions (*ClarifyMT-Bench*, [arXiv:2512.21120](https://arxiv.org/abs/2512.21120); *CLAMBER*, [arXiv:2405.12063](https://arxiv.org/abs/2405.12063)). For a vague request like *"design a motor mounting bracket"*, an LLM guesses unstated loads, fastener standards, materials, and clearances instead of isolating critical ambiguities first.
2. **Spatial & Algebraic Hallucination:** Autoregressive token prediction has no built-in guarantee of dimensional consistency (`mm` vs `in`, `N·m` vs `lbf·ft`), closed-loop kinematic feasibility, or integer discrete catalog sizing (e.g., standard bolt pitches, gear tooth counts).
3. **Topological Naming Problem (TNP) & Kernel Fragility:** Imperative B-Rep APIs (OpenCASCADE/OCCT, FreeCAD, SolidWorks) dynamically re-index faces, edges, and vertices when upstream parameters change. Raw ReAct tool calls referencing fragile topological IDs (or non-commutative fillet/boolean order) cause cascading rebuild crashes.
4. **Context Rot & Tool Bloat:** Dumping 50+ SolidWorks/CAD MCP tool schemas, engineering handbooks, and conversation history into a single context window triggers **Context Rot** ([research.trychroma.com/context-rot](https://research.trychroma.com/context-rot))—causing 20%–50% retrieval/reasoning drops and massive token waste.

The modern CS solution is a **5-Layer Mixed-Initiative Neuro-Symbolic Architecture**:

```
[1. Proactive Elicitation State Machine] (EVPI / Bayesian Info Gain + Pahl & Beitz + Suh Axiomatic Design)
        │  (asks 5–15 highest-EVPI questions via progressive disclosure, not 50 dumb questions)
        ▼
[2. Formal Design Spec & Digital Thread IR] (Pydantic JSON/YAML + EARS Requirements + SysML v2 / KerML)
        │
        ▼
[3. Deterministic Symbolic & Sizing Layer] (Pint units + SymPy equations + Z3 QF_NRA + OR-Tools CP-SAT)
        │  (proves feasibility & snaps to ISO/DIN/ANSI catalog values BEFORE touching 3D geometry)
        ▼
[4. Parametric CAD Code & Grounding Layer] (CadQuery / build123d / SolidWorks via xCAD.NET + Datum-First)
        │
        ▼
[5. Multi-Modal Verification, Repair & Evolution Loop]
    ├── Deterministic Kernel Audit (OCP BRepCheck_Analyzer, BRepExtrema_DistShapeShape, CADCLAW/pytest)
    ├── Multi-View VLM Critique (CADCodeVerify / Seek-CAD style targeted visual Q&A)
    └── Repair / Optimization (Reflexion episodic memory + Tree-of-Thoughts / OpenEvolve MAP-Elites)
```

---

## 1. Proactive Requirement Elicitation ("Asking Before Building")

### 1.1 Academic Foundations: Mixed-Initiative AI, Active Questioning & Benchmarks

A mechanical CAD assistant must know **whether** to ask, **what** to ask, **in what order**, and **when to stop**. Recent NLP/AI research formalizes this rigorously:

| Work / System | Reference | Core Mechanism | Key Quantitative Findings / Metrics |
| :--- | :--- | :--- | :--- |
| **Mixed-Initiative UI Principles** | Eric Horvitz, ACM CHI '99 (Microsoft Research) | Frames automated action vs. dialogue as **Expected Utility under Uncertainty**: trigger clarification when $P(\text{wrong\_intent}) \times C(\text{rework}) > C(\text{interruption})$. Requires graceful degradation and instant user override. | Foundational HCI decision rule: in CAD, $C(\text{rework})$ (scrapped machining/3D print/broken assembly) vastly outweighs $C(\text{asking})$. |
| **ClarifyGPT** | Mu et al., [arXiv:2310.10996](https://arxiv.org/abs/2310.10996) | **Code Consistency Ambiguity Detection:** samples multiple candidate solutions for a prompt; if they diverge functionally, infers ambiguity and generates targeted clarifying questions before final synthesis. | Human eval boosted GPT-4 `Pass@1` on MBPP-sanitized from **70.96% $\rightarrow$ 80.80%** (+13.87% rel.) and MBPP-ET from **51.52% $\rightarrow$ 60.19%**. Automated multi-benchmark GPT-4 `Pass@1`: **68.02% $\rightarrow$ 75.75%**. |
| **STaR-GATE** | Andukuri et al., [arXiv:2403.19154](https://arxiv.org/abs/2403.19154) | Combines **STaR** (Self-Taught Reasoner) with **GATE** (Generative Active Task Elicitation) over **25,500** synthetic persona-task dialogues between a *Questioner* and an *Oracle/Roleplayer*. | After 2 self-improvement iterations, fine-tuned Questioner reached a **72% win rate** over the initial baseline model. |
| **CLAMBER** | Zhang et al., ACL, [arXiv:2405.12063](https://arxiv.org/abs/2405.12063) | ~**12K** benchmark categorizing *semantic, lexical, referential, and contextual* ambiguity. | Showed off-the-shelf LLMs fail to identify ambiguity reliably; naive **CoT and few-shot prompting increase overconfidence** rather than fixing under-clarification. |
| **SAGE-Agent** | Suri et al., ACL 2026 Findings, [arXiv:2511.08798](https://arxiv.org/abs/2511.08798) | Models structured uncertainty over **tool arguments & domains** using **Expected Value of Perfect Information (EVPI)** balanced with aspect-based interruption cost. Introduces **ClarifyBench** (716 tasks, 5 domains, 92 tools). | Inference: **7%–39% higher coverage** while reducing questions by **1.5–2.7×**. Uncertainty-weighted **GRPO** training raised **When2Call accuracy** from **36.5% $\rightarrow$ 65.2%** (3B) and **36.7% $\rightarrow$ 62.9%** (7B). |
| **ClarifyMT-Bench** | Luo et al., [arXiv:2512.21120](https://arxiv.org/abs/2512.21120) | **6,120** multi-turn dialogues across a **5-D ambiguity taxonomy** (*Linguistic, Intent, Contextual, Epistemic, Interactional*) and **6 simulated user personas** (*Precise [P], Partial–Vague [PV], Off–Focus [OF], Contradictory [CT]*, plus factual error/noise). Introduces **ClarifyAgent** (*perception, forecasting, tracking, planning*). | Zero-shot ClarifyAgent boosted turn-level decision accuracy on Llama-3.1-8B-Instruct (**71.2% $\rightarrow$ 88.4%**, +17.2 pts) and Qwen-2.5-7B-Instruct (**57.9% $\rightarrow$ 88.0%**, +30.1 pts), especially on noisy/contradictory turns. |
| **BED-LLM / Uncertainty-Aware Clarification** | Deng et al., [arXiv:2606.03135](https://arxiv.org/abs/2606.03135) | Formulates active questioning as **Amortized Bayesian Experimental Design (BED)** optimizing an **Information Gain Reward** over Bayesian belief updates toward the user's latent goal. | Across 5 LLM backbones on clarification-enhanced $\tau$-Bench, improves task success rate by **+3.7%** with only **+0.3** average interaction steps. |
| **ClarifyCodeBench** | Fang et al., [arXiv:2607.00711](https://arxiv.org/abs/2607.00711) | Evaluates multi-turn requirement clarification with **TKQR** (*Turn-discounted Key Question Rate*, nDCG over per-turn hits $\in [0, 1]$ rewarding early discovery of critical questions) and **ORA** (*Optimal Round Adherence*, Gaussian penalty around optimal question count $K$). | Demonstrates why dumping 50 questions or asking late hurts utility: you want maximum **TKQR** and tight **ORA** around the minimum sufficient constraint set. |
| **DesignQA** | Doris et al., MIT Motorsports, [arXiv:2404.07917](https://arxiv.org/abs/2404.07917), [github.com/anniedoris/design_qa](https://github.com/anniedoris/design_qa) (MIT) | >1,450 multimodal QA pairs grounded in a 200-page Formula SAE (FSAE) rulebook, technical drawings, and CAD views. | Essential domain benchmark for verifying whether an MLLM actually respects hard engineering rules and tolerances rather than hallucinating compliance. |

#### Translating EVPI & ClarifyGPT to Mechanical CAD
Notice two direct algorithmic transfers to CAD:
1. **CAD-Adapted ClarifyGPT (Divergence Check):** Before running expensive B-Rep generation or asking generic questions, ask a fast model (or generate 3 lightweight Design Intent JSON candidates) to check **parametric divergence**: if Candidate A infers NEMA-23 steel sheet-metal (2 mm bent) while Candidate B infers CNC 6061-T6 billet (8 mm) and Candidate C infers 3D-printed PETG, the structural variance across candidates immediately pinpoints *exactly* which 3 parameters have the highest **EVPI** (process, load, motor frame).
2. **Cost-Weighted EVPI Gate (Horvitz + SAGE-Agent):** Classify every unfilled slot in the mechanical schema by:
   - **Blast radius / Downstream coupling** (does changing this invalidate downstream geometry, fasteners, or tooling?)
   - **Recoverability** (is it a trivial fillet radius tweak later, or does it change manufacturing process / datum architecture?)
   - **Defaultability** (can ISO/engineering handbooks supply a safe default if flagged as `[ASSUMED]`?)
   Only slots with high blast radius + low recoverability + high posterior variance are asked *upfront* (5–15 crisp questions, never 50).

---

### 1.2 Translating Mechanical Design Methodologies into Agent State Machines, Slot-Filling & Knowledge Graphs

An AI agent should not invent questions ad hoc—it should walk a **formal mechanical design state machine** grounded in classic Systems & Mechanical Engineering theory:

#### A. Pahl & Beitz Systematic Design $\rightarrow$ Hierarchical Agent Phases & Slot Taxonomy
Pahl & Beitz divide design into four gated phases (*Task Clarification $\rightarrow$ Conceptual Design $\rightarrow$ Embodiment Design $\rightarrow$ Detail Design*). Their *Requirements List* (*Anforderungsliste*) maps directly onto a typed **Pydantic / JSON Schema** state object:
- **Demand (`D`) vs. Wish (`W`) Tagging:**
  - Every elicited constraint must carry `priority: Literal["DEMAND", "WISH"]`.
  - **Demands (`D`)** compile directly into **hard constraints** in `Z3` / `OR-Tools` / `pytest` assertions (e.g., *"Must survive 500 N radial load with SF $\ge$ 2.0"*).
  - **Wishes (`W`)** compile into **weighted objective terms** or **Pugh / OpenEvolve fitness scores** (e.g., *"Minimize mass"*, *"Prefer single-setup 3-axis CNC"*).
- **16-Category Checklist as Slot Coverage Tracker:** Pahl & Beitz's checklist (*Geometry, Kinematics, Forces, Energy, Material, Signals, Safety, Ergonomics, Production, Quality Control, Assembly, Transport, Operation, Maintenance, Recycling, Costs*) prevents blind spots—the agent tracks which categories are `FILLED`, `ASSUMED_WITH_DEFAULT`, `NOT_APPLICABLE`, or `CRITICAL_MISSING`.
- **Morphological Matrix (Zwicky Box) as Graph Search:** During *Conceptual Design*, sub-functions (e.g., *Transmit Torque*, *Support Axial Load*, *Seal Environment*) form rows, and candidate working principles form columns. Stored in an embedded Knowledge Graph (**LadybugDB** or **DuckPGQ**), the agent prunes physically incompatible combinations (e.g., *3D-printed PLA* + *120 °C continuous operating temp*) before committing to geometry.

#### B. Suh's Axiomatic Design (`CA → FR → DP → PV`) $\rightarrow$ Question Ordering & Coupling Auditor
Nam Pyo Suh's Axiomatic Design provides the **exact mathematical order** in which an agent should ask questions and generate features:
1. **Four Domains via Zigzagging:**
   - **Customer Attributes (`CA`)** $\rightarrow$ **Functional Requirements (`FR`)** $\rightarrow$ **Design Parameters (`DP`)** $\rightarrow$ **Process Variables (`PV`)**.
   - Agents zigzag down levels: you cannot select a physical `DP` (e.g., *M6 SHCS*) before locking its parent `FR` (*clamp 2.5 kN shear joint*), and decomposing child `FR`s depends on the chosen `DP` (e.g., choosing *weldment* vs. *bolted bracket* spawns totally different child `FR`s).
2. **Independence Axiom as Design Matrix Graph Audit:**
   $$\mathbf{\{FR\}} = [A]\mathbf{\{DP\}}$$
   - **Uncoupled (`[A]` is diagonal):** Each `DP` satisfies one `FR`. Questions can be asked in parallel (ideal for batch multi-field UI forms).
   - **Decoupled (`[A]` is lower-triangular):** Satisfying `FR_2` depends on `DP_1` already being fixed. **The triangular matrix automatically gives the topological question & build sequence!** (Ask/lock `DP_1`—like shaft diameter or motor NEMA size—*before* asking/computing `DP_2`—like bearing bore or housing OD).
   - **Coupled (`[A]` is dense/cyclic):** Changing `DP_2` breaks `FR_1` and vice versa. The agent detects cyclic coupling in the dependency graph and flags an architectural flaw *before CAD modeling* (e.g., *"Using the same wall to serve as both a compliant snap-fit spring and a rigid structural datum creates coupling—recommend splitting into two features"*).
3. **Information Axiom ($I = \log_2(1/p)$) $\rightarrow$ Tolerance & Capability Gate:**
   - $p$ is the probability that the manufacturing *System Range* falls inside the functional *Design Range*. If the user asks for $\pm 0.01\text{ mm}$ bore concentricity (*Design Range*) via FDM 3D printing (*System Range* $\pm 0.2\text{ mm}$), $p \to 0$ and $I \to \infty$—the agent immediately triggers a proactive warning proposing CNC reaming or press-fit bushings.

#### C. QFD (House of Quality), Pugh Matrix & DFMEA $\rightarrow$ Multi-Agent Critiques
- **QFD Roof Matrix:** Encodes engineering trade-offs (e.g., `+` increasing wall thickness helps stiffness vs. `-` hurts mass and cycle time). Helps the Clarification Agent explain *why* it asks trade-off questions instead of accepting contradictory wishes.
- **Pugh Decision Matrix:** When multiple concepts pass Z3 feasibility, the agent generates a structured Pugh table comparing alternatives against a **Datum** across weighted `W` criteria for Human-in-the-Loop selection.
- **DFMEA Graph Check:** Combining FMEA worksheets with Knowledge Graphs and Relational Graph Convolutional Networks (e.g., *OGPAL* framework in recent arXiv KG-FMEA work) lets an agent proactively ask failure-mode questions (*"No retention feature on this cantilever pin—what happens under vibration: circlip, shoulder bolt, or Loctite?"*).

#### D. Formal Requirements Syntax: EARS + INCOSE / ISO 29148 + SysML v2
Once the agent elicits answers, free-form chat text must be compiled into unambiguous formal requirements:
- **EARS (Easy Approach to Requirements Syntax, Alistair Mavin / Rolls-Royce):** Translates messy user intents into 5 deterministic sentence templates (`Ubiquitous`, `Event-driven` [`WHEN ...`], `State-driven` [`WHILE ...`], `Optional feature` [`WHERE ...`], `Unwanted behaviour` [`IF ... THEN ...`]) satisfying **ISO/IEC/IEEE 29148** and **INCOSE Guide to Writing Requirements (GtWR)** rules (no vague words like *"robust"*, *"optimize"*, *"sufficiently strong"*).
- **SysML v2 & KerML ("Requirements as Code"):**
  - Built on the formal **KerML** semantic kernel, SysML v2 unifies requirements, constraints, physical parts, and verification cases in text (`requirement def`, `constraint def`, `part def`, `satisfy`, `verify`) plus the OMG **Systems Modeling API & Services**.
  - **Open-Source Ecosystem & Licenses:**
    - Reference standard & pilot: [github.com/Systems-Modeling/SysML-v2-Release](https://github.com/Systems-Modeling/SysML-v2-Release)
    - Graphical web modeler: **Eclipse SysON** ([github.com/eclipse-syson/syson](https://github.com/eclipse-syson/syson), **EPL-2.0**)
    - Textual tooling: **Sensmetry SysIDE** — *important license shift*: older `sensmetry/sysml-2ls` legacy components used **LGPL-3.0**, whereas current *Syside Editor / Modeler* use a proprietary license (free for individuals, closed source), while the *Sysand* package manager remains open-source.

```sysml
// Example SysML v2 textual IR bridging EARS requirements to parametric CAD verification
package MotorMountSpec {
    private import ScalarValues::*;
    private import SI::*;

    requirement def <'REQ-01'> RadialLoadSurvival {
        doc /* [EARS: Unwanted/Event] WHEN radial load reaches 500 N, the bracket SHALL maintain safety factor >= 2.0. */
        attribute maxRadialLoad : ForceValue;
        attribute yieldStrength : PressureValue;
        attribute minSafetyFactor : Real = 2.0;
        require constraint { yieldStrength / estimatedStress >= minSafetyFactor }
    }

    part def MotorBracket {
        attribute wallThickness : LengthValue;
        attribute material : String;
        satisfy RadialLoadSurvival;
    }
}
```

##### OMG SysML v2 REST/OSLC APIs & Python Bindings (`DesignIntentIR` $\leftrightarrow$ `Sysand` / `CADCLAW`)
To make SysML v2 an active **live Digital Thread** rather than static documentation, the agent bridges its Pydantic `DesignIntentIR` directly to programmatic SysML v2 APIs and package tooling:
- **OMG Systems Modeling API & Services (REST/OpenAPI) & OSLC:** Standardizes CRUD operations over versioned `Projects`, `Branches`, `Commits`, and typed `Elements` via REST/JSON.
  - **[Systems-Modeling/SysML-v2-API-Python-Client](https://github.com/Systems-Modeling/SysML-v2-API-Python-Client)** (**LGPL-3.0**): Official OpenAPI-generated Python client communicating with compliant SysML v2 REST servers. *(Note LGPL-3.0 boundary vs. permissive tools below.)*
- **Permissive Python Parsers & Package Tooling:**
  - **[DAF-Digital-Transformation-Office/PySysML2](https://github.com/DAF-Digital-Transformation-Office/PySysML2)** (**Apache-2.0**): Parses textual `.sysml` files directly into Python objects for automated extraction of `requirement def` bounds and `part def` attributes without needing a full Java/JVM server.
  - **[sensmetry/sysand](https://github.com/sensmetry/sysand)** (**Dual MIT / Apache-2.0**, [sysand.org](https://sysand.org)): Open-source package manager and index for SysML v2 / KerML projects (CLI + Python/Java integrations) for resolving, building, and versioning modular requirement libraries (e.g., reusable FSAE/ISO fastener requirement packs).
  - **[sensmetry/sysml-2ls](https://github.com/sensmetry/sysml-2ls)**: Open-source language server providing syntax/semantic validation of agent-generated `.sysml` artifacts inside VS Code.
- **Concrete `DesignIntentIR` $\leftrightarrow$ `Sysand` / `CADCLAW` Synchronization Loop:**
  1. **Elicitation $\rightarrow$ `.sysml` + `Sysand`:** The Elicitation Agent emits a validated `DesignIntentIR` JSON, compiles it deterministically into a versioned `sysand` `.sysml` package, validates semantics via `sysml-2ls` / `PySysML2`, and optionally commits it to a branch via `SysML-v2-API-Python-Client`.
  2. **`.sysml` $\rightarrow$ `Z3` + `CADCLAW` Gates:** `PySysML2` parses each `requirement def` (`require constraint`) and `part def` attribute into `Z3` inequalities and emits corresponding mechanical checks into `cadclaw.yaml` / `pytest` assertions.
  3. **Audit Write-Back:** When `CADCLAW` runs on the compiled STEP assembly, pass/fail verification verdicts (interference gaps, mass, safety factor) are written back as `verify` / `VerificationCase` commit records on the SysML v2 branch—giving end-to-end bi-directional traceability from requirement to physical B-Rep.

#### E. Recommended 3-Tier Progressive Questioning State Machine (Never Dump 50 Questions)
Implement elicitation as a stateful graph (**LangGraph** or **Google ADK**) with three progressive tiers:
1. **Tier 1 — Blockers & Framing (3–5 questions, Batch Form):** Manufacturing process (CNC / FDM / Sheet Metal / Injection Mold), primary load/environment envelope, mating interface standard (e.g., NEMA-23, ISO metric, datum plane), material family, and budget/quantity.
2. **Tier 2 — Decoupled Follow-ups (3–6 questions, Driven by Suh's Triangular Matrix):** Only triggered for branches opened by Tier 1 (e.g., *Sheet Metal* opens bend radius, K-factor, PEM nut vs. tapped flange; *CNC* opens internal corner radii / tool-reach aspect ratios, 3-axis vs 5-axis setups).
3. **Tier 3 — Assumption Confirmation Card (0 questions if defaults accepted):** Remaining minor parameters (chamfer size, standard fillet, nominal clearance fit H7/g6 vs H11/c11) are auto-populated from handbook tables and shown as **editable chips with `[ASSUMED]` badges** so the student can override in 1 click or type *"looks good, build it"*.

---

## 2. Neuro-Symbolic & Spec-Driven CAD Agent Architectures

### 2.1 Why Naive ReAct + Raw CAD Tool Calls Fails

| Failure Mode | Mechanism Inside the CAD Kernel / Agent | Concrete Symptom |
| :--- | :--- | :--- |
| **Topological Naming Problem (TNP)** | In B-Rep kernels (OCCT, FreeCAD, SolidWorks), boolean/cut operations regenerate face and edge lists. Mapping old-to-new topology scales combinatorially ($\mathcal{O}(V^{2|E|})$ in multi-step edits). Raw code like `faces()[3]` or SolidWorks entity indices silently shifts when an upstream fillet or hole is added. | Fillets jump to the wrong edge; SolidWorks mates turn red ("missing entity"); AI enters an infinite loop trying to re-select non-existent face indices. |
| **Non-Commutative B-Rep Sequencing** | Fillet $\rightarrow$ Shell vs. Shell $\rightarrow$ Fillet produces completely different wall thicknesses or kernel failures. | Zero-thickness walls, self-intersecting shells, or silent failure of downstream booleans. |
| **Coordinate & Datum Drift** | Chaining sketches onto previously extruded faces (`sketch-on-face`) compounds local frame transforms and TNP exposure. | Floating fasteners, misaligned mounting holes across sub-parts. |
| **Unit & Dimensional Confusion** | LLMs implicitly mix `mm`, `cm`, `m`, `in`, or treat torque (`N·m`) and force (`N`) as raw dimensionless floats. | Parts scaled by $25.4\times$ or $1000\times$; bolts sized for wrong load units. |
| **Mesh vs. B-Rep Disconnect** | Pure 3D generative models (point clouds/meshes/SDFs) avoid TNP but yield non-parametric triangles without feature history, analytic cylinders, or GD&T datums. | Un-editable STL blobs unsuitable for SolidWorks assemblies or CNC CAM toolpaths. |

**Key Architectural Rule:** Never let an LLM emit raw CAD operations directly from free text. Compile **Natural Language $\rightarrow$ Typed Design Spec IR $\rightarrow$ Symbolic/SMT Solver $\rightarrow$ Datum-First Parametric Code (`CadQuery`/`build123d`/SolidWorks) $\rightarrow$ Kernel + VLM Verification**.

---

### 2.2 The Layered Intermediate Representation (IR) & Symbolic Solver Pipeline

Separating **intent**, **math/constraints**, and **B-Rep construction** turns brittle guessing into verifiable compilation:

#### Layer 1: Design Intent JSON/YAML Spec (Pydantic v2 + Gemini Structured Outputs)
Using Gemini Structured Outputs (`response_json_schema`, preserving property ordering) or **Outlines** / **XGrammar** on local models, the Elicitation Agent emits a strictly typed spec containing:
- `requirements`: list of EARS statements (`DEMAND` vs `WISH`) + target values + units
- `design_parameters`: symbolic variables (`wall_t`, `bolt_circle_d`, `n_bolts`) with bounds
- `equations` / `constraints`: algebraic relations (bending stress, shear tear-out, safety factor)
- `mating_interfaces`: explicit named datum coordinate frames (`mount_plane`, `shaft_axis`) rather than face indices
- `manufacturing_process`: process envelope constraints (min wall thickness, min internal fillet radius, draft angle)

#### Layer 2: Unit-Safe Symbolic Algebra (`Pint` + `SymPy`)
- **`Pint`** (BSD-3): Every numeric quantity from user input or catalogs is wrapped in `ureg.Quantity`. Dimensional mismatch raises `DimensionalityError` deterministically before any solver runs.
- **`SymPy`** (BSD-3): Derives closed-form mechanical expressions (e.g., $\sigma_{\text{max}} = \frac{M y}{I}$, Euler buckling $P_{\text{cr}} = \frac{\pi^2 E I}{(K L)^2}$, Hertzian contact) symbolically, computes analytical sensitivities $\frac{\partial f}{\partial x_i}$ (telling the user *which* dimension dominates deflection), and exports constraint ASTs to Z3 or SciPy.

#### Layer 3: Formal Feasibility & Discrete Sizing (`Z3` + `OR-Tools CP-SAT` + Optional `SolveSpace`)
| Solver | License | Best Mechanical Engineering Role | Why LLMs Need It |
| :--- | :--- | :--- | :--- |
| **`Z3` (`z3-solver`, `QF_NRA` / `Optimize`)** | **MIT** | Proving **continuous non-linear real arithmetic** feasibility across worst-case tolerance extremes ($T_{\min} \dots T_{\max}$), geometric clearances, interference inequalities, and kinematic bounds; returns `unsat` core explaining *which* requirements conflict! | Catches mathematically impossible requests *before* wasting 30 seconds building invalid 3D geometry. |
| **`OR-Tools CP-SAT`** | **Apache-2.0** | **Discrete combinatorial & catalog sizing:** integer gear tooth counts (exact ratios + avoiding undercutting), standard metric fastener diameters (`M3/M4/M5/M6/M8`), standard bearing bore/OD series, sheet-metal stock gauges, number of bolts $n \in \mathbb{Z}^+$. | Prevents LLMs from inventing a "3.7-mm M3.7 bolt with 14.3 gear teeth". |
| **`SciPy` (`optimize.minimize`) / `CasADi`** | BSD-3 / **LGPL-3.0** | Continuous multi-variable sizing optimization (minimum mass subject to stress/deflection constraints). | Smooth numerical refinement after discrete topology is chosen by CP-SAT. |
| **`python-solvespace` (`slvs`)** | **GPL-3.0** *(Copyleft Warning!)* | Fast 2D/3D **geometric sketch & linkage constraint solver** (tangent, perpendicular, equal length, coaxial, 4-bar linkages). | **Crucial License Boundary:** Inheriting SolveSpace's **GPL-3.0** requires isolating `slvs` in a separate subprocess/MCP server over JSON IPC if integrating with proprietary CAD (like SolidWorks), rather than in-process linking! |

#### Layer 4: Datum-First Parametric CAD Generation + Persistent Tagging
To neutralize the Topological Naming Problem (TNP) in `CadQuery` (Apache-2.0) / `build123d` (Apache-2.0) / SolidWorks:
- **Anchor to Global Datums & Coordinate Frames:** Build features on named offset planes/locations (`Plane.XY.offset(z)`) rather than faces of prior extrudes (`sketch-on-face`).
- **Semantic & Geometric Selectors (not Raw Indices):** Use `build123d` selectors like `.faces().sort_by(Axis.Z)[-1]` or `.edges().filter_by(Axis.Z)` or explicit `.tag()` labels rather than `faces()[3]`.
- **SolidWorks API (`xCAD.NET` / COM):** Anchor sketches to named Reference Planes (`Plane1`, `Front Plane`) and track features by user-assigned feature names + `GetEntityName` / persistent attribute tags (`IAttributeDef`), never screen-pick coordinates alone.
- **Explicit B-Rep Ordering Rules (baked into `SKILL.md`):** Primary additive solids $\rightarrow$ subtractive functional cutouts $\rightarrow$ structural ribs $\rightarrow$ drafts $\rightarrow$ cosmetic fillets/chamfers *last* (so fillet failures never break datum geometry).

---

### 2.3 State-of-the-Art Neuro-Symbolic CAD Agents, Foundation Systems & RLVR (2024–2026)

A rapid paradigm shift occurred between 2024 and 2026: moving away from custom opaque token sequences (DeepCAD-style vectors) toward **LLMs generating executable Python CAD code (`CadQuery`/`build123d`/FreeCAD)** paired with **VLM visual feedback** and **Reinforcement Learning with Verifiable Rewards (RLVR / GRPO)** grounded in the B-Rep kernel.

| System | Reference & Code | Architecture Pattern | Key Breakthrough / Metric |
| :--- | :--- | :--- | :--- |
| **Query2CAD** | Badagabettu et al., [arXiv:2406.00144](https://arxiv.org/abs/2406.00144), [GitHub](https://github.com/akshay140601/Query2CAD) | Training-free LLM generates FreeCAD Python macros; uses BLIP-2 visual caption feedback + optional HITL refinement loop. | Early proof that general LLMs + visual caption loop can self-correct macro geometry. |
| **CADCodeVerify** | Alrashedy et al. (Georgia Tech, ICLR), [arXiv:2410.05340](https://arxiv.org/abs/2410.05340), [GitHub](https://github.com/Kamel773/CAD_Code_Generation) | **VLM Question-Answering Critic:** renders generated CadQuery 3D models into multi-view images, prompts a VLM to generate & answer targeted verification questions against design intent, and feeds repairs back. Introduces **CADPrompt** (200 prompts + expert code). | Reduced GPT-4 Point Cloud distance by **7.30%** and raised compile/success rate up to **+5.5%**. |
| **CAD-Assistant** | Mallis et al. (ICCV), [arXiv:2412.13810](https://arxiv.org/abs/2412.13810), [GitHub](https://github.com/dimitrismallis/CAD-Assistant) | Tool-augmented VLLM planner executing Python scripts inside a FreeCAD Python API environment to process text, sketches, and 3D scans. | Strong generic solver across 2D/3D partitions of **SGP-Bench** (CAD QA, sketch parameterization). |
| **CADFusion** | Wang et al., [arXiv:2501.19054](https://arxiv.org/abs/2501.19054) | Alternating training framework infusing **Visual Feedback** directly into LLM text-to-CAD alignment. | Bridges pure-text generation blind spots on 3D proportion and feature placement. |
| **CAD-Llama** | Li et al. (CVPR), [arXiv:2505.04481](https://arxiv.org/abs/2505.04481) | Adaptive pretraining using **Structured Parametric CAD Code (SPCC)**—a hierarchical semantic code format tailored for LLM attention. | Improves parametric editability and hierarchical structural coherence. |
| **Text-to-CadQuery** | Xie & Ju, [arXiv:2505.06507](https://arxiv.org/abs/2505.06507), [GitHub](https://github.com/Text-to-CadQuery/Text-to-CadQuery) | Fine-tunes open LLMs directly on **170,000** augmented Python CadQuery script annotations instead of custom CAD DSLs. | Exploits LLMs' strong Python spatial/coding priors, achieving up to **69.3% top-1 exact match** improvement. |
| **Seek-CAD** | Li et al., [arXiv:2505.17702](https://arxiv.org/abs/2505.17702), [GitHub](https://github.com/Sunny-Hack/Seek-CAD) | **Training-free local inference** using **DeepSeek-R1** CoT + VLM visual feedback, structured around an **SSR** paradigm (*Sketch, Sketch-based feature, Refinements*). | Shows local reasoning models + structured SSR decomposition work without costly custom SFT. |
| **CAD-Coder** | Guan et al. (NeurIPS), [arXiv:2505.19713](https://arxiv.org/abs/2505.19713), [GitHub](https://github.com/gudo7208/CAD-Coder) | Open-source VLM trained on **GenCAD-Code** (163k+ pairs) using **SFT + GRPO** with verifiable **syntax/format** and **3D geometric (Chamfer)** rewards. | Achieves near-100% syntax validity and superior 3D solid similarity over SFT-only baselines. |
| **CAD-RL** | Niu et al., [arXiv:2508.10118](https://arxiv.org/abs/2508.10118) | Multimodal CoT + RL post-training on the **ExeCAD** dataset using 3 verifiable signals: executability, geometric accuracy, and external evaluation. | Demonstrates execution-grounded RL prevents brittle syntax/API guesses. |
| **ReCAD** | Yu et al. (AAAI), [arXiv:2512.06328](https://arxiv.org/abs/2512.06328) | Hierarchical primitive learning + RL over VLM backbones for editable parametric CAD generation. | Slashed out-of-distribution image-to-CAD mean Chamfer Distance from **~272 down to ~80** with high editability. |
| **BrepCoder** | Kim et al., [arXiv:2602.22284](https://arxiv.org/abs/2602.22284) *(CC BY-NC-ND 4.0 paper)* | Unified MLLM aligning construction Python code directly with native B-Rep reasoning (reverse engineering, completion, error correction, CAD-QA). | Bridges raw B-Rep inspection and code synthesis in one model. |
| **FutureCAD** | Li et al., [arXiv:2603.11831](https://arxiv.org/abs/2603.11831), [GitHub](https://github.com/JohanStackk/FutureCAD) (MIT) | Combines LLM CadQuery script generation with **`BRepGround`**, a text-based B-Rep primitive grounding transformer for selecting edges/faces (fillets/chamfers). Trained via SFT + RL (**`veRL`**). | Directly attacks the **TNP / edge-selection failure mode** in generated CadQuery scripts. |
| **Embodied CAD** | [arXiv:2606.31252](https://arxiv.org/abs/2606.31252) | Formulates parametric **B-Rep assembly modeling** as a solver-grounded closed loop (`Intent → Skill Planning → CAD Execution → Solver Feedback → Reflection`) over an **L0–L4 stratified skill library**. | Extends single-part generation to constraint-grounded multi-part assemblies. |
| **ConCAD** | Zhai et al., [arXiv:2609.34494](https://arxiv.org/abs/2609.34494) | **GRPO** with **dual-granularity rewards** (code-level constraint supervision + execution-level geometry) and introduces **G-CSR** (*B-rep Geometric Constraint Satisfaction Rate*). | Evaluates not just visual shape (IoU/Chamfer) but whether relational CAD constraints hold on the resulting B-Rep. |
| **MechAgents** | Ni & Buehler (MIT), [arXiv:2311.08166](https://arxiv.org/abs/2311.08166) | Multi-agent LLM team autonomously writing, executing, and self-correcting Finite Element Method (FEM) elasticity scripts. | Blueprint for chaining CAD generation directly into automated FEA structural verification agents. |

---

### 2.4 Bridging Topology Optimization & Generative Design to Parametric B-Rep (Not Dead STL)

Standard structural topology optimization (**SIMP** — Solid Isotropic Material with Penalization, or **Level-Set** methods) produces voxel density fields or jagged STL meshes. While visually organic, raw meshes are **un-editable dead ends** for SolidWorks assemblies: they lack analytic cylindrical bearing bores, planar mating datums, parametric feature trees, and 2.5D/3-axis CNC machining semantics.

A neuro-symbolic agent avoids the "dead STL trap" by implementing a **4-Stage Topology-to-Parametric-B-Rep Pipeline**:

1. **CAD-Native Design Space & Keep-In/Keep-Out Partitioning:**
   - **[yeicor-3d/dl4to4ocp](https://github.com/yeicor-3d/dl4to4ocp)** (**MIT**): Bridges deep-learning topology optimization (`dl4to`) directly with `OCP` (`CadQuery` / `build123d`) solids—letting the CAD model define the exact design domain, non-design keep-in zones (bolt bosses, bearing seats), and keep-out clearance envelopes natively.
   - **[jihoonkim888/PyTopo3D](https://github.com/jihoonkim888/PyTopo3D)** (**MIT**; paper *PyTopo3D: A Python Framework for 3D SIMP-based Topology Optimization*, Kim & Kang, [arXiv:2504.05604](https://arxiv.org/abs/2504.05604), CC BY 4.0): GPU-accelerated (CuPy) 3D SIMP solver supporting STL obstacle/domain imports and sparse solvers.
2. **Skeletonization & Structural Graph Extraction:**
   - Apply **Curve Skeletonization / Medial Axis Transform (MAT)** (e.g., `pc-skeletor`) to extract a 1D structural centerline graph (nodes = load-junction hubs, edges = struts/load paths with local cross-sectional radii) from the thresholded density iso-surface.
3. **Analytic & Neural Surface Reverse Engineering:**
   - **Yin, Xiao & Cirak** (*Topologically robust CAD model generation for structural optimisation*, *CMAME*, [arXiv:1906.07631](https://arxiv.org/abs/1906.07631)): Converts voxel topology optimization outputs into compact spatial frame structures / CSG primitives and trimmed **NURBS B-Rep** models.
   - **Point2CAD** (Liu et al., [arXiv:2312.04962](https://arxiv.org/abs/2312.04962)): Hybrid analytic-neural reverse engineering fitting exact parametric surfaces (planes, cylinders, cones, spheres, B-splines) and boundary topology from point clouds.
   - **GraphBrep** ([arXiv:2507.04765](https://arxiv.org/abs/2507.04765)): Graph diffusion directly over compact B-Rep surface adjacency graphs.
4. **Parametric Code Re-Synthesis (`build123d` / `CadQuery` / SolidWorks):**
   - Instead of exporting raw smoothed B-Rep blobs, the agent **fuses deterministic analytic interfaces with synthesized structural primitives**:
     - Keep-in bearing housings, bolt bosses, and datum planes are regenerated from the original `DesignIntentIR` exact specs (preserving `H7` bores and `M6` hole callouts).
     - Skeleton edges become **parametric lofts, sweeps, or 2.5D CNC rib/pocket sketches** (for manufacturing processes like 3-axis milling where organic overhangs are unmachinable).
     - Final B-Rep passes `BRepCheck_Analyzer`, `CADCLAW`, and an automated FEA re-check (`MechAgents` / CalculiX) to verify the fitted parametric part meets the SIMP stiffness/mass targets.

---

## 3. Multi-Agent Verification, Repair & Evolutionary Optimization Loops

### 3.1 Dual-Track Verification (Symbolic Kernel + Multi-View VLM Critique)

Visual inspection alone misses hidden back-side interference and 0.1 mm tolerance errors; kernel checks alone miss semantic intent (e.g., *"built a valid solid cube instead of an L-bracket"*). Production CAD agents require **two orthogonal critics**:

1. **Deterministic Geometric & Engineering Critic (Zero-Hallucination):**
   - **Topological Integrity:** `OCP.BRepCheck.BRepCheck_Analyzer(shape.wrapped).IsValid()` — catches open shells, inverted normals, self-intersecting faces.
   - **Assembly Interference & Clearance:** `OCP.BRepExtrema.BRepExtrema_DistShapeShape(a.wrapped, b.wrapped)` — verifies exact minimum Euclidean gap (e.g., `dist >= 0.25 mm` clearance or `dist == 0.0` flush mate without penetration).
   - **Invariants & Mass Properties:** Assert `volume`, `bounding_box`, `center_of_mass`, expected face/hole cylinder radii, and DFM rules (min wall thickness via ray-casting/medial axis, max overhang angle for 3D printing, min pocket corner radius $\ge$ endmill radius).
   - **CADCLAW / MARB Declarative Gates:** [github.com/sunnyday-technologies/CADCLAW](https://github.com/sunnyday-technologies/CADCLAW) (MIT, [cadclaw.io](https://cadclaw.io)) compiles STEP assemblies from `cadclaw.yaml` connector frames and validates interference, adjacency tolerances, and BOM consistency—plus exposes an MCP server and powers the **MARB** benchmark (`sunnyday-technologies/MARB`).
2. **Multi-View VLM Visual Critic (*CADCodeVerify* + *Seek-CAD* Pattern):**
   - Render 4–6 calibrated views (Iso front-top-right, Iso back-bottom-left, Front, Top, Right, plus cross-section/exploded view) with **axes triads, bounding-box scale bars, and translucent/wireframe overlays**.
   - **Targeted Question Generation (Not "Does this look good?"):** Generate explicit binary/quantitative checklists from the Design Spec (e.g., *"1. Are there 4 countersunk holes symmetric about the motor bore? 2. Does the gusset rib connect the vertical flange to the base plate without floating?"*).

### 3.2 Repair & Design-Space Search Patterns

| Pattern | Citation / Repo | When to Use in Mechanical CAD | Key Implementation Mechanism |
| :--- | :--- | :--- | :--- |
| **Reflexion (Verbal Episodic Memory)** | Shinn et al., NeurIPS 2023, [arXiv:2303.11366](https://arxiv.org/abs/2303.11366) | **Iterative CAD build & error repair** (syntax errors, `BRepCheck` failures, VLM mismatch). | Convert raw OCCT tracebacks + VLM mismatch notes into a concise verbal *self-reflection* (*"Fillet of R=5 mm failed because flange thickness was 4 mm; reduce fillet to $\le 1.5\text{ mm}$ or apply after rib boolean"*) stored in an episodic buffer across retries so the actor never repeats the same bug. |
| **Tree of Thoughts (ToT)** | Yao et al., NeurIPS 2023, [arXiv:2305.10601](https://arxiv.org/abs/2305.10601) | **High-stakes architectural branching** (e.g., choosing sheet metal vs. machined rib vs. weldment, or solving complex multi-part spatial routing). | Explore 3–5 distinct topological strategies at depth 1, evaluate each via Z3/CP-SAT + cheap coarse B-Rep check, prune failing branches early, and expand only surviving candidates. |
| **FunSearch** | Romera-Paredes et al., *Nature* 2024, [DOI:10.1038/s41586-023-06924-6](https://doi.org/10.1038/s41586-023-06924-6) | Evolving single parametric geometry/heuristic functions against an exact evaluator. | LLM mutates code; deterministic evaluator scores it; island population stores best functions as few-shot prompts. |
| **AlphaEvolve / OpenEvolve / CodeEvolve** | DeepMind [arXiv:2506.13131](https://arxiv.org/abs/2506.13131); [openevolve](https://github.com/algorithmicsuperintelligence/openevolve) (**Apache-2.0**); [codeevolve](https://github.com/inter-co/science-codeevolve) (**Apache-2.0**) | **Multi-objective CAD optimization** (Pareto search over mass, stiffness/FEA deflection, CNC machining setup time, print support volume) where gradients aren't trivial or topology changes discretely (adding lightening pockets, changing rib patterns). | Uses **MAP-Elites / CVT-MAP-Elites** quality-diversity archives + asynchronous island populations + diff-based LLM mutations. Instead of converging to one brittle optimum, maintains a **diverse gallery of valid designs** (e.g., lightest valid bracket vs. cheapest 2-axis sheet-metal bracket vs. easiest-to-print bracket) for the human engineer to pick! |

---

## 4. Context, Knowledge & Tool Scaling + Google & Open-Source Orchestration

### 4.1 Combating "Context Rot" with Dynamic MCP & `SKILL.md` Progressive Disclosure

In July 2025, Chroma's **Context Rot** report ([research.trychroma.com/context-rot](https://research.trychroma.com/context-rot), `chroma-core/context-rot`) empirically demonstrated that LLM reasoning and retrieval degrade **20%–50%** on long inputs (10k $\rightarrow$ 100k+ tokens), with *low-similarity semantic queries* and *irrelevant distractors* degrading fastest. Naive MCP setups that dump 60+ SolidWorks/CAD tool schemas upfront burn **50k–150k tokens** before turn 1.

Two complementary standards solve this via **Progressive Disclosure** (*just-in-time, not just-in-case*):

1. **Dynamic MCP Tool Discovery & "Code Execution with MCP":**
   - Instead of injecting all CAD/SolidWorks/FEA tool JSON schemas into every prompt, expose a lightweight **Tool Search / Deferred Loading** index or **Filesystem / Code Mode** (as documented in Anthropic's *"Code execution with MCP"* engineering pattern), where the agent searches/imports only the needed modules inside a Python sandbox and returns compact structured receipts—reducing benchmark token consumption from **~150,000 tokens to ~2,000 tokens (~98.7% reduction)**.
2. **Agent Skills (`SKILL.md`, [agentskills.io](https://agentskills.io), Apache-2.0 / CC BY 4.0 under Linux Foundation AAIF):**
   - **MCP = Raw Capabilities** (e.g., `sw_create_extrude`, `occt_check_interference`, `query_mcmaster_sql`).
   - **`SKILL.md` = Engineering SOPs & Playbooks** (e.g., `skills/iso-bolted-joint-design/SKILL.md`, `skills/dfm-cnc-3axis-audit/SKILL.md`, `skills/solidworks-mate-repair/SKILL.md`).
   - **3-Layer Loading:**
     1. *Startup (~100 tokens/skill):* Only YAML `name` and `description` triggers sit in the system prompt.
     2. *Activation:* When task intent matches, read the full `SKILL.md` procedure.
     3. *Execution:* Reference tables (`references/iso_2768_tolerances.md`) and helper verification scripts (`scripts/check_bolt_tearout.py`) are loaded/executed only when needed.

### 4.2 Hybrid Knowledge Architecture: GraphRAG + Hybrid BM25/Dense + SQL Engineering Catalogs

Engineering knowledge splits into three distinct data shapes that **must not** be shoved into a single naive vector database:

| Data Shape | Examples | Storage & Retrieval Engine | Why Vector-Only RAG Fails Here |
| :--- | :--- | :--- | :--- |
| **Exact Tabular Standards & COTS Catalogs** | ISO 4762 socket head cap screw dimensions, tap drill sizes, bearing IDs/ODs/dynamic load ratings ($C$), sheet metal bend deductions, material $S_y / E$ tables. | **DuckDB** (MIT) or **SQLite + FTS5** queried via deterministic tool / SQL generation. | Semantic vector search confuses `M6×1.0` vs `M6×0.75` or `608-2RS` vs `6008-2RS`—causing fatal sizing bugs. Exact SQL filtering is mandatory. |
| **Connected Engineering Rules, FMEA & SysML Dependency Graphs** | Suh's FR–DP–PV matrices, DFMEA failure-cause chains, assembly mate dependencies, FSAE/ASME multi-clause cross-references. | **LadybugDB** ([github.com/LadybugDB/ladybug](https://github.com/LadybugDB/ladybug), **MIT** — active community fork after `kuzudb/kuzu` was archived Oct 10, 2025 post-Apple acquisition) or **DuckPGQ** ([github.com/cwida/duckpgq-extension](https://github.com/cwida/duckpgq-extension), **MIT** — SQL:2023 SQL/PGQ graph extension inside DuckDB, unifying tabular COTS + graph queries in one embedded engine) + **LightRAG** (`HKUDS/LightRAG`, **MIT**) / **HippoRAG** (`OSU-NLP-Group/HippoRAG`, **MIT**). *(Note: **FalkorDB** [`FalkorDB/FalkorDB`] is a fast GraphBLAS server alternative, but uses **SSPLv1** source-available licensing—not OSI permissive.)* | Multi-hop impact questions (*"If I switch this motor flange from aluminum to nylon, which thermal/creep/grounding requirements break?"*) require graph traversal, not top-$k$ cosine chunks. |
| **Unstructured Handbooks, Datasheets & Design Guides** | Machinery's Handbook notes, Protolabs/Xometry DFM PDFs, vendor application notes, past project ADRs. | **Hybrid BM25 + Dense Vector** fused via **Reciprocal Rank Fusion (RRF)** (`k = 60`, Cormack et al., SIGIR 2009: $\sum_{r \in R} \frac{1}{60 + r(d)}$) + cross-encoder reranking. | Dense embeddings miss exact part codes/clauses (`DIN 912`, `GD&T ⟂`); BM25 misses conceptual synonyms (*"cantilever snap hook fatigue"*). RRF captures both cleanly. |

---

### 4.3 Google Stack Architecture (Gemini API + Google ADK + Alternatives)

| Component | Exact Verified Capabilities & Docs | Architectural Fit for MechE CAD Agent |
| :--- | :--- | :--- |
| **Gemini API Context Caching** | [ai.google.dev/gemini-api/docs/caching](https://ai.google.dev/gemini-api/docs/caching) — **Implicit caching** enabled by default on Gemini 2.5, 3, and newer models (min **2,048 tokens** on Gemini 2.5 Flash/Pro; **4,096 tokens** on Gemini 3/4/newer tiers). **Explicit caching** with configurable TTL supported via `generateContent` on eligible 2.5/3 models. **Batch API** offers ~50% discount for offline parameter sweeps/evals. | Put static DFM rulebooks, ISO catalog schemas, CadQuery/build123d API cheat sheets, and the active SysML v2 spec in the cached prefix so multi-turn repair loops pay heavily discounted cached input tokens! |
| **Gemini Structured Outputs** | [ai.google.dev/gemini-api/docs/structured-output](https://ai.google.dev/gemini-api/docs/structured-output) — Supports full JSON Schema (`anyOf`, `$ref`), Pydantic/Zod binding, **preserves schema property ordering**, and works alongside Function Calling & Code Execution. | Enforce schema field order: `reasoning_trace` $\rightarrow$ `equations_used` $\rightarrow$ `design_parameters` $\rightarrow$ `next_questions`, giving chain-of-thought *inside* strict JSON without regex fragility! |
| **Gemini Code Execution** | [ai.google.dev/gemini-api/docs/code-execution](https://ai.google.dev/gemini-api/docs/code-execution) — Built-in Python sandbox inside the model turn loop. | Ideal for quick sanity math, unit conversions, or validating beam/stress equations inline before emitting the CAD spec. (Heavy OCCT/Z3 runs still execute in your local Python/MCP sandbox.) |
| **Gemini Multimodal & Embeddings** | [ai.google.dev/gemini-api/docs/embeddings](https://ai.google.dev/gemini-api/docs/embeddings) — Native multimodal understanding across PDFs (2D drawings/datasheets), multi-view PNGs, and turntable videos; **`gemini-embedding-2`** (multimodal text/images/video/audio/PDFs, **8,192** max input tokens, **Matryoshka Representation Learning / MRL** truncatable from 3072 dims) vs. legacy text-only **`gemini-embedding-001`** (**2,048** max input tokens). | Index full multi-page datasheet excerpts, CAD multi-view thumbnails, and 2D engineering PDFs in a unified 8,192-token multimodal MRL embedding space (e.g., 768-dim for fast SQLite/LanceDB storage). |
| **Google ADK (`google/adk-python`)** | **Apache-2.0**, ~22k stars, [google.github.io/adk-docs](https://google.github.io/adk-docs/) — Ships `ContextCacheConfig`, `MCPToolset` (consuming local CAD/SolidWorks/Z3 MCP servers), `BuiltInCodeExecutor`, **`ToolConfirmation` + resumable HITL runs**, A2A protocol, and `adk web` visual trace UI. | Fastest turnkey runtime if standardizing on Gemini + MCP + local dev UI; also supports LiteLLM/Ollama routing for hybrid local models. |
| **LangGraph (`langchain-ai/langgraph`)** | **MIT**, ~45k stars — Low-level cyclic stateful graph engine with durable checkpointing and native **`interrupt()`** HITL pause/inspect/edit/resume primitives. | Best when you need rock-solid custom cyclic state machines (Elicitation Loop $\leftrightarrow$ Z3 Feasibility $\leftrightarrow$ Repair Loop $\leftrightarrow$ Human Property Form approval) with full state time-travel. |
| **PydanticAI (`pydantic/pydantic-ai`)** | **MIT**, ~21k stars — End-to-end Pydantic type safety, typed dependency injection, MCP support, Logfire OpenTelemetry tracing, durable execution adapters (Temporal/DBOS/Prefect). | Best lightweight Pythonic core for strictly typed neuro-symbolic pipelines where every stage (`SpecIR`, `SolverResult`, `AuditReport`) is a Pydantic validator with automatic retry on validation failure. |

**Hybrid Orchestration Sweet Spot:** Run **LangGraph** (or **PydanticAI**) as the deterministic state machine orchestrator (or **Google ADK** for rapid `adk web` + `ContextCacheConfig` + `MCPToolset`), routing **high-level elicitation, PDF datasheet reading, and multi-view VLM critique** to Gemini (with cached rulebooks) while optionally offloading **privacy-sensitive local SolidWorks geometry scripts or rapid batch mutations** to local open-source models!

---

### 4.4 Open-Source Models, Constrained Decoding & Local RLVR Training (2025–2026)

| Layer | Verified Open-Weight Stack & Licenses | Engineering Capability & Role |
| :--- | :--- | :--- |
| **Code & CAD Generation Models** | **Qwen2.5-Coder / Qwen3-Coder** (**Apache-2.0** for primary dense & MoE lines), **DeepSeek-R1** & distilled variants (**MIT** / inherited base license) | Local `CadQuery` / `build123d` / SolidWorks C# synthesis, constraint formula generation, and local *Seek-CAD*-style training-free CoT refinement. |
| **Local Multimodal VLM Critics** | **Qwen3-VL** (**Apache-2.0**) | Offline multi-view render inspection and 2D engineering drawing QA when proprietary parts cannot leave a workstation/university lab. |
| **Local Inference & Prefix Caching** | **Ollama** (single-workstation dev), **vLLM** (PagedAttention), **SGLang** (RadixAttention) | **SGLang's RadixAttention** automatically shares KV-cache prefixes across branching ToT / OpenEvolve CAD mutations—slashing local GPU latency dramatically. |
| **Grammar-Constrained Decoding** | **XGrammar** (`mlc-ai/xgrammar`, **Apache-2.0**), **Outlines** (`dottxt-ai/outlines`), **`llama.cpp` GBNF** | Compile JSON Schema, **EARS requirement templates**, or **SysML v2 / CadQuery AST subsets** into token-level masks at inference time—making syntax violations mathematically impossible even on 7B–14B local models! |
| **LoRA & Verifiable RL (`GRPO` / RLVR)** | **Unsloth** (`unslothai/unsloth`, **Apache-2.0** core; note studio AGPL), **TRL** (`huggingface/trl`, **Apache-2.0** `GRPOTrainer`), **verl** (`volcengine/verl`, **Apache-2.0**, used in *FutureCAD*) | **The Killer MechE Training Loop (RLVR):** You don't need human preference labels for geometry! Fine-tune a local `Qwen-Coder` with **GRPO** using a deterministic Python reward: $R = w_1 \mathbb{I}(\text{executes}) + w_2 \mathbb{I}(\text{BRepCheck\_Analyzer.IsValid()}) + w_3 \mathbb{I}(\text{Z3/Pint pass}) + w_4 \text{IoU/Chamfer} - w_5 \text{CADCLAW\_interferences}$. |

#### RLVR/GRPO Sandbox Trade-Off: `CadQuery` (Python) vs. SolidWorks C# / `xCAD.NET`
| Dimension | `CadQuery` / `build123d` (Python) | SolidWorks API via `xCAD.NET` (C#) |
| :--- | :--- | :--- |
| **Headless Parallelism** | **Gold Standard for RLVR:** Pure in-memory Python/OCCT runs inside hundreds of parallel Linux Docker containers at **millisecond latency**, zero license-seat limits. | **Bottlenecked:** Relies on Windows Desktop COM automation, `dotnet build` per rollout, virtual displays, and commercial license seats (**seconds per rollout**). |
| **Recommended Training Pattern** | Run **GRPO** rollouts directly against `CadQuery`/`build123d` + `BRepCheck_Analyzer` + `CADCLAW` verifiable rewards. | **Do not run raw GRPO loops against SolidWorks COM.** Train/optimize policy on `DesignIntentIR` + Python `CadQuery`, then deterministically transpile or emit `xCAD.NET` feature calls at inference time (evaluating only top-1 candidates in SolidWorks). |

---

## 5. Human-in-the-Loop (HITL) UX, Traceability & Unit-Tested Parametric Parts

A 4th-year MechE doesn't want to debug JSON logs in a terminal—they live in **SolidWorks**, **VS Code**, or a **browser viewer**. The UX must unify interactive geometry, parametric forms, and engineering rationale.

### 5.1 Three Production HITL Surfaces

| Surface | Verified Tech Stack & Licenses | Killer HITL UX Patterns |
| :--- | :--- | :--- |
| **1. Native SolidWorks Add-In (Task Pane + PropertyManager)** | **[xarial/xcad](https://github.com/xarial/xcad)** (**MIT**) C# add-in framework + **WPF + Microsoft `WebView2`** hosting a **React/TypeScript** app inside a SolidWorks `TaskPane` (via `PostWebMessageAsJson` $\leftrightarrow$ `window.chrome.webview.postMessage`). | • **Interactive Clarification Cards** docked beside the viewport (multiple-choice + numeric units + `[ASSUMED]` default pills).<br>• **"Click Face/Edge to Ground" Bridge:** User clicks a mating face in SolidWorks; C# sends persistent ref/normal/coordinate to the React/AI panel so the LLM never guesses face indices!<br>• **Pre-Rebuild Diff Preview:** Show Z3 safety-factor gauges & parameter diffs before firing `ModelDoc2.EditRebuild3()`. |
| **2. VS Code Code-CAD Workbench** | **[gumyr/build123d](https://github.com/gumyr/build123d)** (**Apache-2.0**) or **[CadQuery/cadquery](https://github.com/CadQuery/cadquery)** (**Apache-2.0**) + **[bernhard-42/ocp-cad-viewer](https://github.com/bernhard-42/ocp-cad-viewer)** (**Apache-2.0**) | • Live side-by-side Python CAD code + interactive 3D B-Rep viewer.<br>• Interactive measurement picking, clipping planes, face/edge ID inspection, and `pytest` / `CADCLAW` pass/fail badges directly per part commit. |
| **3. Zero-Install Web Configurator / Review Portal** | **[sgenoud/replicad](https://github.com/sgenoud/replicad)** (**MIT**) over **OpenCascade.js** (**LGPL-2.1** Wasm), or **[elalish/manifold](https://github.com/elalish/manifold)** (**Apache-2.0**) + **Three.js** | • Auto-generate live **parametric slider & dropdown forms** straight from the Pydantic `DesignIntentIR` JSON Schema.<br>• Great for showing professors/teammates interactive Pareto options from `OpenEvolve` (sliding between "Lightest" vs. "Cheapest CNC"). |

#### Bidirectional WebCAD Picking (`ocp-cad-viewer` / `OpenCascade.js` $\rightarrow$ Agent Context)
To let a user click a face or edge in the 3D viewport and say *"chamfer this edge 2 mm"* or *"mate the motor here"* without TNP breakage:
- **In `ocp-cad-viewer` (Apache-2.0) / `three-cad-viewer` (MIT, v4+):** Picking uses an offscreen **GPU color-encoded ID buffer** (faster and cleaner than CPU `THREE.Raycaster` over exploded meshes). Double-clicking or selecting emits a **`lastPick`** payload over **WebSockets (default port `3939`)** containing `component` path (e.g., `/Group/Solid/faces/faces_1`), world `point` `{x, y, z}`, and `boundingBox`.
- **In Custom Browser CAD (`OpenCascade.js` + `Replicad`):** During `BRepMesh_IncrementalMesh` tessellation, store a triangle-to-`TopoDS_Face`/`TopoDS_Edge` index map inside Three.js `BufferGeometry` metadata/userdata so Three.js `Raycaster` hits resolve directly back to the parent B-Rep sub-shape.
- **TNP-Safe Agent Bridge (Critical Pattern):** Never feed raw volatile `faces_1` strings straight into generated CAD scripts! Have the Python/MCP bridge look up the clicked `TopoDS_Face`/`Edge` in the live OCCT shape and extract **invariant geometric descriptors** (`entity_type`, `centroid`, `boundingBox`, `surface_type` [`PLANE`/`CYLINDER`], `normal_or_axis`, `radius`), injecting that structured `@selection` context so the agent emits resilient **Finders / Selectors** (e.g., `Replicad`: `.faces().filter(f => f.isPlanar()).sortBy('z').last()`, or `build123d`: `.faces().filter_by(Axis.Z).sort_by(Axis.Z)[-1]`).

### 5.2 Design Rationale Capture & Traceability (`IBIS → DRed → ADRs`)

CAD files record *what* geometry exists, never *why*. To make AI decisions auditable by a senior engineer or design review board:
- **IBIS (Issue-Based Information System, Kunz & Rittel) & Cambridge DRed (Design Rationale Editor):** Proven at Rolls-Royce and BAE Systems (e.g., Airbus A350 Trent XWB) by linking **Issues $\rightarrow$ Positions $\rightarrow$ Pro/Con Arguments** directly to CAD screenshots and reports.
- **Git-Native Engineering ADRs + Digital Thread:** Every clarifying exchange and Pugh Matrix choice automatically appends a concise Markdown **Architecture/Design Decision Record (ADR)** linking:
  - `REQ-ID` (EARS / SysML v2 requirement) $\rightarrow$ `IBIS Rationale` (why 6061-T6 + M6 SHCS was chosen over 3D-printed PETG + M4) $\rightarrow$ `Z3/SymPy Calculation Receipt` $\rightarrow$ `CAD Parameter Name` $\rightarrow$ `pytest / CADCLAW assertion`.

### 5.3 Unit-Tested Parametric Parts (`pytest` + OCCT + `CADCLAW`)

Every generated part or assembly ships with a paired `test_<part>.py` and `cadclaw.yaml` so parameter edits (by either the AI or the student) cannot silently break clearances or topology:

```python
import pytest
from build123d import Box, BuildPart, BuildSketch, Circle, Cylinder, Location, Mode, Plane, extrude
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape


def make_bracket_and_pin(pin_x_offset: float = 35.0):
    with BuildPart() as bp:
        Box(40, 40, 10)
        with BuildSketch(Plane.XY):
            Circle(radius=5.0)
        extrude(amount=10, mode=Mode.SUBTRACT)
    pin = Cylinder(radius=4.8, height=30).moved(Location((pin_x_offset, 0, 0)))
    return bp.part, pin


def test_topological_validity_and_clearance():
    bracket, pin = make_bracket_and_pin(pin_x_offset=35.0)

    # 1. Exact OCCT B-Rep topological validity
    assert BRepCheck_Analyzer(bracket.wrapped).IsValid(), "Invalid bracket B-Rep topology"
    assert BRepCheck_Analyzer(pin.wrapped).IsValid(), "Invalid pin B-Rep topology"

    # 2. Exact minimum clearance between separate solids (0.0 means touching/interfering)
    dist = BRepExtrema_DistShapeShape(bracket.wrapped, pin.wrapped)
    dist.Perform()
    assert dist.IsDone()
    assert dist.Value() >= 0.2, f"Insufficient clearance: {dist.Value():.3f} mm"
```

Combine per-part `pytest` checks with **CADCLAW** (`cadclaw.yaml` + GitHub Actions / MCP tool) for multi-part STEP assemblies to enforce zero hidden interference, adjacency tolerances, and BOM parity automatically.

---

## 6. Recommended Blueprint & Critical License Boundaries

### 6.1 Concrete End-to-End Stack for a 4th-Year MechE Builder

1. **Orchestrator:** **LangGraph** (MIT) or **Google ADK** (Apache-2.0) running a 5-stage stateful graph (`Elicit → Formalize IR → Solve & Size → Build CAD → Verify & Repair`).
2. **Primary Intelligence + Caching:** **Gemini API** (Cached DFM/ISO rulebooks + Structured Outputs for `DesignIntentIR` + Multimodal PDF/render inspection) + **`gemini-embedding-2`** (8,192-token multimodal MRL vectors) for drawings/docs.
3. **Digital Thread & Hybrid Knowledge Store:** **SysML v2** via **`PySysML2`** (Apache-2.0) + **`sensmetry/sysand`** (MIT/Apache-2.0) + **DuckDB** (MIT) for exact ISO fastener/bearing/material tables + **`LadybugDB`** (MIT, active fork of archived `kuzudb/kuzu`) or **`DuckPGQ`** (MIT) for Suh FR–DP–PV & DFMEA dependency graphs + **BM25/Dense RRF (`k=60`)** for unstructured handbooks, packaged as lazy-loaded **`SKILL.md`** SOPs and **Tool-Search MCP** servers.
4. **Symbolic Core:** **`Pint`** (BSD-3) + **`SymPy`** (BSD-3) + **`Z3`** (MIT) + **`OR-Tools CP-SAT`** (Apache-2.0).
5. **CAD, Generative Opt & Verification:** **`build123d`** / **`CadQuery`** (Apache-2.0) + **`PyTopo3D`** / **`dl4to4ocp`** (MIT, reconstructed to parametric B-Rep, never dead STL) + **`OCP.BRepCheck` / `BRepExtrema`** + **`CADCLAW`** (MIT) + **`OpenEvolve`** (Apache-2.0) for Pareto mass/stiffness exploration.
6. **HITL UX:** **VS Code + `OCP CAD Viewer`** (Apache-2.0, `lastPick` TNP-safe selector bridge) for rapid code-CAD prototyping, and **`xCAD.NET` (MIT) + WPF `WebView2` React Task Pane** for native SolidWorks integration.
7. **Local / Private Path (Optional Upgrade):** **Qwen3-Coder + Qwen3-VL** (Apache-2.0) via **SGLang** + **XGrammar** (Apache-2.0) constrained decoding, optionally post-trained with **GRPO** via **`TRL` / `verl`** using parallel headless `CadQuery` + OCCT + `CADCLAW` verifiable rewards (distilled/transpiled to `xCAD.NET` only at inference time).

### 6.2 License Hygiene Quick-Check (Avoid Surprise Copyleft)

| License | Components | Commercial / SolidWorks Add-In Implication |
| :--- | :--- | :--- |
| **Permissive (MIT / Apache-2.0 / BSD-3)** | Google ADK, LangGraph, PydanticAI, Z3, OR-Tools, SymPy, Pint, CadQuery, build123d, xCAD.NET, CADCLAW, LadybugDB (`kuzudb/kuzu` archived Oct 2025), DuckDB, DuckPGQ, PySysML2, `sensmetry/sysand` (MIT/Apache-2.0), PyTopo3D, dl4to4ocp, OpenEvolve, Qwen3-Coder/VL, DeepSeek-R1 (MIT), XGrammar, TRL, verl | Safe to embed directly in open-source or commercial/closed SolidWorks add-ins (with standard copyright/notice attribution). |
| **Weak Copyleft (LGPL-2.1 / LGPL-3.0 / EPL-2.0)** | OpenCASCADE (OCCT + OCCT exception), `OpenCascade.js` (Wasm), Eclipse SysON (`EPL-2.0`), OMG `SysML-v2-API-Python-Client` (**LGPL-3.0**) | Safe as dynamically linked libraries / external REST services / Wasm modules provided end-users can replace the LGPL library; check EPL-2.0 derivative file rules if modifying SysON directly. |
| **Strong Copyleft (GPL-3.0) / Source-Available / Proprietary** | **`python-solvespace` (`slvs`, GPL-3.0)**; **`FalkorDB` (`SSPLv1`)**; **Sensmetry SysIDE newer editions (Proprietary)**; **BrepCoder paper (CC BY-NC-ND 4.0)** | **Never link `python-solvespace` in-process** inside a non-GPL SolidWorks add-in—run it strictly out-of-process behind an IPC/MCP boundary or replace with Z3 + SciPy. Avoid SSPLv1 in hosted SaaS unless compliant; verify model/code repo licenses separately from arXiv paper licenses. |

---

## 7. Wave-3 Addendum: Student Hybrid Cloud/Local Stack, WebCAD Audit UI, Liability Provenance & BOM Trade-Offs

### 7.1 Practical Student Budget & Hybrid Cloud/Local Deployment

A 4th-year MechE student does not need an H100 cluster to run a senior-engineer CAD copilot. By splitting **deterministic geometric analysis**, **local quantized inference**, and **cached cloud reasoning** cleanly, total API spend stays near **$0–$5/month** while keeping proprietary lab/FSAE geometry local.

#### A. Google Gemini API Billing, Quotas & Privacy Boundaries ([ai.google.dev/gemini-api/docs/pricing](https://ai.google.dev/gemini-api/docs/pricing))
| Dimension | Gemini API **Free Tier** | Gemini API **Paid Tier (Pay-As-You-Go)** | Student Engineering Implication |
| :--- | :--- | :--- | :--- |
| **Token Cost & Card** | **$0**; no credit card required via Google AI Studio. | Pay-per-million tokens; strict Cloud Billing budget alerts supported. | **Critical $300 GCP Trial Trap:** Standalone Google AI Studio Gemini API keys **do not** draw from the 90-day $300 Google Cloud Free Trial credit—and newer Google Cloud terms exclude Gemini/Vertex AI platform usage from standard $300 trial credits. Never attach billing expecting trial credits to cover AI Studio calls. |
| **Model Access & Rate Limits** | Flash models free under project quotas (~**5–15 RPM**, **20–1,500 RPD** depending on model); Pro/frontier models typically paid-only. | Full Flash + Pro access; much higher RPM/RPD. | Use Free Tier only for interactive single-part prototyping and public handbook queries; upgrade to Paid Tier before running multi-agent `OpenEvolve` loops. |
| **Caching & Batch Discounts** | Explicit Context Caching and Batch API are **unavailable** on the Free Tier (implicit caching triggers automatically when eligible). | **Explicit Context Caching** (~**90% read discount** on cached tokens for Gemini 2.5/3 + nominal hourly storage fee) + **Batch API** (**50% discount** for async sweeps). | On Paid Tier, explicitly cache static DFM manuals, ISO fastener tables, and `build123d` API docs ($\ge 2,048$ / $4,096$ tokens) so 10-turn repair loops cost pennies. |
| **Data Privacy** | **Prompts/uploads may be used by Google to improve products.** | **Prompts/outputs are NOT used to improve Google products.** | **Hard Rule:** Never send NDA/ITAR/competition-secret STEP renders or SolidWorks files to the Free Tier—route confidential CAD to local RTX models or Paid Tier only. |

#### B. Local RTX Workstation Sizing (`Ollama` / `vLLM` / `SGLang`, `Q4_K_M` Quantization) + Rust/OCCT Helpers
Pair a local consumer NVIDIA GPU with ultra-fast CPU deterministic tools (**[pzfreo/quiddity](https://github.com/pzfreo/quiddity)**, **Apache-2.0**, Rust STEP feature recognizer running in **~73–96 ms** and **~33 MB RSS**; **`build123d`** + **`OCP`** + **`CADCLAW`**, **MIT**):

| Model Size (`Q4_K_M`) | Weights VRAM | Total VRAM (4K–8K ctx) | Total VRAM (32K–128K ctx) | Target Student GPU & Tuning Notes |
| :--- | :--- | :--- | :--- | :--- |
| **7B / 8B** (`Qwen2.5-Coder-7B`, `Qwen3-8B`, `Qwen3-VL-8B`, `DeepSeek-R1-Distill-Qwen-7B`) | ~4.7 GB | **6.0 – 7.5 GB** | **10.0 – 14.0 GB** | **RTX 3060 (12 GB) / RTX 4060 (8–12 GB):** Runs comfortably with room for local multi-view VL critique and `XGrammar` CFG decoding. |
| **14B** (`Qwen2.5-Coder-14B`, `Qwen3-14B`, `DeepSeek-R1-Distill-Qwen-14B`) | ~8.4 GB | **10.5 – 12.0 GB** | **16.0 – 22.0 GB** | **RTX 3060 12 GB (tight: cap ctx to 4K–8K)** / **RTX 4070 Ti Super / 4080 (16 GB):** Best mid-tier single-GPU sweet spot for `CadQuery` script generation. |
| **27B / 32B** (`Qwen2.5-Coder-32B`, `Qwen3-32B`, `IndustryForge-27B`) | ~20.2 GB | **22.5 – 24.0 GB** | Exceeds 24 GB | **RTX 3090 / RTX 4090 (24 GB):** Premier local coding workstation. In `vLLM`, set `--max-model-len 8192` (or enable FP8 KV cache) so `vLLM`'s 90% pre-allocation doesn't OOM at startup. |

#### C. Optimal 3-Tier Hybrid Routing Policy
1. **Local Deterministic Tier ($0, <100 ms):** `quiddity` extracts STEP holes/pockets/slots; `Pint`/`SymPy`/`Z3`/`OR-Tools` solve sizing; `BRepCheck_Analyzer` + `CADCLAW` audit geometry—zero LLM tokens spent on math or topological inspection.
2. **Local GPU Tier ($0 marginal cost, 100% private):** `Ollama`/`vLLM` running `Qwen-Coder-14B/32B` + `XGrammar` handles iterative `CadQuery` syntax repair, private STEP naming/refactoring, and local `Qwen3-VL-8B` privacy-sensitive render checks.
3. **Cloud Gemini Escalation Tier (Cached Flash $\rightarrow$ Pro):** **Gemini Flash** (with cached engineering rulebooks) handles complex Tier-1 proactive elicitation, 200-page PDF datasheet/rulebook extraction, and multi-view semantic inspection; escalate to **Gemini Pro** only when a repair loop fails twice or Z3 reports coupled requirement conflicts.

---

### 7.2 Interactive Red/Yellow/Green WebCAD Audit UX & Engineering Liability Provenance

Instead of dumping a wall of markdown warnings, both the **Browser WebCAD Inspector** (**React Three Fiber `@react-three/fiber` + `@react-three/drei` `<Html>` / Three.js `CSS2DRenderer` + `OpenCascade.js`/`Replicad`**) and the **SolidWorks `WebView2` Task Pane** (**`xCAD.NET` MIT**) should implement a **Severity-Coded 3D Audit Inspector**:

```
┌───────────────────────────────────────────────────────────────────────────┐
│  3D B-Rep Viewport (R3F / OpenCascade.js / SolidWorks WebView2 Sync)      │
│                                                                           │
│   [GREEN faces] Verified by Z3 + BRepCheck + CADCLAW                      │
│   [YELLOW faces] Warning: H7/g6 fit invalidated by +25 um Type III hardcoat│
│   [RED faces]   Critical: 0.35 mm wall < 1.0 mm CNC min; pin clash -0.4mm │
│                                                                           │
│       ╭─────────────────────────────────────────────────────────────╮     │
│       │ <Html position={faceCentroid}>  [CRITICAL #A-04]            │     │
│       │  Missing M6 SHCS on NEMA-23 flange (ISO 273 clearance pass) │     │
│       │  Proof: shear = 1.8 kN > 1x M4 bolt limit (SF = 0.82)       │     │
│       │  [ Apply Automated Fix ]   [ Override w/ Rationale (ADR) ]  │     │
│       ╰─────────────────────────────────────────────────────────────╯     │
└───────────────────────────────────────────────────────────────────────────┘
```

#### A. B-Rep Face Severity Highlighting & Pinned 3D Callouts
1. **Tessellation Index Map:** During `BRepMesh_IncrementalMesh` conversion in `OpenCascade.js` (or server-side OCCT $\rightarrow$ glTF/JSON), record a `triangleIndex -> TopoDS_Face_ID` lookup table inside Three.js `BufferGeometry` attributes/material groups, and compute exact face centroids `[x, y, z]` + outward normals.
2. **Dynamic Severity Material Groups:** Color triangle groups by audit verdict—**Red (`#ef4444`)** for hard `DEMAND`/DFM/clash failures, **Yellow (`#eab308`)** for `WISH`/process-capability/tolerance warnings, and **Green (`#22c55e`)** for verified features—plus boundary edge glowing wireframes for crisp visibility.
3. **Pinned `<Html>` / `CSS2DRenderer` Callouts & Action Hooks:** Anchor interactive HTML badges via Drei `<Html position={centroid} center>` directly to the offending face centroid. Clicking a badge focuses the camera and surfaces two explicit HITL controls:
   - **`Apply Automated Fix`:** Executes the deterministic `build123d` / SolidWorks `xCAD.NET` patch (e.g., inserting M6 `bd_warehouse` SHCS + increasing flange boss thickness), re-runs `BRepCheck_Analyzer` + `CADCLAW`, and flips the face Green on pass.
   - **`Override with Rationale`:** Opens a mandatory **IBIS/ADR justification modal** (e.g., *"Prototype only — non-structural 3D print test fit"*), logging the human sign-off before downgrading the blocker.

#### B. Engineering Liability, Provenance & PE-Review Gating
Automated CAD tools sit squarely under strict professional ethics and emerging AI regulations:
- **NSPE "Responsible Charge" & ASME AI Rules:** Under National Society of Professional Engineers (NSPE) Board of Ethical Review standards, a Professional Engineer (PE) may use AI computational tools, **but blindly signing off on unverified AI outputs violates professional ethics and "responsible charge."** ASME likewise prohibits unverified AI authorship without transparent provenance.
- **EU AI Act Compliance Baseline (High-Risk Industrial/Safety Systems):**
  - **Article 12 (Record-Keeping):** Requires automatic, tamper-evident lifecycle event logging.
  - **Article 14 (Human Oversight):** Mandates UI mechanisms enabling humans to interpret, verify, and override AI decisions before execution.
  - **Article 26 (Deployer Log Retention):** Requires retaining automated audit logs (typically at least **6 months**) for traceability.
- **Mandatory "Calculation Receipt" & PE Gate in UX:** Every exported STEP/SolidWorks release package MUST bundle a deterministic JSON **Calculation & Provenance Receipt** containing:
  - Input `DesignIntentIR` hash + EARS/SysML v2 requirement IDs (`[ASSUMED]` vs `[USER_CONFIRMED]` flags)
  - Model/prompt provenance (model ID, hash, skill versions) + deterministic `Pint`/`SymPy`/`Z3`/`CADCLAW` verification outputs + STEP file SHA-256
  - Explicit **Human-in-the-Loop Override Log** (who overrode which warning, timestamp, ADR rationale)
  - **Hard Non-Certification Banner:** Display an un-dismissible engineering liability disclaimer (*"AI-assisted preliminary synthesis — requires independent FEA/DFM verification and licensed PE sign-off before structural, pressure-vessel, medical, or life-safety fabrication"*) and block "Release/Export for Manufacturing" toggles while unresolved **Red** critical checks exist without an explicit signed human override.

---

### 7.3 Closed-Loop Should-Cost, BOM Deduplication & Pareto Trade-Off Cards

Connecting parametric B-Rep geometry directly to supply-chain APIs and machining Cost Estimating Relationships (CERs) lets the agent optimize **real manufacturability and wallet cost**, not just aesthetic shapes:

#### A. Code-Driven BOM Deduplication & Legal COTS Availability APIs
1. **Programmatic BOM Flattening & Deduplication:**
   - **[partcad/partcad](https://github.com/partcad/partcad)** (**Apache-2.0**) + **[gumyr/bd_warehouse](https://github.com/gumyr/bd_warehouse)** (**Apache-2.0**) treat mechanical parts and assemblies like versioned software packages. Rather than counting nested assembly instances separately, BOM generators flatten the assembly graph and aggregate line items by **canonical content hash** (`part_spec_hash + material + finish + revision`).
   - **Duplicate Custom Part Detection:** Run **`pzfreo/quiddity`** (or `Analysis Situs` AAG signatures) across all custom `.step` parts in a workspace to flag near-duplicates (`Bracket_v1.step` vs `Bracket_copy.step` sharing identical hole patterns and bounding dimensions), prompting consolidation before quoting.
2. **Legal COTS Pricing & Stock APIs (Zero Scraping & Ephemeral Cache Hygiene):**
   - Because distributors like McMaster-Carr prohibit scraping/AI ingestion via ToS, wire electromechanical and COTS hardware lookups to **official developer APIs** using strict **ephemeral SQLite/DuckDB response caching (`<= 24h` metadata TTL)**—explicitly honoring **Nexar API Terms §1.2.vi** (which strictly ban caching API data >24 hours or self-hosting datasheets/images) and **DigiKey API policies** (which prohibit bulk catalog mirroring), while respecting rate limits and Minimum Order Quantities [MOQs] / Cut Tape vs. Full Reel price breaks:
     - **Nexar API (formerly Octopart):** Unified GraphQL (`https://api.nexar.com/v1/graphql`) querying multi-distributor stock, lifecycle/RoHS status, and quantity breaks across DigiKey, Mouser, Arrow, and Farnell in one call.
     - **DigiKey Developer API (OAuth 2.0 REST)** & **Mouser Search API (API key REST)**.
   - **Verified Open-Source Python & MCP Integrations:**
     - **[JPMarhefka/Partuno](https://github.com/JPMarhefka/Partuno)** (**Apache-2.0**): Ready-made **MCP server** (Python/FastAPI) querying official DigiKey and Mouser APIs for agentic BOM checks.
     - **[eez-open/bom_checker](https://github.com/eez-open/bom_checker)** (**MIT**): Explicitly respects supplier ToS limits while unifying multi-distributor KiCad/BOM pricing.
     - **[ctylerallen/BOM_Analyzer](https://github.com/ctylerallen/BOM_Analyzer)** (**MIT**): Multi-factor BOM cost, tariff, and lead-time analyzer across DigiKey, Mouser, and Nexar.

#### B. Parametric Should-Cost CERs & Interactive Pareto Trade-Off Cards
During `Tree-of-Thoughts` or `OpenEvolve` candidate exploration, compute lightweight **Should-Cost Estimates** directly from B-Rep feature extraction (`quiddity` + OCCT properties):

$$\text{UnitCost}_{\text{CNC}} \approx C_{\text{stock}}(V_{\text{bbox}}, \rho, \text{alloy}) + R_{\text{machine}} \left( \frac{V_{\text{bbox}} - V_{\text{part}}}{\text{MRR}_{\text{eff}}} + N_{\text{setups}} \cdot t_{\text{setup}} \right) \cdot M_{\text{tol}} \cdot M_{\text{qty}}$$

- **Material Removal Rate (`MRR_eff`):** Computed from bounding-box billet volume minus part B-Rep volume (`V_bbox - V_part`), penalized for deep-pocket L/D tool chatter.
- **Setup Count (`N_setups`):** Estimated by clustering normal directions of `quiddity`-extracted holes/pockets/planar faces via Gauss-map orientation analysis (1 orientation = 3-axis 1-setup; 6 orthogonal faces = multi-setup fixture penalty).
- **Tolerance Multiplier (`M_tol`):** Escalates non-linearly whenever `DesignIntentIR` or PMI attaches tight ISO `IT6`/`H7` fits, low `Ra`, or post-anodize grinding.

Present the surviving `Z3`-feasible, `CADCLAW`-passing designs to the student as **Interactive Pareto Trade-Off Cards** inside the UI (illustrative example mockup below)—making engineering trade-offs transparent in one glance:

| Candidate Concept | Mass | Est. Unit Cost (Qty 10) | CNC Setups | Min Safety Factor | Key Trade-Off Summary |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **A: 2-Axis Bent 5052 Sheet Metal + PEMs** | 142 g | **$9.40** | 1 laser + 2 bends | 2.15 | Lowest cost; requires $\ge 2.5t + R$ bend-zone clearance. |
| **B: 3-Axis 6061-T6 Pocketed Bracket (1-Setup)** | 118 g | **$24.80** | **1 setup** | 2.80 | Zero re-fixturing; `R3.2 mm` internal pocket corners for 6 mm endmill. |
| **C: `OpenEvolve` Lightweight 5-Axis / SLS PA12** | **64 g** | $41.50 (SLS) | N/A (Additive) | 2.05 | 55% lighter; fails `IT7` bore without brass press-fit bushing insert. |
