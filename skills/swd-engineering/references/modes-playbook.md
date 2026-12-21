# Modes Playbook (A–E) & Surgical Patching

Load only the active mode section after classifying on Turn 1.

## Mode A — Existing Project Takeover
1. **Protect user work:** Inspect `get_sw_health_and_memory` and `list_sw_dialogs`. Create a `working_copy` (or confirm live editing) and record `snapshot_assembly`.
2. **Understand before touching:** Call `inspect_assembly_tree`, `inspect_assembly_mates`, `capture_labeled_overview`, and `capture_mate_focus` on suspect joints. Read existing equations/configs/dossier if present.
3. **Infer original designer intent:** Understand what each part, mate, and DOF is *supposed* to accomplish physically — **never delete or suppress a mate just to silence an error icon**.
4. **Root-cause & 3D ripple map:** Trace how fixing the issue affects coupled parts, clearances, motion, and loads.
5. **Minimal safe edit:** Apply the smallest native parametric fix, rebuild, check `assembly_diff` (`Transform2` drift, mate changes, `GetWhatsWrong` delta), run verification (`references/verification-and-dossier.md`), and present the Dossier delta.

## Mode B — Fresh Blank-Sheet Design
1. Run `references/intake-grill-and-research.md` (Feasibility → Scale Tier → Grill-First → batched Research / Deep Research report if needed).
2. **Architecture Blueprint BEFORE sketching:** Decompose into logical subsystems/sub-assemblies, define the **Joint & DOF table**, pick verified real-world COTS hardware (from research, never invented), and register native **Global Variables / Equations** as the parametric spine.
3. **Build bottom-up:** Create custom parts with clean datums, fully defined sketches (`inspect_sketch_status` / `fully_define_sketch`), and named functional mating faces (`name_face_by_ray`); import/source standard COTS components.
4. **Assemble hierarchically:** Verify sub-assemblies individually (`GetWhatsWrong == 0` + visual) before combining into the top-level assembly.
5. Run the 7 universal verification pillars + emit the **Engineering Justification Dossier** & **Process Handoff Card**.

## Mode C — Hybrid (Design Around a Frozen Anchor)
1. **Lock the anchor read-only:** Do NOT alter purchased/reference STEP files, motors, PCBs, frames, or supplied assemblies.
2. **Extract the interface contract:** Measure mounting datums, envelopes, center of mass, swept keep-out zones, access corridors, and load-entry points from the anchor.
3. Run **Mode B** strictly for the *new custom parts*, constrained to that interface contract and verified clearances.
4. Verify fit, tool access, motion, and interference against the frozen anchor without modifying it.

## Mode D — Reverse-Engineer / Rebuild
1. Capture reference proportions, views, symmetry planes, and known physical dimensions from the photo, sketch, datasheet, or dumb STEP.
2. **Snap noisy measurements to real standards** (via research/standards, never random decimals) where appropriate.
3. **Flag unknown internals:** Do not fabricate hidden wall thicknesses or internal mechanisms silently — confirm with the user or mark explicitly in the Assumption Ledger.
4. Rebuild as **clean native parametric SolidWorks** (real features, editable equations, fully defined sketches) — never dumb imported blobs.
5. Visually compare multiple views against the original reference.

## Mode E — Audit-Only (Strictly Read-Only)
1. **Hard write-ban:** Do NOT edit, suppress, delete, rebuild-overwrite, or save any CAD document.
2. Run deep forensic inspection: tree, mates, `GetWhatsWrong`, interferences, sketch constraint states, motion/DOFs, physical-joining validity, tool access, process/DfAM checks, and COTS standard audit.
3. Output a **severity-ranked report** (Blocker / Risk / Deferred Optimization) + **Buy List** + step-by-step fix plan for user approval.

---

## Surgical Patching Law (Applies to ALL Modes)
When the user catches a missed use case or flaw (*"this won't work because X"*):
1. **Do NOT scrap and rebuild the entire model.**
2. Locate the exact affected feature(s), dimension(s), equation(s), or mate(s).
3. Run the 1-paragraph Pre-Action Mental Simulation for ripple effects.
4. Patch parametrically via `edit_feature`, `edit_mate`, `set_dimension`, `reorder_feature`, `rename_feature`, or `suppress_*`.
5. Run `assembly_diff` + re-check only the affected verification pillars + deliver fast.
