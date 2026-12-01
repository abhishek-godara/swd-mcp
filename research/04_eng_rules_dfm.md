# Engineering Knowledge Representation, KBE, Standards, Rulebooks, Tolerances/Fits, and DFM/DFA Engines

**Prepared by:** `@eng-rules`  
**Target Output:** `C:\Users\Abhishek\.gemini\antigravity\brain\0c6da8bb-793b-48e7-9c37-6960f70465a7\scratch\research\04_eng_rules_dfm.md`  
**Mission Context:** Building a senior-engineer-level AI system for SolidWorks / Mechanical CAD (for a 4th-year MechE student with Google APIs, open-source models, and agent tools) that:
1. Asks clarifying engineering questions **before** modeling.
2. Uses real engineering judgment, rulebooks, tolerances, and manufacturing constraints.
3. Audits and fixes flawed ("trash") 3D CAD models and assemblies.

---

## Executive Summary & Top Unexpected Discoveries

A purely LLM-driven or RAG-driven CAD assistant fails at senior engineering work because **engineering rules are split across two irreconcilable regimes**:
1. **Discrete, semantic, relational, and regulatory rules** (e.g., *"Every aluminum tapped hole for a steel screw requires $\ge 1.5\text{--}2\times D$ engagement or a Helicoil, galvanic isolation, and an ISO 273 clearance hole in the mating plate"*).
2. **Continuous 3D geometric & physical constraints** (e.g., *"Can a 3-axis end mill reach this pocket corner without tool-holder collision, and is the local wall thickness $< 0.8\text{ mm}$?"*).

Pure LLMs hallucinate spatial checks and drop units; pure RAG mixes up tabular rows and cannot execute closed-world constraint checks; pure ontology reasoners (OWL) are terrible at 3D raycasting and floating-point geometry.

### Top Unexpected Breadcrumbs Uncovered
1. **`CADCLAW` (`sunnyday-technologies/CADCLAW`, MIT License)** — An open-source *"pytest for mechanical design"* toolkit + **Model Context Protocol (MCP) server** that validates STEP AP242 assemblies against `cadclaw.yaml` rule gates (interference, adjacency, floating parts, BOM-vs-CAD checks, semantic PMI presence, tolerance-stacking) and includes an "honesty toolchain" (`doctor`, `publish-audit`, `claim-audit`).
2. **`Analysis Situs` (`gitlab.com/ssv/AnalysisSitus`, BSD 3-Clause)** — An OpenCASCADE-based open-source SDK implementing **Attributed Adjacency Graphs (AAG)** for CNC feature recognition, sheet metal body/bend/thickness recognition, and both ray-based and maximum-inscribed-sphere (medial axis) wall-thickness analysis.
3. **NIST `STP2OWL` (`usnistgov/STP2OWL`) + NIST AP242/QIF Reference Knowledge Graphs (`doi:10.18434/M32146`) + `xsdata` QIF Bindings** — Instead of building brittle regex parsers for tolerances, STEP AP242 semantic PMI can be extracted via `pythonocc-core` (`STEPCAFControl_Reader` + `SetGDTMode(True)` + `XCAFDoc_DimTolTool`), QIF XML metrology schemas can be auto-compiled to Python classes via `xsdata` (MIT), and STEP files can be lifted into OWL/RDF for closed-world **SHACL (`pySHACL`)** validation using **QUDT** units (CC BY 4.0) and **IOF** (Industrial Ontologies Foundry) manufacturing ontologies.
4. **`zen-engine` (GoRules, MIT) & `z3-solver` (MIT) vs Legacy RETE (`clipspy`, `experta`)** — Rust-backed JSON Decision Models (`pip install zen-engine`) bypass the Python GIL, hot-reload declarative rule tables from JSON without code deploys, and pair cleanly with `Z3` SMT constraint solving and `Pint` unit safety.
5. **Recent 2026 Academic Bridges**:
   - **Multi-Agent Intent-Preserving DFM Redesign (`arXiv:2609.05559`)**: Uses a multimodal **DFM Reviewer** + incremental **CAD Modifier** (CadQuery) rather than one-shot generation.
   - **Hemispherical Ray-Casting for CNC Machinability (`arXiv:2609.05467`)**: Directly classifies 3-axis vs 3+2 / 5-axis milling accessibility via hemispherical raycasting.
6. **SendCutSend SolidWorks & Fusion Gauge Tables + Pre-Tuned K-Factors** — Legally free, production-calibrated CAD sheet metal bend tables and interactive min/max limits (`sendcutsend.com/bending-calculator/`).
7. **Landmark Copyright Boundary (*ASTM v. Public.Resource.Org*, D.C. Cir.) + Public Government/MIT Goldmines** — While ISO/ASME/DIN/*Machinery's Handbook*/DFMA time tables are strictly copyrighted, **NASA-STD-5020 / 5017 / 5001** (`standards.nasa.gov`), **NASA-RP-1228 Fastener Design Manual** (`ntrs.nasa.gov/citations/19900009424`), **MIL-HDBK-5** (`quicksearch.dla.mil`), and Prof. Alexander Slocum's **MIT *FUNdaMENTALS of Design*** (`pergatory.mit.edu/resources/FUNdaMENTALS.html`) are legally free public engineering references.

---

## 1. Legality, Copyright, Licensing & Clean-Room Knowledge Sourcing

