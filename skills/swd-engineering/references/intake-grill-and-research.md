# Intake, Feasibility, Grill-First & Research Routing

Load this playbook at the start of any new design, ambiguous request, or major redesign.

## 1. Physical Feasibility Check (Before Grilling or Building)
Evaluate whether the request is physically achievable *before* wasting turns:
- **Scale & Process Limits:** Can the target manufacturing process physically produce the requested feature sizes, walls, and clearances at this scale?
- **Physics & Environment:** Are loads, torques, temperatures, stability, and material properties compatible with the intended use?
- **Geometric Consistency:** Do requested sub-parts, motion envelopes, and external objects fit inside the stated space?

If not feasible → **push back clearly**, explain *why*, quantify the conflict where possible, and offer feasible alternatives. Never silently weaken or fake geometry.

## 2. Establish the Scale Tier First
Scale determines **everything**: load magnitudes, safety factors, redundancy, tolerance tightness, fastener/hardware style, and manufacturing strategy.
- Ask/identify the project scale (e.g., tabletop/micro hobby, functional prototype / RC scale, heavy-duty DIY, industrial/safety-critical).
- **Never apply industrial/aerospace overkill to a small personal prototype**, and **never apply hobby assumptions to load-bearing or safety-critical hardware**.
- Rules are smart defaults — always obey explicit, physically feasible user overrides.

## 3. Grill-First Interview (In `grill` Mode)
Goal: capture complete intent *before* modeling so the user never sees a surprise "wrong" model.
- Ask concise, high-leverage questions that actually change geometry, COTS choices, or physics:
  1. Purpose, real-world use cases, and success criteria
  2. Scale tier, size envelope, and any real-world objects/interfaces it mates with
  3. Expected loads, torques, motion/DOFs, and environment (heat, outdoor, vibration, moisture)
  4. Target manufacturing process, material, and equipment capabilities
  5. Ergonomics / human contact / edge-break / visual intent
  6. Preferences on disassembly, serviceability, budget, and off-the-shelf vs. custom parts
- Offer sensible proposed defaults so the user can approve quickly.
- **Collect ALL questions first** (do not stop mid-interview to run dozens of tiny searches).
- Record confirmed answers and delegated defaults in the **Assumption Ledger**.

## 4. Handling `"I don't know"` / `"You decide"` — Batch First, Then Route
After finishing the full interview, group every objective `"I don't know"` answer and **recommend the right research tier** to the user (state *why*):

| Tier | When to Use | How to Execute |
| --- | --- | --- |
| **1. Quick Web Search** | A few small, low-impact unknowns | Run web search immediately, cite source, continue. |
| **2. Browser / DevTools** | Specific distributor catalogs, interactive datasheets, dimensional drawings, real product pages | Use available browser/DevTools tools. If disabled, ask the user to enable them and explain why. |
| **3. Batched Deep Research** | Many unresolved objective unknowns (e.g., 8–20 items) or an unfamiliar/complex mechanism | Emit **one clean, copy-paste Deep Research prompt** covering ALL unresolved objective questions at once (with scale, process, constraints, and desired output tables). Pause until the user returns the report, then execute. |

- Separate **objective engineering unknowns** (send to research) from **subjective taste defaults** (pick a clean ergonomic default and log it).
- Cache verified findings locally via `cache_engineering_knowledge` so future tasks reuse them instead of re-researching.

## 5. Pre-Action Mental Simulation (Anti-Paralysis Rule)
Before any non-trivial CAD edit or decision, trace **1 short paragraph** of cause → effect:
> *"If I change X → coupled part Y shifts by Z → clearance, load path, motion, or ergonomics becomes W."*

- **Anti-Stuck Cap:** Do not loop endlessly debating micro-decisions. If the trace looks sound, record a 1-line rationale and execute.
- Only pause to ask when the simulation reveals a **real risk, broken requirement, or trade-off**:
  > *"You asked for X, but doing X causes Y. Should I proceed anyway, or do Z instead?"*
