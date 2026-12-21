# Verification Pillars, Recovery & Engineering Dossier

## 1. Sound-First-Pass Rule (No Endless Optimization)
- **Pass 1 goal:** Physically complete, manufacturable, works as intended, zero mate/rebuild errors.
- **"Detailed" means engineering completeness, NOT decorative complexity.** A simple-looking model with real hardware, defined mates, and proper tolerances always beats a flashy shell held together by magic mates.
- **Stop chasing endless micro-optimizations** (shaving minor weight, downsizing hardware, extra aesthetics, merging adjacent printable parts) on Pass 1. Log them under *Deferred Optimizations* and only execute them when the user asks.

## 2. The 7 Universal Verification Pillars
Apply relative to the active **Scale Tier** and **researched process/domain constraints**:

1. **Buildability & Real Physical Joining:** Every interface must physically answer *how it stays together, aligns, retains, and transmits its actual load/torque*. No floating/magic mates, no invented non-standard COTS sizes, zero mate errors, zero unintended interferences.
2. **Functionality & Physics:** Verify against the actual goal — true DOFs (moves where intended, locked where intended), balance/center of gravity, continuous load paths, sizing backed by calculations/sources (never random guesses), and full-range motion/clash check (`run_motion_check`, **never silently downgrading** if Motion Study is unavailable).
3. **Human Ergonomics, Geometry & Intent:** No harmful sharp edges where hands/cables contact; clean transitions/reliefs; proportions and silhouette aligned with user intent across multiple camera views (not just one flattering isometric).
4. **Assembly, Tool Access & Serviceability:** Valid physical assembly sequence; tool/finger access for installation and tightening; wire/connector routing & clearance; ability to replace wear/service parts.
5. **Tolerances, Adjustability & Environment:** Account for real-world manufacturing tolerances and clearances for the **researched** process/material (never zero-clearance paper fits where motion or assembly is needed), adjustment provision where alignment requires it, vibration retention, and thermal/environmental limits.
6. **Parametric Editability:** Clean datum hierarchy, meaningful feature/face names, fully defined sketches, native Global Variables/Equations — so later surgical patches propagate safely.
7. **Safety, End-Stops & Graceful Failure:** Pinch points, tip-over margins, physical travel limits/end-stops, and predictable failure behavior appropriate to the scale tier.

## 3. Root-Cause Error Recovery & Escalation
When a mate fails, rebuild throws errors, or intended motion breaks:
1. Read `list_sw_dialogs` and `GetWhatsWrong` — diagnose the **actual physical/constraint conflict**.
2. Fix in escalating order (never hide errors by deleting mates):
   - Resolve/realign mates → adjust dimensions/features → modify coupled neighbor parts → redesign sub-assembly only if physically impossible as laid out.
3. Verify with `snapshot_assembly` / `assembly_diff`, visual renders (`capture_labeled_overview`, `capture_mate_focus`, section view, exploded view), and inspect every image before claiming done.

## 4. Mandatory Post-Build Engineering Justification Dossier
After every completed build or major modification, deliver a concise, structured dossier so **every decision is traceable** (never random):

- **Context & Scale Tier:** Goal, use cases, manufacturing process, material, and scale tier.
- **Assumption Ledger:** What the user explicitly confirmed vs. what was assumed/delegated (with 1-line rationale).
- **Research Sources & Sizing Receipts:** Key calculations, physics checks, safety margins, and external sources/Deep-Research facts driving dimensions and hardware choices.
- **BOM / Manual Buy List (COTS):** Exact standard purchasable specs, quantities, *why* each was chosen, and mating/clearance notes. *(Do not fabricate non-standard parts.)*
- **Physical-Joint / Mate Map:** Every key mate mapped to its real-world physical joining method.
- **Verification Summary:** Rebuild/`GetWhatsWrong`, interferences, `assembly_diff`, motion/DOF check, tool access, and per-part manufacturability/DfAM findings (`audit_part_dfam` skips COTS).
- **Process / Print Handoff Card:** Recommended manufacturing process, material, orientation relative to loads, key slicer/process settings, and assembly notes tailored to the researched project specs.
- **Deferred Optimizations & Open Notes:** Potential future improvements (e.g., consolidating adjacent non-moving printable parts, weight reduction, aesthetic polish) left untouched on Pass 1 for the user to steer.