**Hard Rule:** Never bypass paywalls, DRM, or CAPTCHAs; never download, host, or ingest pirated ISO/ASME/DIN PDFs or copyrighted handbooks (e.g., *Machinery's Handbook*, *MMPDS*, Boothroyd-Dewhurst DFMA software time-standard tables). Below is the verified legal taxonomy for building an engineering knowledge base.

### 1.1 Proprietary Standards vs. "Incorporated by Reference" (IBR) Law

| Source Category | Copyright / Access Status | Legal Implications for an AI System |
| :--- | :--- | :--- |
| **ISO / ASME / DIN / VDI Standards** (e.g., ISO 286, ASME Y14.5, ISO 281, ISO 6336, VDI 2230, DIN 509/76/471) | **Strictly Copyrighted** by respective SDOs (ISO, ASME, DIN, VDI). | Do **not** embed or redistribute verbatim standards text or copied commercial PDF tables. **Clean-room permissible path:** Implement the underlying published mathematical physics and engineering formulas (e.g., ISO 286-1 tolerance unit $i = 0.45\sqrt[3]{D}+0.001D$, ISO 281 $L_{10}=(C/P)^p$, involute gear equations) and open-source clean-room implementations, or query user-licensed files locally. |
| ***ASTM v. Public.Resource.Org* (D.C. Cir.) & U.S. IBR Standards** | Landmark U.S. appellate ruling: non-commercial posting of private standards **formally Incorporated by Reference (IBR)** into binding U.S. law (e.g., OSHA/EPA/DOT CFR) was held to be **fair use**; posting *non-IBR* standards remains infringement. | Explains why certain regulatory standards are accessible in public-interest archives, while general mechanical CAD design standards (not incorporated into law) remain fully protected. Do **not** assume all standards are fair use; verify IBR status and non-commercial scope. |
| **ANSI IBR Portal** (`https://ibr.ansi.org`) | Free **read-only** online access via FileOpen DRM plug-in; strict EULA. | **Prohibited:** Downloading, saving, printing, copying text, or automated ingestion. Suitable only for human engineer verification of regulatory compliance. |
| **Commercial Handbooks & Software DBs** (*Machinery's Handbook*, *MMPDS*, Boothroyd-Dewhurst DFMA®) | **Copyrighted & Trademarked** commercial works. | Methodologies taught in open academic literature (e.g., BDI's 3-question minimum part-count rule and $E_{\text{dfa}}$ formula) can be used conceptually, but BDI's empirical time databases and *Machinery's Handbook* text/tables must **never** be copied. |

### 1.2 Legal Public-Domain & Open Engineering Repositories

| Resource | Exact Verified URL | Content & Mechanical Engineering Value | Legal / Licensing Status |
| :--- | :--- | :--- | :--- |
| **NASA Technical Standards System (NTSS)** | https://standards.nasa.gov | Series 5000 (Structures/Mechanical) & 6000 (Materials/Processes): `NASA-STD-5020` (Threaded Fastening Systems), `NASA-STD-5017` (Mechanisms), `NASA-STD-5001` (Structural Factors of Safety), `NASA-HDBK-5010` (Fracture Control). | Official U.S. Government public portal; standards/handbooks freely downloadable. |
| **NASA Technical Reports Server (NTRS)** | https://ntrs.nasa.gov | `NASA-RP-1228` (*Fastener Design Manual* by Richard T. Barrett: https://ntrs.nasa.gov/citations/19900009424) and NASA SP-8000 design criteria monographs. | U.S. Government Scientific & Technical Information (STI), publicly accessible. |
| **DoD ASSIST QuickSearch** | `quicksearch.dla.mil` | Public-facing U.S. DoD specs & handbooks, including historical **`MIL-HDBK-5`** (*Metallic Materials and Elements for Aerospace Vehicle Structures*, canceled 2006 in favor of commercial MMPDS) and `FED-STD-H28`. | U.S. Government works in the public domain in the U.S.; free download without registration. |
| **MIT PERG — *FUNdaMENTALS of Design*** | http://pergatory.mit.edu/resources/FUNdaMENTALS.html and http://pergatory.mit.edu/fun/ | Prof. Alexander H. Slocum's complete textbook PDFs + companion Excel design spreadsheets (deterministic design, precision machine elements, bearings, linkages, power transmission, structures). | Openly published by MIT Precision Engineering Research Group for educational/engineering use. |
| **NIST MBE / STEP / Knowledge Graph Data** | https://www.nist.gov/services-resources/software/step-file-analyzer<br>https://github.com/usnistgov/Engineering-Design-Model-Repository<br>https://doi.org/10.18434/M32146 | STEP File Analyzer & Viewer (`usnistgov/SFA`), NIST Engineering Design Model Repository, Reference STEP AP242 + QIF Knowledge Graphs (`qif-ontology-dataset-V2.zip`). | U.S. Federal Government (NIST) public software & datasets. |
| **MBx Interoperability Forum (CAx-IF)** | https://www.mbx-if.org | Native CAD + STEP AP242 semantic PMI / GD&T interoperability test cases. | Publicly accessible interoperability test suites. |

### 1.3 Vendor Catalogs, Reference Sites & Terms-of-Service Audit

| Vendor / Platform | Public API? | Scraping / Bulk Download Legality | Permitted Use & AI Training Restrictions |
| :--- | :--- | :--- | :--- |
| **McMaster-Carr** | **No public developer API** (bespoke enterprise/NDA integration only). | **Strictly prohibited.** Aggressive anti-bot defenses (Cloudflare, behavioral tracking); automated Playwright/Selenium scraping triggers IP blocks and breaches T&Cs. | CAD downloads intended solely for specifying/buying McMaster parts in user designs; bulk harvesting into a local mirror or LLM library breaches contract/copyright. |
| **Misumi** | Proprietary e-commerce configurator; no open bulk scraping API. | **Prohibited** without approval; anti-bot protected. | Public technical libraries (`misumi-ec.com`) teach fits/bearing/shaft sizing; individual CAD downloads permitted for evaluating/incorporating Misumi components. |
| **TraceParts & CADENAS (PARTcommunity / 3Dfindit)** | **Yes** — Commercial REST APIs, developer portals, and SolidWorks plugins. | **Prohibited outside sanctioned APIs**; strict Fair Use quotas (e.g., CADENAS daily download ticket limits). | **Explicit AI/ML ban:** CADENAS T&Cs impose strict contractual prohibitions against using downloaded CAD data or APIs to **train generative AI / neural networks** or mirror catalogs without a dedicated commercial rider. |
| **3DContentCentral** | Web portal (`https://www.3dcontentcentral.com/terms-of-use.aspx`). | **Prohibited.** Automated mass downloading / scraping to replicate libraries violates T&Cs. | Individual user-by-user downloads for internal engineering design/prototyping only. |
| **Protolabs / Xometry / Hubs / SendCutSend** | Web calculators, downloadable gauge tables, public DFM design guides. | Use public guidelines as design-rule inspiration/citations; do not scrape/republish verbatim copyrighted marketing copy. | SendCutSend explicitly provides downloadable SolidWorks/Fusion gauge tables for customer DFM compliance (`sendcutsend.com/bending-calculator/`). |
| **SKF / NSK / Timken / KHK Gears** | Web portals & static PDF catalogs (`nsk.com/services/catalogs.html`, `engineering.timken.com`, `khkgears.net`). | Standard public technical documentation for engineer reference; do not bulk-republish catalogs. | Underlying ISO 281 equations, KHK involute geometry math, and fit rules are safe to implement mathematically in Python calculators. |
| **MatWeb / MakeItFrom / Engineering ToolBox** | MakeItFrom requires commercial/developer data licensing; Engineering ToolBox is web-only (`engineeringtoolbox.com`). | **Automated scraping / bulk harvesting prohibited** under T&Cs/copyright. | Engineering ToolBox explicitly disclaims all warranty/liability ("as is"). Never ingest scraped MatWeb/MakeItFrom tables into redistributed datasets. |

---

## 2. Knowledge-Based Engineering (KBE), Ontologies, Design Rationale & Rule Engines

### 2.1 KBE Methodologies & Design Rationale

1. **CommonKADS:** The foundational European methodology for knowledge-based systems, introducing the **knowledge-level principle**—separating conceptual domain knowledge (tasks, inferences, domain schemas) from software implementation details.
2. **MOKA (Methodology and software tools Oriented to Knowledge-based engineering Applications):** Built directly on CommonKADS for mechanical/aerospace CAD automation.
   - **6-Phase Lifecycle:** *Identify $\to$ Justify $\to$ Capture $\to$ Formalize $\to$ Package $\to$ Activate*.
   - **ICARE Forms (Knowledge Capture Schema):** Directly adaptable as our AI agent's **YAML/JSON Rule Schema** and **Pre-Modeling Clarification Slot Schema**:
     - **I**llustration: Sketches, CAD references, cross-section diagrams.
     - **C**onstraint: Hard physical/manufacturing limits (e.g., $t_{\text{wall}} \ge 0.8\text{ mm}$).
     - **A**ctivity: Ordered engineering design workflow (e.g., *Determine Load $\to$ Select Bearing Type $\to$ Size Shaft Fit $\to$ Verify Thermal Expansion*).
     - **R**ule: Quantitative equations or decision logic (e.g., $L_{10} = (C/P)^p$).
     - **E**ntity: Product components, features, interfaces, and assembly hierarchy.
3. **KBE Software Implementations:**
   - *Proprietary benchmarks:* **ParaPy** (Python + OpenCASCADE KBE platform) and **Genworks GDL / Gendl** (Lisp-based generative KBE, `https://gitlab.common-lisp.net/gendl/gendl`).
   - *Open-source Python KBE stack:* **`CadQuery/cadquery`** (https://github.com/CadQuery/cadquery), **`gumyr/build123d`** (Apache-2.0, https://github.com/gumyr/build123d/blob/main/LICENSE), and **`FreeCAD/FreeCAD`** (https://github.com/FreeCAD/FreeCAD) let rules, loops, and geometric kernels share a single Python runtime.
4. **Design Rationale Systems (Why *Was* It Modeled Like That?):**
   - **IBIS** (Kunz & Rittel): Structures design deliberation into **Issues** (questions), **Positions** (candidate solutions), and **Arguments** (pros/cons).
   - **DRCS** (Design Rationale Capture System) & **DRed (Design Rationale Editor)**: Developed by **Rob Bracewell** & Ken Wallace at Cambridge EDC and deployed at Rolls-Royce / BAE Systems (https://www.designsociety.org/publication/29326/A+TOOL+FOR+CAPTURING+DESIGN+RATIONALE).
   - **Killer Idea — DRed "Tunnel Links":** DRed connects directed argumentation graphs directly to CAD features, FEA snapshots, and calculation sheets via clickable links. **For our SolidWorks AI:** Every clarifying question answered before modeling should write a structured IBIS/DRed record linking `{Requirement/Issue -> Chosen Parameter -> Engineering Calculation -> SolidWorks Feature ID}`, so later model audits know *why* a wall is $3\text{ mm}$ or *why* an H7/k6 fit was chosen!

### 2.2 Engineering Ontologies & Semantic Standards

| Ontology / Tool | Location & License | Role in Mechanical CAD / DFM System |
| :--- | :--- | :--- |
| **Industrial Ontologies Foundry (IOF)** | https://github.com/iofoundry/ontology <br>Namespace: `https://spec.industrialontologies.org/ontology/` | Built on **Basic Formal Ontology (BFO)**; provides modular OWL ontologies for manufacturing processes, maintenance, production planning, and supply chains. |
| **QUDT** (Quantities, Units, Dimensions & Data Types) | https://github.com/qudt/qudt-public-repo <br>**License:** CC BY 4.0 | Typing every CAD dimension, load, stress, and tolerance (`mm`, `in`, `N`, `MPa`, `deg`) unambiguously across ontologies, rules, and Python calculations. |
| **NIST `STP2OWL`** (modern OntoSTEP) | https://github.com/usnistgov/STP2OWL | C++ translator turning ISO 10303 STEP EXPRESS schemas & Part 21 geometry/assembly/PMI instances into **OWL** knowledge graphs. |
| **MASON** (Manufacturing's Semantics Ontology) | https://sourceforge.net/projects/mason-ontology/ | Classic manufacturing ontology linking geometric product entities, manufacturing operations, and machine-tool resources. |
| **OntoCAPE** | https://www.avt.rwth-aachen.de/ (RWTH Aachen AVT) | Large-scale domain ontology for process/equipment engineering; strong architectural template for system/equipment hierarchies. |
| **NIST AP242 + QIF Knowledge Graphs** | https://doi.org/10.18434/M32146 | Reference knowledge graphs unifying STEP AP242 CAD/GD&T data with QIF dimensional inspection schemas. |

### 2.3 Formal Rule Engines vs. OWL/SHACL vs. RAG/GraphRAG vs. `SKILL.md` Rulebooks

A critical architectural decision is separating **knowledge lookup** from **deterministic rule enforcement** and **3D geometry computation**:

| Paradigm | Engine / Tooling (Verified URL & License) | World Assumption & Logic | Geometry / Math Capability | Best Role in CAD AI |
| :--- | :--- | :--- | :--- | :--- |
| **OWL + Description Logic** | Protégé / OWL reasoners + `STP2OWL` | **Open World Assumption (OWA)** — missing data is *unknown*, not false. | **Very Poor** (bad at floats/spatial geometry). | Inferring implicit class memberships (e.g., *Part uses Alloy $\to$ inherits galvanic/thermal rules*). |
| **SHACL (Shapes Constraint Language)** | **`RDFLib/pySHACL`** (https://github.com/RDFLib/pySHACL, **Apache-2.0**) + **`RDFLib/rdflib`** (https://github.com/RDFLib/rdflib, **BSD-3-Clause**) | **Closed World Assumption (CWA)** — missing property/constraint triggers deterministic violation! | **Moderate** (SPARQL math extensions; best run *after* Python extracts geometry). | Auditing assembly/PMI/metadata graphs (e.g., *"If feature `isThreaded=true`, `threadEngagement` must exist and satisfy $\ge 1.5D$"*). |
| **Production Rule Systems (RETE)** | **`clipspy`** (https://github.com/noxdafox/clipspy, **BSD-3-Clause**, NASA CLIPS CFFI)<br>**`experta`** (https://github.com/nilp0inter/experta, **LGPL-3.0**, slower maintenance)<br>**`durable_rules`** (C/Redis RETE)<br>**`Drools`** (https://github.com/kiegroup/drools, **Apache-2.0**, JVM/DRL) | Closed World, forward/backward chaining over working memory facts. | Moderate for discrete logic; awkward for NumPy/OCCT meshes (Drools also adds JVM bridge friction for Python/COM CAD). | Multi-step diagnostic troubleshooting (e.g., cascading mate/bearing/thermal failure reasoning). |
| **Modern Decision Table / JSON / Python Rule Graphs** | **`zen-engine`** (https://github.com/gorules/zen, **MIT**, Rust core + Python bindings)<br>**`json-logic-py`** (https://github.com/nadirizr/json-logic-py, **MIT**)<br>Typed Python DAGs (`Pydantic`) | Closed World, stateless deterministic decision tables & DAG rule graphs (`zen-engine` bypasses Python GIL). | Good for numeric thresholds/lookup tables; portable JSON (`JDM`). | Hot-reloadable DFM thresholds (CNC/sheet metal/molding/3DP limits by process + material) without touching Python code. |
| **Logic Programming, Datalog & SMT Solvers** | **`janus-swi`** (https://github.com/SWI-Prolog/packages-swipy, **BSD-2-Clause**)<br>**`Soufflé`** Datalog (https://github.com/souffle-lang/souffle, **UPL**, compiles to OpenMP C++)<br>**`z3-solver`** (https://github.com/Z3Prover/z3, **MIT**) | Closed World Prolog/Datalog inference (`janus-swi`, `Soufflé`); formal constraint satisfiability (`z3-solver`). | **Strong** (`Z3` solves coupled inequalities for dimensions, stack-ups, clearance fits; `Soufflé` excels at high-speed assembly graph queries). | Solving coupled design constraints *before* SolidWorks generation & proving no feasible solution exists if user specs conflict! |
| **Policy Engines** | **`open-policy-agent/opa`** / Rego (https://github.com/open-policy-agent/opa, **Apache-2.0**) | Datalog-based declarative JSON policy. | **Poor** for 3D geometry/floating-point math. | Only for API governance / workflow permissions, **not** CAD geometry DFM. |
| **Commercial CAD Rule Benchmarks** | **HCL DFMPro**, **Siemens NX Check-Mate** (Knowledge Fusion `.dfa` + Checker Editor), **aPriori** | Deterministic rules bound to native B-Rep Automatic Feature Recognition (AFR). | **Native B-Rep + cost models.** | Architecture blueprint: *B-Rep Feature Recognizer $\to$ Parameterized Rule Engine $\to$ Pass/Fail + Highlighted Faces*. |
| **RAG / GraphRAG / `SKILL.md`** | Vector DB / Neo4j GraphRAG + hierarchical `SKILL.md` instructions | **Probabilistic / Contextual** (cannot guarantee zero-hallucination hard limits alone). | None natively without tool calls. | Multi-hop retrieval across design guides, selecting *which* clarifying questions to ask, and orchestrating deterministic Python/SHACL/Z3 tools (`arXiv:2609.05559`). |

**Key Verdict:** Never put hard numerical engineering safety checks solely inside RAG chunks or LLM prompts. Use a **Python geometry extraction layer (OCCT / `Analysis Situs` / `trimesh`) $\to$ deterministic rule/constraint layer (`zen-engine` + `Z3` + `Pint` + `pySHACL`) $\to$ LLM / `SKILL.md` / GraphRAG orchestration layer** for clarifying questions, explanation, and intent-preserving CAD repair.

---

## 3. Tolerances, Fits, GD&T, Bearings, Gears & Fasteners (Deterministic Engineering Logic)

### 3.1 ISO 286 Limits & Fits (Clean-Room Analytical Engine vs. Lookup)

Instead of scraping copyrighted tables, an engineering AI can implement the **ISO 286-1 mathematical formulation** directly in Python:

1. **Diameter Step Geometric Mean ($D$):** Nominal diameters $D_{\text{nom}}$ fall into standardized ranges $(D_1, D_2]$ (mm): $(0,3], (3,6], (6,10], (10,18], (18,30], (30,50], (50,80], (80,120], \dots$ (special rules apply for $0\text{--}3\text{ mm}$). Within each step:
   $$D = \sqrt{D_1 \times D_2}$$
2. **Standard Tolerance Unit ($i$, in $\mu\text{m}$ for IT5–IT18):**
   $$i = 0.45 \sqrt[3]{D} + 0.001 D$$
   - Example ($D_{\text{nom}} = 25\text{ mm}$ in step $(18,30]$): $D = \sqrt{18 \times 30} \approx 23.24\text{ mm}$; $i = 0.45(2.853) + 0.0232 \approx 1.307\ \mu\text{m}$.
3. **Tolerance Grade Width ($IT_n = k \cdot i$):**
   - $\text{IT6} = 10i$, $\text{IT7} = 16i$, $\text{IT8} = 25i$, $\text{IT9} = 40i$ (scaling roughly $10\times$ every 5 grades from IT6 upward). For $25\text{ mm}$ IT7: $16 \times 1.307 \approx 20.9\ \mu\text{m}$ ($\approx 0.021\text{ mm}$).
4. **Fundamental Deviations:** Letters (`A–ZC` holes, `a–zc` shafts) position the tolerance band relative to the zero line via empirical formulas in $D$ and $i$ (e.g., sliding shaft `g` has upper deviation $\text{es} \approx -2.5 D^{0.34}\ \mu\text{m}$) plus standardized step curves.
5. **ANSI B4.1 (Inch Fits):** Classifies fits as Running/Sliding (`RC`), Locational Clearance (`LC`), Locational Transition (`LT`), Locational Interference (`LN`), and Force/Shrink (`FN`). *Ecosystem gap:* Open PyPI packages almost exclusively implement **ISO 286**; ANSI B4.1 requires encoding clean-room preferred fit mappings or lookup tables derived from public government/engineering specs.

**Open-Source Python Libraries:**
- **`isofits`** (`pip install isofits`, https://pypi.org/project/isofits/, **MIT**): Functions `isotol('hole', '10', 'H7', 'both')`, `isofit(10, 'H7', 'h6')` returning `(mmc, lmc)`, and `isoreport()`.
- **`gradecard-core`** (https://github.com/zhong-1212/gradecard-core, *license not specified in repo metadata — verify before commercial reuse*): Zero-dependency pure Python ISO 286 fits up to $3150\text{ mm}$ plus shaft/beam and material checks.

### 3.2 ASME Y14.5 & ISO 1101 (GPS) GD&T Semantic Logic

To audit tolerances in SolidWorks / STEP assemblies rather than treating tolerances as decorative text:
1. **Virtual Condition (VC):** Worst-case collective boundary of size at MMC (or LMC) + geometric tolerance:
   - Internal feature (hole) at MMC: $\text{VC} = \text{MMC} - t_{\text{geo}}$
   - External feature (pin/shaft) at MMC: $\text{VC} = \text{MMC} + t_{\text{geo}}$
   - *Senior Check:* Pin mating with hole requires $\text{VC}_{\text{pin}} \le \text{VC}_{\text{hole}}$ for guaranteed 100% worst-case assembly!
2. **Bonus Tolerance & Datum Shift:** Departure from MMC adds 1:1 bonus positional tolerance; an MMC/LMC modifier on a Datum Feature of Size unlocks pattern-level **datum shift** relative to the gage boundary.
3. **3-2-1 Datum Precedence:** Primary (3 points, constrains 3 DOF) $\to$ Secondary (2 points, 2 DOF) $\to$ Tertiary (1 point, 1 DOF). Swapping datum precedence alters orientation axes and changes pass/fail inspection outcomes.

**Open Semantic GD&T Parsing Stack:**
- **STEP AP242 Semantic PMI:** Use `pythonocc-core` (`STEPCAFControl_Reader` with `SetGDTMode(True)` and `XCAFDoc_DimTolTool`) to extract Feature Control Frames, datums, and tolerance zones bound directly to B-Rep faces.
- **QIF XML Metrology Schemas:** Download official QIF XSD schemas and auto-compile Python object models using **`xsdata`** (https://github.com/tefra/xsdata, **MIT**).
- **Automated Gatekeeping:** **`CADCLAW`** (https://github.com/sunnyday-technologies/CADCLAW, **MIT**) validates `PMI_PRESENT_SEMANTIC` entities and AP242 round-tripping in CI/MCP loops, alongside **NIST STEP File Analyzer** (`usnistgov/SFA`, https://www.nist.gov/services-resources/software/step-file-analyzer).

### 3.3 Tolerance Stack-Up Analysis (1D, Statistical & 3D DLM)

| Method | Formula / Principle | When Senior Engineers Require It |
| :--- | :--- | :--- |
| **Worst-Case (WC)** | $T_{\text{WC}} = \sum |t_i|$ | Safety-critical, low-volume, or rigid interference/clearance guarantees (e.g., $\text{VC}_{\text{pin}} \le \text{VC}_{\text{hole}}$). |
| **RSS (Root Sum Square)** | $T_{\text{RSS}} = \sqrt{\sum t_i^2}$ (assuming $t_i \approx 3\sigma$, independent normal) | Moderate/high-volume assemblies where simultaneous extremes are statistically improbable. |
| **Monte Carlo Simulation** | Random sampling across realistic distributions (Normal, Skew-Normal, Uniform) | Asymmetric GD&T bonus tolerances, non-linear kinematic loops, or skewed process capability ($C_{pk}$). |
| **Direct Linearization Method (DLM)** | Matrix Taylor linearization mapping component dimensional, form, and datum-shift variances through vector assembly loops | 2D/3D kinematic assemblies with GD&T modifiers where Monte Carlo needs analytical sensitivity gradients. |

**Open-Source Tolerance Analysis Tools:**
- **`EinmalmitProfis/Statistical-Tolerance-Analysis-and-Synthesis-with-Python`** (https://github.com/EinmalmitProfis/Statistical-Tolerance-Analysis-and-Synthesis-with-Python, **MIT**): CPU (`NumPy`) + GPU (`CuPy`) Monte Carlo plus cost-optimal tolerance synthesis via `scipy.optimize.differential_evolution`.
- **`stackups`** (https://pypi.org/project/stackups/, **custom author "donationware" terms** — PyPI metadata recommends $25/seat via `http://newconceptzdesign.com/`; not a standard OSI BSD license): `Stackunit` & `Stack` objects for Worst-Case and Six Sigma checks.
- **`slightlynybbled/tol-stack`** (https://github.com/slightlynybbled/tol-stack, *license not specified in repo metadata*): Python Monte Carlo for length, concentricity, and true position with skew-normal distributions.
- **`aevyrie/tolstack`** (https://github.com/aevyrie/tolstack, **MIT**, Rust GUI) & **`lmfit/uncertainties`** (https://github.com/lmfit/uncertainties, **Revised BSD**, analytical error propagation / RSS).

#### 3.3.1 General Drawing Tolerances (`ISO 2768-mK` Clean-Room Rules)
- **ISO 2768-1 (Linear & Angular):** Classes `f` (fine), `m` (medium — baseline CNC default), `c` (coarse), `v` (very coarse). Example Class `m` linear spreads: $\pm 0.1\text{ mm}$ ($0.5\text{--}3\text{ mm}$), $\pm 0.2\text{ mm}$ ($6\text{--}30\text{ mm}$), $\pm 0.3\text{ mm}$ ($30\text{--}120\text{ mm}$); angular up to $10\text{ mm}$ short side: $\pm 1^\circ$.
- **ISO 2768-2 (Geometrical Form/Orientation):** Classes `H` (fine), `K` (medium — industrial default), `L` (coarse) covering flatness, straightness, perpendicularity, and symmetry when explicit GD&T callouts are omitted.
- **Audit Rule:** **`ISO 2768-mK`** enforces medium linear/angular + medium geometric tolerances, **never** replacing critical functional fits (`H7/g6`), O-ring sealing flatness, or post-coating margins (which must override general tolerances explicitly).

#### 3.3.2 Surface Finish (`Ra`), Plating & Heat-Treat Dimensional Buildup
A classic CAD/manufacturing failure occurs when nominal `H7/g6` or `H7/k6` dimensions are modeled **without pre-coating compensation**:
- **Type III Hardcoat Anodize (MIL-PRF-8625 / AMS 2469 — The 50/50 Rule):** Conversion coating transforms aluminum into $\text{Al}_2\text{O}_3$: **~50% penetrates inward, ~50% builds outward**. At a standard **$25\,\mu\text{m}$ ($0.001\text{ in.}$) thickness**, each surface grows by **$12.5\,\mu\text{m}$** $\Rightarrow$ **$+25\,\mu\text{m}$ on shaft OD / $-25\,\mu\text{m}$ on bore ID**, which immediately **breaks tight `H7/g6` or `H7/h6` fits** unless the base part is machined $25\,\mu\text{m}$ on diameter undersized/oversized pre-tank (or masked). Hardcoat also roughens base `Ra` (e.g., $0.8\,\mu\text{m} \to 1.6\,\mu\text{m}+$) and hits $60\text{--}70\text{ HRC}$ equivalent—requiring **diamond-wheel grinding/lapping** for seal journals!
- **Electroless Nickel Plating (ENP):** 100% additive autocatalytic deposition (uniform across geometry) $\Rightarrow$ full specified thickness adds per surface ($2\times$ thickness on diameter).
- **Powder Coat:** $50\text{--}100+\,\mu\text{m}$/side; poor creep resistance under bearing clamp loads—flag/ban from bearing bores, seal lands, and precision datum surfaces (masking required).
- **Heat Treatment & Post-HT Grind Allowance:** Flag case/through-hardened shafts and bearing seats lacking post-HT grinding stock ($0.2\text{--}0.5\text{ mm}$/side depending on distortion risk) or lacking `Ra` callouts ($\text{Ra } 0.2\text{--}0.4\,\mu\text{m}$ / $8\text{--}16\,\mu\text{in}$ required for rotary lip seals and high-speed bearing journals).

#### 3.3.3 O-Ring & Seal Gland Rules *(Parker O-Ring Handbook `ORD 5700`, https://www.parker.com)*
- **Squeeze (% Cross-Section Compression):** Static axial/face glands **$15\text{--}30\%$**; static radial glands **$10\text{--}26\%$** (avoiding excessive compression set or cold flow).
- **Gland Fill Limit ($\le 85\%$):** Under worst-case tolerance stack-up, O-ring cross-sectional area must occupy **$70\text{--}85\%$ max** of groove cross-sectional area—leaving $\ge 15\%$ free volume for thermal expansion and elastomer fluid swell.
- **Extrusion Gap ($E_g = (\text{Bore ID} - \text{Rod OD})/2$):** Audit against system pressure + elastomer durometer; high pressures demand tighter radial clearances, **90 Shore A** compounds, or **Parbak® anti-extrusion backup rings**.
- **Assembly Lead-In Chamfer & Burr Check:** Require **$15^\circ\text{--}30^\circ$ lead-in chamfers** on bores/rods; flag O-rings crossing sharp snap-ring grooves or un-chamfered threads during assembly.
- **Gland Surface Finish (`Ra`):** Dynamic rod/piston surfaces **$8\text{--}16\,\mu\text{in}$ ($0.2\text{--}0.4\,\mu\text{m}$) $Ra$** (smooth enough to prevent wear while retaining micro-lubrication); static gland base/walls **$16\text{--}32\,\mu\text{in}$ ($0.4\text{--}0.8\,\mu\text{m}$) $Ra$**; lead-in chamfers $\le 32\text{--}63\,\mu\text{in}$ $Ra$.

### 3.4 Bearing Selection, Fits, Shoulders & Axial Retention Rules

*(Public sources: SKF Rolling Bearings Principles `https://www.skf.com/group/products/rolling-bearings/principles-of-rolling-bearing-selection`, SKF Tolerances `https://www.skf.com/group/support/engineering-tools/iet-tolerances`, NSK Technical Catalog Part A `https://www.nsk.com/content/dam/nsk/common/catalogs/ctrgPdf/bearings/e1103c_parta.pdf` & Part C `.../e1103c_partc.pdf`, Timken Engineering Hub `https://engineering.timken.com/`)*

1. **ISO 281 Fatigue Life & Modified Rating Life:**
   $$L_{10} = \left(\frac{C}{P}\right)^p \quad (p=3\text{ ball},\ p=10/3\text{ roller}), \qquad L_{10h} = \frac{10^6}{60 n} L_{10}$$
   $$P = X F_r + Y F_a \quad (\text{using catalog } X, Y \text{ conditioned on } F_a/F_r \le e \text{ vs } > e)$$
   $$L_{nm} = a_{\text{ISO}} \cdot L_{10}$$
   where $a_{\text{ISO}}$ depends on lubricant contamination ($\eta_c$), viscosity ratio ($\kappa = \nu / \nu_1$), and fatigue load limit ($P_u$).
2. **The #1 Beginner Assembly Failure — Locating vs. Non-Locating Arrangement:**
   - Locking **both** bearings axially on a shaft causes **thermal binding and preload explosion** as the shaft expands relative to the housing!
   - **Rule:** Exactly one bearing support must be **Locating** (fixing axial motion both ways), and the opposite support must be **Non-Locating**—either internally displacing (e.g., cylindrical roller **NU/N** with ribless raceway) or externally displacing (loose sliding outer-ring housing fit).
3. **Shaft & Housing Fit Rules (ISO 286):**
   - Rotating inner ring (radial load): Shaft **interference/transition** ($j6, k5, k6, m5, m6$), Housing **clearance/sliding** ($H7, H8$).
   - Stationary inner ring / rotating outer ring or indeterminate/axial loads: Shaft $g6, h6$; Housing $J6, J7$ (or tighter per SKF load/ring tables).
4. **Shoulder Height, Fillet Radius & Relief Rules (DIN 509 / DIN 76 / DIN 471 / DIN 472):**
   - **Fillet Clash Check:** Shaft shoulder fillet radius **must satisfy** $r_{\text{shaft\_shoulder}} \le r_{s,\min}$ (bearing inner-ring corner radius); otherwise the bearing rides on the fillet and cocks out of square!
   - **DIN 509 Undercut (Relief Groove):** When a high-capacity shoulder needs grinding clearance or sharp seating against an interference-fit bearing, specify **DIN 509 Type E** (cylindrical face finished) or **Type F** (both cylindrical & shoulder faces finished under cyclic/fatigue load), AND verify the mating part has the minimum chamfer $a$.
   - **DIN 76 Thread Run-Out Relief:** Use **DIN 76 (Forms A–D)**—never DIN 509—adjacent to external/internal threads running up to a shoulder so the threading tool clears and nuts seat cleanly.
   - **Circlip Axial Retention:** **DIN 471** (external shaft) and **DIN 472** (internal housing bore) must check groove/ring axial thrust capacity and add a support ring under heavy axial loads.
   - **Abutment Heights:** Shoulder diameters ($d_a, D_a$) must support the bearing face without rubbing seals/cages.

### 3.5 Gear Engineering Rules & Involute Math

*(Public source: KHK Gear Technical Reference `https://khkgears.net/new/gear_technical_reference.html`, Dimensions `.../calculation_of_gear_dimensions.html`, Involute Profile `.../involute_gear_profile.html`)*

1. **Spur Gear Undercut & Minimum Teeth ($\alpha = 20^\circ$):**
   - Minimum undercut-free teeth: $z_c = 17$. Pinions with $z \le 16$ suffer root weakening unless given a minimum positive profile shift:
     $$x_{\min} = 1 - \frac{z}{17}$$
2. **Center Distance & Profile Shift ($x_1, x_2$):**
   - Standard center distance: $a_0 = \frac{m(z_1 + z_2)}{2}$.
   - With profile shifts $x_1 + x_2 \ne 0$, solve the working pressure angle $\alpha_w$ via involute function $\text{inv}(\phi) = \tan\phi - \phi$ (rad):
     $$\text{inv}(\alpha_w) = \text{inv}(\alpha) + \frac{2(x_1 + x_2)\tan\alpha}{z_1 + z_2}$$
     $$y = \frac{z_1 + z_2}{2}\left(\frac{\cos\alpha}{\cos\alpha_w} - 1\right), \qquad a = a_0 + y m = \frac{m}{2}(z_1 + z_2 + 2y)$$
   - Tip diameter: $d_a = z m + 2(1 + y - x)m$ (with individual shift/modification checks); root diameter: $d_f = d_a - 2(2.25 - y)m$ (standard $1.25m$ clearance).
3. **Helical Gear Rules (Normal System: $m_n, \alpha_n$, helix angle $\beta$):**
   - Reference diameter: $d = \frac{z m_n}{\cos\beta}$; Transverse pressure angle: $\tan\alpha_t = \frac{\tan\alpha_n}{\cos\beta}$.
   - **Virtual Spur Teeth for Undercut Check:** $z_v = \frac{z}{\cos^3\beta}$ (helical gears resist undercutting much better than spur gears of identical $z$).
   - Standard parallel center distance: $a = \frac{(z_1 + z_2)m_n}{2\cos\beta}$ (or $\frac{z_1+z_2}{2}\frac{m_n}{\cos\beta}\frac{\cos\alpha_t}{\cos\alpha_{wt}}$ when shifted).
   - **Critical Assembly Audit Rules:**
     1. Parallel external mating helical gears **must** have equal $m_n$, equal $\alpha_n$, equal $|\beta|$, and **opposite helix hands (LH + RH)**.
     2. Helical, bevel, and worm gears generate axial thrust forces—audit that the supporting shaft uses a **locating thrust-capable bearing**, not a floating radial-only arrangement!
4. **Bevel Gear Rules (Straight & Spiral Bevel, $90^\circ$ Shaft Angle $\Sigma$):**
   - **Pitch Cone Angles:** $\tan\delta_1 = \frac{z_1}{z_2}$, $\delta_2 = 90^\circ - \delta_1$.
   - **Tredgold's Approximation (Contact Ratio & Undercut):** Evaluate contact ratio and tooth form via equivalent virtual spur teeth $z_v = \frac{z}{\cos\delta}$.
   - **Axial Thrust Direction Check:** Axial thrust depends on driver rotation direction, spiral hand, and pressure/spiral angles—require thrust-bearing retention against housing shoulders.

**Open-Source Python Gear Engines:**
- **`efirvida/python-gearbox`** (https://github.com/efirvida/python-gearbox, **MIT**): Spur, helical, herringbone, and internal gears; calculates surface pitting & root bending per **ISO 6336:2019 (Parts 1–3)** and **AGMA 2001-D04 / 2101-D04**; optimizes profile shift; exports structured meshes via **Gmsh** to **CalculiX** FEA!
- **`e-dub/pygear`** (https://github.com/e-dub/pygear): Generates exact 3D involute spur/helical B-Rep STEP/IGES via `pythonOCC`.
- **`geargen`** (`pip install geargen`) & **`mechanism`** (`pip install mechanism`, includes AGMA spur gear options).

### 3.6 Fasteners, Clearance Holes & Bolted Joint Engineering

1. **ISO 273 Clearance Holes (mm):**

| Nominal Thread | Fine (`H12`) | Medium (`H13` Default) | Coarse (`H14`) |
| :--- | :---: | :---: | :---: |
| **M3** | 3.2 | 3.4 | 3.6 |
| **M4** | 4.3 | 4.5 | 4.8 |
| **M5** | 5.3 | 5.5 | 5.8 |
| **M6** | 6.4 | 6.6 | 7.0 |
| **M8** | 8.4 | 9.0 | 10.0 |
| **M10** | 10.5 | 11.0 | 12.0 |
| **M12** | 13.0 | 13.5 | 14.5 |

2. **Thread Engagement Length ($L_e$) & Thread Stripping:**
   - **Steel bolt $\to$ Steel/Cast Iron:** Minimum $L_e \ge 1.5 \times D$ (while $1\times D$ risks stripping except in matched high-strength steel).
   - **Steel bolt $\to$ Aluminum / Soft Alloys:** Minimum $L_e \ge 1.5\text{--}2.0 \times D$ (or install steel helical inserts / Helicoils).
   - **CNC Blind Tapped Hole Rule:** Add **$+25\%$ extra unthreaded depth** beyond thread length for tap chamfer and chip clearance, and cap thread depth at $< 2 \times D$ where feasible to prevent tap breakage.
   - **Thread Stripping Physics (`FED-STD-H28`):** Audit internal vs. external shear areas using minimum external pitch diameter ($Es_{\min}$), maximum internal minor diameter ($Kn_{\max}$), maximum internal pitch diameter ($En_{\max}$), and minimum external major diameter ($Ds_{\min}$).
3. **Bolt Grades, Preload, Locking & Alignment Pins:**
   - **ISO 898-1 Property Classes** (e.g., `8.8` $\Rightarrow$ $800\text{ MPa}$ nominal UTS, $0.8 \times 800 = 640\text{ MPa}$ yield; `10.9`, `12.9`).
   - **Tightening Torque Estimate:** $T = K \cdot D \cdot F_m$ ($K$ = nut factor). Warn on **galling** (stainless-on-stainless, dry aluminum threads) and **galvanic corrosion + $2\times$ thermal expansion mismatch** when steel bolts clamp aluminum housings.
   - **Locking & Washer Reality Check (`NASA-RP-1228` / DIN 65151 Junker Vibration):** Standard **helical spring (split) lockwashers are ineffective** under vibration—they flatten completely at full preload and behave like flat washers (even accelerating joint relaxation). Flag them in high-vibration assemblies and recommend **wedge-locking washers (e.g., Nord-Lock)**, **prevailing-torque/deformed-thread locknuts**, or **anaerobic threadlockers**.
   - **Dowel Pins (`NASA-RP-1228` Role Separation):** Bolts provide clamping tension, **not** precision shear alignment. Require dowel pins when mating components carry lateral shear or strict locational repeatability.
   - **Rigorous Joint Standards:** **VDI 2230** (13-step verification) and public **`NASA-STD-5020`** + **`NASA-RP-1228`** (https://ntrs.nasa.gov/citations/19900009424).
4. **Open Parametric Hardware Libraries:**
   - **`gumyr/bd_warehouse`** (https://github.com/gumyr/bd_warehouse, **Apache-2.0**) & **`gumyr/cq_warehouse`** (https://github.com/gumyr/cq_warehouse, **Apache-2.0**): Parametric ISO/DIN fasteners, bearings, threads, clearance holes, and captive nuts.
   - **`shaise/FreeCAD_FastenersWB`** (https://github.com/shaise/FreeCAD_FastenersWB, **LGPL-2.1-or-later**): Parametric ISO/ASME/DIN fasteners & optional true helical threads.

---

## 4. DFM / DFA Rules & Geometric Manufacturability Auditing

### 4.1 Boothroyd & Dewhurst Design for Assembly (DFA)

While BDI's commercial DFMA® software and proprietary time databases are closed-source, the core analytical rules are open academic principles ideal for our **pre-modeling / assembly-critique agent**:
1. **The 3 Minimum Part-Count Questions** (a separate part is justified *only* if it passes $\ge 1$):
   - *Relative Motion:* Does it move relative to all already-assembled parts during normal operation?
   - *Different Material:* Must it be a fundamentally different material (insulation, elastomer seal, optics, wear face)?
   - *Disassembly / Service:* Must it separate for assembly access or routine maintenance/replacement?
   - *(Note: Standalone screws, nuts, and washers fail all three—flag excessive fastener counts where snap-fits, tabs, or part consolidation work!)*
2. **Design Efficiency Index ($E_{\text{dfa}}$):**
   $$E_{\text{dfa}} = \frac{N_{\min} \times t_a}{T_{\text{total}}}$$
   where $N_{\min}$ is the count of parts passing the 3-question test, $t_a \approx 3\text{ s}$ ($2.93\text{ s}$) is the ideal single-part baseline time, and $T_{\text{total}}$ is total estimated handling + insertion time (penalizing asymmetry, tangling/nesting, blind insertion, poor tool access, and missing self-aligning chamfers).

### 4.2 Process-Specific Deterministic Rulebook Thresholds

*(Synthesized from public guidelines at Protolabs `protolabs.com`, Xometry `xometry.com`, Hubs `hubs.com`, and SendCutSend `sendcutsend.com`)*

#### A. CNC Machining (3-Axis / 5-Axis Milling & Turning)
*(Ref: https://www.protolabs.com/services/cnc-machining/cnc-milling/design-guidelines/, https://www.protolabs.com/services/cnc-machining/cnc-turning/design-guidelines/, https://www.hubs.com/guides/cnc-machining/, https://www.xometry.com/resources/cnc-machining/cnc-machining-design-guide/)*
- **Minimum Wall Thickness:** Metals $\ge 0.76\text{--}0.8\text{ mm}$ ($0.030\text{--}0.032\text{ in.}$) recommended, $0.5\text{ mm}$ ($0.020\text{ in.}$) absolute risky minimum; Plastics $\ge 1.5\text{ mm}$ ($0.060\text{ in.}$) recommended, $1.02\text{ mm}$ ($0.040\text{ in.}$) nominal floor.
- **Pocket Depth:** Optimal $\text{Depth} < 4 \times \text{Width}$; strongly flag $> 6 \times \text{Width}$; standard Protolabs milling depth limit $\le 50.8\text{ mm}$ ($2\text{ in.}$) per side.
- **Internal Vertical Corners:** Must have fillets (no zero-radius sharp internal corners); aim for $R_{\text{corner}} > \frac{1}{3} \text{Depth}$ (and $> \frac{1}{2}$ cutter radius; small standard cutters reach down to $\approx 1.0\text{ mm}$ radius on shallow pockets).
- **Turning:** Standard finishing tool nose radius $\approx 0.4\text{ mm}$ ($0.016\text{ in.}$); typical min feature diameter $4\text{ mm}$ ($0.16\text{ in.}$), min length $1.27\text{ mm}$ ($0.05\text{ in.}$); live tooling operations must align axially or radially to the spindle axis.
- **Threads:** Keep engagement $< 2\times D$; add $25\%$ extra depth on blind holes.

#### B. Sheet Metal Fabrication (Laser + Press Brake)
*(Ref: https://www.protolabs.com/resources/design-guidelines/sheet-metal-fabrication/, https://www.xometry.com/resources/design-guides/sheet-metal-fabrication-design-guide/, https://sendcutsend.com/guidelines/bending/, https://sendcutsend.com/bending-calculator/, https://sendcutsend.com/p/minimum-maximum-sizing-guidelines/)*
- **Hole-to-Bend Distance:** Round holes $\ge 2.5 \times T$ from bend line; slots $\ge 4 \times T$; obround/teardrop holes $\ge 2 \times T$ ($T$ = sheet thickness).
- **Bend Relief Cuts:** Required whenever a bend terminates $< 2 \times T$ from an edge/cutout; relief width $\ge 1 \times T$, depth $\ge R + 0.5 \times T$.
- **Tooling-Locked Bend Radii & K-Factors:** Press brake shops use standardized inside radii and pre-tuned K-factors per material/gauge. **Actionable SolidWorks Integration:** Pull SendCutSend's downloadable SolidWorks/Fusion Gauge Tables directly into CAD sheet-metal parts!

#### C. Injection Molding
*(Ref: https://www.xometry.com/resources/design-guides/injection-molding-design-guide/, https://www.protolabs.com)*
- **Draft Angles:** Absolute minimum $0.5^\circ$; standard $1^\circ\text{--}2^\circ$ (or $1^\circ$ per $1\text{ in.}$ cavity depth); light texture $+1^\circ\text{--}3^\circ$ ($\ge 3^\circ$ total); heavy texture $\ge 5^\circ$ ($+1^\circ$ per $0.001\text{ in.}$ texture depth); shutoff/mating faces $\ge 3^\circ$.
- **Ribs:** Base thickness $40\text{--}60\%$ of nominal outer wall $T$ (prevents sink marks); height $\le 3 \times T$; draft $0.5^\circ\text{--}1.5^\circ$/side; spacing $\ge 2.5\text{--}3 \times T$; base fillet $0.25\text{--}0.4 \times T$.
- **Bosses:** Boss wall $40\text{--}60\% \times T$; draft $0.5^\circ\text{--}1^\circ$ (up to $3^\circ$ for tall bosses); add gussets/ribs or tie into outer walls.
- **Undercuts:** Flag faces with $\mathbf{n} \cdot \mathbf{d}_{\text{pull}} < 0$ (requires side-action cams/lifters or mold redesign).

#### D. Additive Manufacturing / 3D Printing (FDM, SLA, SLS, MJF, DMLS)
*(Ref: https://www.xometry.com/resources/design-guides/3d-printing-design-guide/, https://www.hubs.com/, https://www.protolabs.com/)*

| Process | Min Wall Thickness | Overhang & Bridging | Mating / Moving Clearance | Escape / Drain Holes |
| :--- | :--- | :--- | :--- | :--- |
| **FDM** | $0.8\text{--}1.0\text{ mm}$ ($1.2\text{ mm}+$ load-bearing) | $\le 45^\circ$ overhang; bridges $< 10\text{ mm}$ | $0.2\text{--}0.5\text{ mm}$ | N/A (unless infill/drainage needed) |
| **SLA** | $0.2\text{--}0.5\text{ mm}$ supported; $1.0\text{ mm}$ unsupported | $19^\circ\text{--}45^\circ$ resin-dependent; bridges $< 5\text{ mm}$ | $0.1\text{--}0.2\text{ mm}$ | $\ge 3.5\text{--}4.0\text{ mm}$ dia ($\ge 2$ opposing holes) |
| **SLS / MJF** | $0.5\text{--}0.7\text{ mm}$ min ($0.7\text{--}1.0\text{ mm}$ safer) | Self-supporting powder bed (watch flat down-faces $>45^\circ$ warp) | $0.4\text{--}0.5\text{ mm}$ | $\ge 3.0\text{--}4.0\text{ mm}$ dia |
| **DMLS (Metal)** | $\ge 1.0\text{ mm}$ | $> 45^\circ$ **always** needs metal supports (recoater crash risk) | $0.2\text{--}0.4\text{ mm}$ | $\ge 3.0\text{--}4.0\text{ mm}$ straight/flushable paths |

#### E. Extrusion, Casting, Weldment DFM & Should-Costing Rules
*(Ref: Protolabs Design Tips `https://www.protolabs.com/resources/design-tips/`, Hubs Die Casting `https://www.hubs.com/knowledge-base/what-is-die-casting/`, AWS D1.1)*
- **Aluminum Extrusion:** Keep **CCD** (Circumscribing Circle Diameter) $< 8\text{ in.}$ where possible for press economy; keep **Tongue Ratio** ($\text{gap depth} / \text{gap width}$) **$\le 3:1\text{--}4:1$** so steel die tongues do not snap under extrusion pressure; maintain uniform wall thickness with generous internal transition radii.
- **Die Casting (HPDC) vs. Sand Casting:**
  - *Die Casting:* Internal walls shrink onto cores, so require **$1^\circ\text{--}2^\circ$ internal draft** vs **$0.5^\circ\text{--}1^\circ$ external draft**; keep a planar parting line; eliminate **hot spots** (thick boss/junction pooling causing porosity/shrinkage voids).
  - *Sand Casting:* Require **$2^\circ\text{--}3^\circ+$ draft**, thicker walls, and explicit **machining stock allowances** on functional mating faces.
- **Weldment DFM (AWS D1.1 & Post-Weld Machining):**
  - *Fillet Sizing & Overwelding Trap:* Design throat $t = 0.707 \times \text{leg size}$; doubling fillet leg size **quadruples weld metal volume**, escalating heat input, HAZ cracking, and distortion. Avoid 3-axis weld intersections at corners (use **copes/scallops**).
  - *HAZ Distortion Near Precision Bores:* **Never rely on as-welded tolerances (e.g., ISO 13920) for bearing seats.** Enforce the **"Weld $\to$ PWHT (Stress Relief) $\to$ Rough Machine $\to$ Finish Machine"** sequence with **$3\text{--}6\text{ mm}$ machining stock allowance** on critical bores/mounting pads.
  - *Coating / Hot-Dip Galvanizing Safety:* Sealed hollow structural sections (HSS) trap air/moisture and **can explode in $\sim 450^\circ\text{C}$ molten zinc baths**—require **$\ge 15\text{--}20\text{ mm}$ (or $\sim 25\%$ cross-section) drain/vent holes** at cavity highs/lows, plus $\ge 2\text{ mm}$ edge radii for powder coat edge retention.
- **Should-Costing & Tolerance Cost Multipliers:** Model CNC cost via **Material Removal Rate ($\text{MRR}$, $\text{cm}^3/\text{min}$)**, setup count (3-axis single setup vs multi-flip vs 5-axis), interrupted cuts across hard weld zones, and **exponential tolerance multipliers** (e.g., jumping from general $\text{ISO 2768-m}$ to $\pm 0.02\text{ mm}$ positional callouts shifts parts from fab shops to heavy CNC/grinding).

### 4.3 Geometric Algorithms & Open-Source DFM Auditing Engines

| Algorithm / Tool | Source / License | Geometric Method & What It Audits |
| :--- | :--- | :--- |
| **Analysis Situs** | https://analysissitus.org/ <br>https://gitlab.com/ssv/AnalysisSitus (**BSD 3-Clause**) | Builds an **Attributed Adjacency Graph (AAG)** over OCCT B-Rep faces/edges (convex, concave, smooth) to recognize CNC pockets/holes/fillets, unfold sheet metal bends/flanges, and compute wall thickness via **raycasting** + **maximum inscribed sphere (medial axis)**. |
| **FreeCAD-DFM-Workbench** | https://github.com/ryankembrey/FreeCAD-DFM-Workbench (**LGPL-2.1-or-later**) | Contour mapping for injection molding (wall thickness, draft angles, undercuts, ribs, bosses), 3DP (overhangs, bridging, gaps, holes), and B-Rep feature recognition (fillets, chamfers, hole types). |
| **FreeCAD SheetMetal WB** | https://github.com/shaise/FreeCAD_SheetMetal (**LGPL-2.1-or-later**) | Sheet metal K-factor unfolding, flange/bend relief validation, flat-pattern verification. |
| **CADCLAW** | https://github.com/sunnyday-technologies/CADCLAW<br>https://cadclaw.io (**MIT**) | Automated STEP assembly gates (`cadclaw.yaml`): interference, adjacency, floating parts, orientation, BOM-vs-CAD consistency, AP242 semantic PMI, tolerance stacks, plus **MCP Server** & honesty toolchain (`doctor`, `publish-audit`, `claim-audit`). |
| **Hemispherical Ray-Casting (`arXiv:2609.05467`)** | Baltadouros, Duflou, Lauwers — https://arxiv.org/abs/2609.05467 | Casts hemispherical visibility rays from surface points to classify 3-axis vs 3+2 / 5-axis CNC accessibility, visibility cones, and Gauss map setup partitioning. |
| **LLM-Aided Intent-Preserving DFM (`arXiv:2609.05559`)** | Welbeck et al. — https://arxiv.org/abs/2609.05559 | Multimodal **DFM Reviewer** inspects multi-view CAD renders while **CAD Modifier** applies verified incremental CadQuery code edits without breaking design intent. |
| **`trimesh` Mesh Auditing** | https://github.com/mikedh/trimesh (**MIT**) | Vectorized NumPy raycasting (`mesh.ray.intersects_location` along $-\mathbf{n}$ for thickness; $\mathbf{n}\cdot\mathbf{d}<0$ for undercuts; $\arcsin(|\mathbf{n}\cdot\mathbf{d}|)$ for draft; `path_2d.medial_axis()` on cross-sections). |
| **PrusaSlicer / OrcaSlicer** | https://github.com/prusa3d/PrusaSlicer<br>https://github.com/OrcaSlicer/OrcaSlicer (**AGPL-3.0**) | `Arachne` variable-width wall generator (sub-nozzle thin-wall survivability), Unsupported Wall Last overhang detection, Eigen/CGAL/libigl/Admesh watertightness & manifold repair. |

---

## 5. Open Engineering Python Libraries (Verified Inventory)

| Library | GitHub / PyPI URL | License | Engineering Role |
| :--- | :--- | :--- | :--- |
| **`pint`** | https://github.com/hgrecco/pint | BSD-3-Clause | Dimensional unit algebra (`mm`, `in`, `MPa`, `N·m`) preventing unit-mismatch crashes. |
| **`uncertainties`** | https://github.com/lmfit/uncertainties | Revised BSD | Analytical RSS / variance propagation across formula graphs. |
| **`isofits`** | https://pypi.org/project/isofits/ | MIT | ISO 286 hole/shaft deviations (`isotol`), MMC/LMC fits (`isofit`). |
| **`python-gearbox`** | https://github.com/efirvida/python-gearbox | MIT | Spur/helical/internal gear rating (ISO 6336:2019 & AGMA 2001/2101-D04) + profile shift optimization + Gmsh/CalculiX FEA. |
| **`sectionproperties`** | https://github.com/robbievanleeuwen/section-properties | MIT | FEA cross-section properties (moments of inertia, torsion/warping, plastic modulus, stress plots). |
| **`fluids`** | https://github.com/CalebBell/fluids | MIT | Piping, fittings, pumps, compressible/incompressible fluid mechanics (ChEDL). |
| **`python-mechanics`** | https://github.com/TomLXXVI/python-mechanics | Open Source (GitHub) | Beam & shaft mechanics-of-materials stress/deflection solvers. |
| **`bd_warehouse` / `cq_warehouse`** | https://github.com/gumyr/bd_warehouse<br>https://github.com/gumyr/cq_warehouse | Apache-2.0 | Parametric ISO/DIN fasteners, bearings, threads, clearance holes, sprockets. |
| **`Calcpad`** | https://github.com/Proektsoftbg/Calcpad | MIT | Transparent HTML engineering calculation worksheets (audit trail for user sign-off). |
| **`zen-engine`** | https://github.com/gorules/zen | MIT | High-speed Rust-core JSON Decision Models (JDM) with Python bindings for DFM rule tables. |
| **`z3-solver`** | https://github.com/Z3Prover/z3 | MIT | SMT solver for coupled parameter synthesis & conflict detection. |
| **`pySHACL` + `rdflib`** | https://github.com/RDFLib/pySHACL<br>https://github.com/RDFLib/rdflib | Apache-2.0 / BSD-3-Clause | Closed-world RDF/OWL assembly & metadata constraint validation. |
| **`xsdata`** | https://github.com/tefra/xsdata | MIT | Compiles official QIF XML schemas into typed Python metrology/GD&T classes. |
| **`clipspy`** / **`janus-swi`** | https://github.com/noxdafox/clipspy<br>https://github.com/SWI-Prolog/packages-swipy | BSD-3-Clause / BSD-2-Clause | NASA CLIPS RETE rule engine / native SWI-Prolog reasoning in Python. |
| **`CoolProp`** | https://github.com/CoolProp/CoolProp | MIT | Thermophysical properties for pure/pseudo-pure fluids & humid air. |
| **`thermo` / `ht` / `chemicals`** | https://github.com/CalebBell/thermo<br>https://github.com/CalebBell/ht<br>https://github.com/CalebBell/chemicals | MIT | Thermodynamics, phase equilibrium, heat transfer correlations, chemical data (ChEDL). |
| **`nasa/materialite`** | https://github.com/nasa/materialite | Apache-2.0 | NASA Python framework for microstructural mechanics & constitutive material behavior. |

### 5.1 Legal Open Material & Thermo-Fluid Databases (No MatWeb/MakeItFrom Scraping)
Since automated scraping of MatWeb, MakeItFrom, and Engineering ToolBox violates TOS/copyright, bind deterministic material/fluid lookups strictly to legal open repositories:
1. **FreeCAD StandardMaterial (`.FCMat`) Cards:** https://github.com/FreeCAD/FreeCAD/tree/main/src/Mod/Material/StandardMaterial (**LGPL-2.1-or-later**) — machine-readable key-value cards (density, Young's modulus, Poisson's ratio, yield/UTS, thermal conductivity, specific heat) legally redistributable for CAD/FEA.
2. **NIST Cryogenic Materials Database (SRD #152):** https://cryogenics.nist.gov/MPropsMAY/material%20properties.htm — evaluated thermal expansion, conductivity, specific heat, and Young's modulus down to $4\text{ K}$ with analytical curve fits.
3. **NIST Chemistry WebBook:** https://webbook.nist.gov/chemistry/ — public thermophysical & fluid property reference data.
4. **DoD ASSIST `MIL-HDBK-5` (`quicksearch.dla.mil`) & `NASA-STD-6016` (`https://standards.nasa.gov`):** Public-domain aerospace metallic design allowables (`MIL-HDBK-5`, historical predecessor to commercial MMPDS) and spacecraft M&P requirements. *(Note: **`NASA MAPTIS`** at https://maptis.nasa.gov/ requires credentialed access and cost-sharing for non-NASA users—do not assume unauthenticated scraping access.)*
5. **Runtime Fluid/Thermal Libraries:** **`CoolProp`**, **`thermo`**, **`ht`**, **`chemicals`**, and **`fluids`** (all **MIT**) eliminate web lookups completely for fluid/thermal/piping engineering checks.

---

## 6. Reference Architecture: Turning Knowledge Into a Deterministic + LLM SolidWorks Rulebook System

To achieve senior-engineer reliability across all 3 project behaviors, structure the system as a **4-Layer Neuro-Symbolic Pipeline**:

1. **Layer 1 — MOKA/DRed Pre-Modeling Interview Gate (`SKILL.md` + Slot Graph):**
   - Before generating a single SolidWorks feature, map the user's request to **MOKA ICARE entities** (Part, Bearing Seat, Gear Pair, Bolted Joint, Sheet Metal Bracket) and check required preconditions: *Manufacturing Process? Material? Load magnitude/direction? Thermal delta? Locating vs. Non-locating support? Mating clearance/fit class?*
   - Record every user answer as an **IBIS/DRed node** (`Issue -> Chosen Position -> Calculation -> Target CAD Feature`), preventing silent assumptions.
2. **Layer 2 — Deterministic Sizing & Feasibility Solver (`Pint` + `Z3` + `zen-engine` + Clean-Room Math):**
   - Run unit-safe Python calculators (`isofits`, `python-gearbox`, ISO 281 $L_{10}$, ISO 273 clearance, `FED-STD-H28` thread shear, SendCutSend K-factors) and `zen-engine` JDM process-limit tables.
   - Pass coupled inequalities (e.g., *shaft step shoulder $r \le r_{s,\min}$ AND stress concentration $K_t$ acceptable OR add DIN 509 undercut*; *$\text{VC}_{\text{pin}} \le \text{VC}_{\text{hole}}$*) through **`z3-solver`**. If `UNSAT`, report the exact conflicting engineering rule to the user *before* touching SolidWorks!
3. **Layer 3 — Hybrid Geometric + Semantic CAD Audit (`Analysis Situs` / `trimesh` / `CADCLAW` + `pySHACL`):**
   - Export/inspect STEP AP242 (`pythonocc-core` `XCAFDoc_DimTolTool` for semantic PMI; `Analysis Situs` AAG for CNC pockets/bends/wall thickness; `trimesh` raycasting for hemispherical 3-axis/5-axis tool access and draft/undercuts; `CADCLAW` for interference/floating parts/BOM-vs-CAD).
   - Lift extracted geometric measurements + assembly metadata into an RDF graph typed with **QUDT** units + **IOF** concepts (`STP2OWL`), then execute closed-world **`pySHACL`** rules to catch missing hardware, un-relieved bearing shoulders, mismatched helical gear hands, or insufficient thread engagement.
4. **Layer 4 — Intent-Preserving Repair & Transparent Verification (`arXiv:2609.05559` + `Calcpad`):**
   - Feed deterministic violation objects (exact face IDs, failed formula, required threshold) + multi-view renders to the multimodal LLM **CAD Modifier** (with SolidWorks API or CadQuery/`bd_warehouse`), verify every edit through `CADCLAW` + `Calcpad`-style HTML calculation sheets, and log the fix back into the DRed design rationale graph.


---

## 7. Wave-3 Addendum: CNC Workholding/Tooling, ECAD-MCAD Clearances, Safety Guarding & Engineering Liability

### 7.1 CNC Workholding, 3-2-1 Fixturing & Standard Tooling Snapping

Even when a part passes pocket-depth and wall-thickness DFM checks, beginners routinely design parts that **cannot be clamped rigidly without crushing or flying out of the vise**. Workholding and tool-catalog snapping rules belong directly in Layer 1 (pre-modeling) and Layer 2/3 (audit):

#### A. Workholding & Multi-Setup Rules *(Ref: Protolabs `https://www.protolabs.com/`, Xometry `https://www.xometry.com/`)*
1. **Standard Vise Parallel Grip & Lift Prevention:**
   - Provide **flat, parallel opposite reference faces** with a minimum vertical clamping land of **$3\text{ mm}$ to $6\text{ mm}$** so standard hard jaws can bite securely without slipping.
   - Flag parts with only tapered or curved exterior walls (cutting torque lifts non-parallel stock off parallels); add a sacrificial clamping ledge or step to rest cleanly on parallels.
2. **Custom Soft Jaws (Op-2 & Irregular Contours):**
   - When curved surfaces, finished datum faces, or Op-2 flips must be gripped without marring, design a **nesting profile** with maximum wrap-around contact area and clear **3-2-1 locating datums** (flat base + two orthogonal/pin edges) so machined aluminum/steel/brass soft jaws index identically across parts.
   - Always emit a **2D technical drawing note** (e.g., *"Clamp only on designated X-Y datum pads to prevent wall distortion"*) alongside the STEP export.
3. **5-Axis Dovetail Preparation:**
   - For uninterrupted 5-sided machining without bulky vise jaw occlusion, add a **$45^\circ$ or $60^\circ$ base dovetail rim ($3\text{--}5\text{ mm}$ deep)** in stock allowance, either removed in a final op or retained as a non-functional base feature.
4. **Thin-Wall Clamp Deflection & Spring-Back:**
   - Flag walls **$< 0.5\text{--}0.79\text{ mm}$ (metals)** or **$< 1.0\text{--}1.5\text{ mm}$ (plastics)** exposed to vise jaw clamp vectors—walls deflect inward while clamped, machine "flat," and spring back bowed upon release!
   - **Remediation Rules:** Add **sacrificial temporary internal webs/ribs** (milled away in the final pass), switch to wrap-around soft jaws, or specify vacuum chucks / expanding mandrels.

#### B. Standard Tooling Snapping & the "130% Corner Radius Rule"
Never let an LLM invent non-standard dimensions like `Ø7.37 mm` holes or `R3.00 mm` internal pockets for a `Ø6.00 mm` cutter:
- **130% Internal Corner Radius Rule:** Always size internal pocket fillets **slightly larger than the endmill radius ($R_{\text{corner}} \approx 1.3 \times R_{\text{tool}}$)**. When $R_{\text{corner}} = R_{\text{tool}}$ exactly, the tool hits **$180^\circ$ full radial wrap**, spiking cutting pressure and causing **chatter, dwell marks, and tool breakage**.
- **Standard Endmill Catalogs (Prevent Metric/Inch Cross-Contamination):**
  - *Fractional Inch:* $1/8^{\prime\prime}$ ($3.175\text{ mm}$), $1/4^{\prime\prime}$ ($6.350\text{ mm}$), $3/8^{\prime\prime}$ ($9.525\text{ mm}$), $1/2^{\prime\prime}$ ($12.700\text{ mm}$).
  - *Metric:* $3, 4, 5, 6, 8, 10, 12\text{ mm}$.
  - **Audit Check:** Flag $6\text{ mm}$ vs $1/4^{\prime\prime}$ ($6.35\text{ mm}$) mismatches ($0.35\text{ mm}$ discrepancy causes failed fits or extra tool changes).
- **Standard Drill Snapping (`DIN 338` & ANSI):**
  - *Metric (`DIN 338` jobber HSS):* Snap drilled holes to **$0.1\text{ mm}$ steps up to $10\text{ mm}$** and **$0.5\text{ mm}$ steps above $10\text{ mm}$**.
  - *Imperial:* Snap to fractional, letter (`A–Z`), or wire-gauge (`#1–#80`) sizes; flag blind drilled holes $> 3\times D\text{--}4\times D$ as requiring peck-drilling cycles or custom length drills.
- **Open Machine-Readable Tool Carousel Format (`FreeCAD CAM ToolBit`):**
  - FreeCAD's open CAM workbench stores tools as modular JSON **ToolBits (`.fctb`)** referencing base templates (`.fcstd`) and grouped into JSON **Libraries (`.fctl`)** (`https://wiki.freecad.org/CAM_ToolBit`, core FreeCAD **LGPL-2.1-or-later** `https://github.com/FreeCAD/FreeCAD/blob/main/LICENSE`, community machine/tool repos: `https://github.com/FreeCAD/Machines`, `https://github.com/boothg599/FreeCAD-CAM-Library`). An AI agent can load a shop's `.fctl`/`.fctb` JSON carousel directly into `Z3` / `zen-engine` to snap CAD radii and bores to **real in-stock cutters**.

---

### 7.2 ECAD-MCAD Mechanical, Thermal & Voltage Safety Rules

*(Clean-room engineering principles — no pirated IPC/IEC PDFs or copied standard tables)*

#### A. PCB Mechanical Mounting, Flexure & Thermal Interfaces
1. **Mounting Hole Keepouts & Standoff Coplanarity:**
   - *NPTH:* Enforce **$0.5\text{--}1.0\text{ mm}$ copper trace/plane keepout** from hole edge + solder mask dam (preventing screw heads/washers from shorting traces).
   - *PTH (Chassis Ground):* Require proper annular rings and solid/thermal-spoke ground ties.
   - *Tool Clearance:* Keep tall components **$\ge 2.0\text{--}3.0\text{ mm}$** away from mounting hole centers for socket/driver clearance.
   - *Coplanarity & CTE:* Keep multi-standoff seating coplanarity within **$0.05\text{--}0.1\text{ mm}$**; add nylon or Belleville washers when clamping FR-4 PCBs onto aluminum enclosures to accommodate differential thermal expansion.
2. **BGA & Flex PCB Mechanical Protection:**
   - **No-Oppose Rule:** Flag high-stress parts (connectors, switches, large MLCCs) placed on the **opposite PCB face directly under a BGA** (board flexure cracks BGA solder balls); reserve a **$2\text{--}4\text{ mm}$ BGA rework courtyard**.
   - **Flex PCB Bend Limits:** Dynamic flexing $R_{\min} \ge 10 \times h$ (total thickness); static installation $R_{\min} \ge 5 \times h$; keep coverlay openings $\ge 0.15\text{ mm}$ from pads and route traces **perpendicular** to bend lines.
3. **Connector Insertion & Board-Edge Clearance:**
   - Keep board-edge connectors **$1.2\text{--}1.9\text{ mm}$ ($50\text{--}75\text{ mils}$)** inside profile edges unless designed for overhang, tie shield tabs to reinforced mechanical ground pads, and reserve enclosure keepout envelopes for **plug insertion, latch release, thumbscrews, and cable bend strain relief**.
4. **Thermal Gap Pad (TIM) — The 20–30% Compression Rule:**
   - Target **$20\text{--}30\%$ nominal compression** ($\ge 15\%$ minimum across worst-case stack-up; $\le 40\text{--}50\%$ maximum to prevent PCB bowing, package crushing, or solder joint cracking):
     $$t_{\text{nom}} = \frac{\text{Gap}_{\max}}{0.70 \text{ to } 0.80}$$
   - Design **physical compression hard-stop standoffs/posts** on the heatsink or enclosure so fastener over-torquing cannot crush the silicon die.

#### B. Voltage Creepage vs. Clearance Around Metal Enclosures & Fasteners
1. **Core Physical Distinction (`IEC 60664-1` Concepts):**
   - **Clearance:** Shortest line-of-sight **through air** between conductors (or PCB trace $\leftrightarrow$ metal enclosure/screw head). Failure mode: instantaneous **air breakdown / flashover** driven by **peak/transient overvoltages**.
   - **Creepage:** Shortest path **along an insulating surface** (FR-4 solder mask, plastic standoff). Failure mode: long-term **surface carbonization/tracking** driven by **RMS working voltage**, **Pollution Degree (PD 1–4)**, **Material Group / Comparative Tracking Index (CTI)** (e.g., Group I $\text{CTI} \ge 600$ and Group II $400 \le \text{CTI} < 600$ permit shorter creepage than standard FR-4 Group IIIa $175 \le \text{CTI} < 400$ or Group IIIb $100 \le \text{CTI} < 175$), and **altitude**.
2. **Metal Enclosure & Fastener Traps + Remediations:**
   - A grounded metal screw or standoff near a high-voltage net shrinks **both** air clearance (to the screw head) and surface creepage (to the mounting pad).
   - **Mitigations:** Switch to **nylon screws / insulating shoulder washers**, widen keepout rings, or mill **PCB air slots / routing cutouts** between high-voltage traces and chassis mounting holes (forcing surface creepage to detour around the slot contour!).
3. **Standard Caveat & Open-Source ECAD-MCAD Tooling:**
   - *`IPC-2221` vs. `IEC 60664-1`:* Free calculators like **Saturn PCB Toolkit** implement baseline `IPC-2221` conductor spacing (peak voltage only), omitting Pollution Degree and CTI—never rely on `IPC-2221` alone for mains/UL/TÜV/CE product compliance.
   - *Open Tooling:* **`upb-lea/KiClearance`** (https://github.com/upb-lea/KiClearance — **no explicit open-source license published in repo**; all rights reserved by default, reference only — spreadsheet voltage rules $\to$ `.kicad_dru`), **`florinadrian-moraru/Creepage-Checker`** (https://github.com/florinadrian-moraru/Creepage-Checker, **GPL-3.0** — scans KiCad net pairs/pads/slots for IEC 60664-1 creepage), **`akiselev/pcb-toolkit`** (https://github.com/akiselev/pcb-toolkit, **MIT/Apache-2.0** dual — Rust CLI for CI/CD), and **KiCad Calculator Tools** (https://www.kicad.org).

---

### 7.3 Machine Safety Guarding & AI Engineering Liability Guardrails

#### A. Clean-Room Guarding Concepts (`ISO 12100` & `ISO 13857` — No Pirated Tables)
- **`ISO 12100` 3-Step Hierarchy of Controls:** (1) **Inherently Safe Design** (eliminate crush/pinch/shear geometry in CAD first); (2) **Safeguarding & Complementary Protective Measures** (fixed barrier enclosures, interlocked doors per `ISO 14119`, light curtains per `ISO 13855`); (3) **Information for Use** (warnings, manuals).
- **`ISO 13857` Reach Concepts:** Ties guard opening size ($e$) to minimum required **safety distance ($Sr$)** from the hazard zone based on finger/hand/arm anthropometric reach, plus fence height and floor-gap limits to prevent reaching over or under barriers.

#### B. Public-Domain U.S. OSHA Machine Guarding Rules (`osha.gov`)
- **`29 CFR 1910.212` (General Requirements for All Machines):** https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.212 — mandates fixed guarding of **points of operation**, **ingoing nip points**, rotating parts, and flying debris without creating secondary pinch hazards.
- **OSHA Publication 3170 (*Safeguarding Equipment and Protecting Employees from Amputations*):** https://www.osha.gov/Publications/osha3170.pdf — public-domain reference defining pinch points, shear points, and physical safeguarding layouts.
- **`29 CFR 1910.217` Table O-10 — Complete Public-Domain Maximum Guard Openings Scale:** (https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.217; openings $\le 1/4^{\prime\prime}$ are exempt from incremental reach scaling per `1910.217(c)(1)(ii)`):

| Distance from Point-of-Operation Hazard (in.) | Maximum Allowable Guard Opening Width (in.) |
| :--- | :--- |
| $1/2$ to $1\text{-}1/2$ | $1/4$ |
| $1\text{-}1/2$ to $2\text{-}1/2$ | $3/8$ |
| $2\text{-}1/2$ to $3\text{-}1/2$ | $1/2$ |
| $3\text{-}1/2$ to $5\text{-}1/2$ | $5/8$ |
| $5\text{-}1/2$ to $6\text{-}1/2$ | $3/4$ |
| $6\text{-}1/2$ to $7\text{-}1/2$ | $7/8$ |
| $7\text{-}1/2$ to $12\text{-}1/2$ | $1\text{-}1/4$ |
| $12\text{-}1/2$ to $15\text{-}1/2$ | $1\text{-}1/2$ |
| $15\text{-}1/2$ to $17\text{-}1/2$ | $1\text{-}7/8$ |
| $17\text{-}1/2$ to $31\text{-}1/2$ | $2\text{-}1/8$ |

#### C. AI Engineering Liability, Ethics & Mandatory Copilot Guardrails
1. **NSPE Code of Ethics & "Responsible Charge":**
   - **Canon I.1** (*"Hold paramount the safety, health, and welfare of the public"*, https://www.nspe.org/resources/ethics/code-ethics), **NSPE AI Position Statement** (https://www.nspe.org/resources/issues-and-advocacy/professional-policies-and-position-statements/artificial-intelligence), and **NSPE Position Statement No. 10-1778 (*Responsible Charge*):** Merely reviewing an AI-generated CAD model or structural layout *after* generation **does not** constitute "Responsible Charge." Full legal/ethical liability remains with the signing Professional Engineer (PE), who must independently verify outputs and disclose AI assistance where applicable.
2. **EU AI Act — Regulation (EU) 2024/1689:**
   - Official text: https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32024R1689. AI systems serving as or designing **safety components** of regulated machinery, medical devices, pressure equipment, or vehicles trigger **High-Risk AI** obligations: **Article 9** (Risk Management), **Articles 11–12** (Technical Documentation & Automated Event Traceability Logs), and **Article 14** (Effective Human Oversight and Override).
3. **Mandatory UX & Runtime Guardrails for Our SolidWorks AI:**
   - **Decision-Support Boundary:** Persistent UI disclaimer & exported drawing stamp: *"Decision Support Only — Not Validated for Production or Licensed PE Sign-Off."*
   - **Deterministic Sandboxing:** Never let raw LLM tokens pick safety-critical wall thicknesses, bolt grades, or electrical clearances directly—all numerical outputs must pass `Pint` + `Z3` / `zen-engine` / `pySHACL` validation.
   - **Provenance & Calculation Receipts:** Auto-attach immutable `Calcpad` + DRed logs tagging every parameter as `[Human Input]`, `[Deterministic Formula]`, or `[LLM Suggestion]`.
   - **Life-Safety Escalation & Audit-Log Override:** Detect pressure-vessel, human-lifting, medical, aerospace, or mains-voltage assemblies early in Layer 1, block autonomous "certify/pass" wording, and require an explicit logged engineering justification whenever a user overrides a Red/Yellow safety or DFM gate.
