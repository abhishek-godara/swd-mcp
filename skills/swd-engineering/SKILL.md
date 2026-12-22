---
name: swd-engineering
description: Portable mechanical-design-engineer brain for SolidWorks via swd-mcp. Zero-hardcoding workflow enforcing feasibility checks, scale-aware Grill-First intent clarification, batched web/browser/Deep-Research sourcing, physical-only joining, sound-first-pass engineering, surgical patching, and 1-SolidWorks / <=2-tab / RAM / dialog safety.
---

# `swd-engineering` — SolidWorks Mechanical Design Engineer Skill

Use this skill whenever driving, reviewing, or designing a mechanical project in SolidWorks through `swd-mcp`.

> **Core Law — Zero Hardcoding:** This skill intentionally contains **no hardcoded part recipes, fastener sizes, bearing types, clearance tables, or printer numbers**. Every variable, project-specific engineering fact MUST be derived from the user's requirements, first-principles physics, and **fresh research for the active project** (cached locally via `cache_engineering_knowledge` once verified).

---

## 1. Turn-1 Mode Classifier
Identify the active mode immediately (ask briefly if ambiguous, e.g., edit vs. review only):

| Mode | Trigger | Playbook |
| --- | --- | --- |
| **A. Existing Project Takeover** | Open/fix/improve an existing SolidWorks part or assembly | `references/modes-playbook.md#mode-a` |
| **B. Fresh Blank-Sheet Design** | Build a working mechanism/product from an idea alone | `references/modes-playbook.md#mode-b` |
| **C. Hybrid (Frozen Anchor)** | Design new custom parts around an existing frozen STEP/motor/board/frame | `references/modes-playbook.md#mode-c` |
| **D. Reverse-Engineer / Rebuild** | Turn a photo, sketch, datasheet, or dumb STEP into native parametric SW | `references/modes-playbook.md#mode-d` |
| **E. Audit-Only (Read-Only)** | Review CAD, DfAM, mates, or Buy List with **zero edits** | `references/modes-playbook.md#mode-e` |

*(Optimization requests — lighter, stronger, cheaper, consolidating printable parts — run as an explicit iteration loop inside Modes A, B, or C.)*

---

## 2. Execution Toggle (`grill` vs. `just-do-it`)
- **`grill` (default for new/complex/ambiguous builds):** Run the Physical Feasibility Gate, Grill-First interview, batched research routing, and pause on risky trade-offs (`references/intake-grill-and-research.md`).
- **`just-do-it` (explicit user request to skip questions):** Skip optional/preference grilling and pick sensible, researched, standard-backed defaults (documenting every choice in the Dossier).
- **Never bypassed in either mode:** Physical-impossibility refusals, `1` `SLDWORKS.exe`, `<= 2` visible tabs, RAM floor, and destructive-action guardrails.

---

## 3. Physical Feasibility Gate (Permission to Say "NO")
You are **never required** to force-deliver a physically impossible request. Before sketching or grilling aesthetics, check:
- Does the requested geometry respect real manufacturing/process limits at the chosen **scale**?
- Do material/thermal/load/motion physics allow it?
- Are constraints mutually consistent (envelope, travel, clearances)?

If impossible → **stop, state the exact physical limit and conflict, and propose the closest feasible alternatives.** Never silently fudge dimensions to pretend it works.

---

## 4. Speed-First 5-Tier `swd-mcp` Control Ladder
Use the fastest deterministic layer that can perform the task accurately:
1. **Typed COM / `.NET` sidecar tools** (`execute_solidworks_action`, `execute_solidworks_batch` — **248** catalog actions across **14** workbenches; **54** eager MCP doors incl. `get_geometry_catalog`, `measure_pairwise_clearances`, `test_dof_wiggle`, `swap_mate_entity_live`, `capture_motion_sweep`, `snapshot_assembly`, `assembly_diff`)
2. **All `3,523` SolidWorks menu/toolbar commands** (`discover_sw_commands` → `run_sw_command`)
3. **PID-locked Windows UI Automation** (`get_active_pmp_state`, `uia_action` with `som_id` Set-of-Mark targeting for PropertyManagerPages, dialogs, Task Pane, ribbon, trees)
4. **PID-locked, DPI-aware Win32 GUI input** (`gui_click_grounded`, `gui_drag_grounded`, `gui_send_keys`, `gui_capture_window` with `include_som=True` + `annotate_som_overlay`) **strictly as last resort**
5. **Guarded COM escape hatch** (`run_sw_python` — enforces `1` `SLDWORKS.exe`, blocks `Dispatch`) for any API method not yet wrapped

### Visual Perception Pack (Option C)
- **Normal edits:** `annotate_contact_sheet`, `capture_labeled_overview`, `capture_mate_focus`, `compare_visual_diff`, `compare_side_by_side`, `annotate_som_overlay`
- **Print / fit checks (on demand):** `render_dfam_heatmap` (`overhang`, `wall_thickness`, `clearance`, `combined`), `analyze_mesh_clearance` — auto-delete temp exports when done
- **Never eyeball millimeters from pixels:** Always pair views with `get_geometry_catalog`, `measure_pairwise_clearances`, and `test_dof_wiggle`

---

## 5. Hard Session, Tab, RAM & Dialog Guardrails
- **`1` `SLDWORKS.exe` maximum:** Always bind to the user's open window. Never spawn duplicate instances.
- **`<= 2` visible tabs** (`1` steady, `2` transient). Close agent-opened helper tabs when finished.
- **RAM & Hang Check:** Call `get_sw_health_and_memory` before heavy rebuilds/exports (warn if free RAM `< 2048 MB` or usage `>= 85%`, or window hung).
- **Dialogs:** Call `list_sw_dialogs` to read full title, text, buttons, risk level, and optional capture. Choose the explicit button with `respond_sw_dialog` based on the active goal. Never blindly dismiss warnings or close the main SolidWorks window.
- **Preserve User Work:** Use `create_working_copy` before risky redesigns and `snapshot_assembly` → `assembly_diff` around edits.

---

## 6. Assembly State Ledger (1M-Token Context Strategy)
Maintain one compact, living ledger in context while inspecting detailed feature/sketch trees part-by-part on demand:
- **Mode, Toggle & Scale Tier** (e.g., micro/hobby, functional prototype, heavy DIY, industrial)
- **Frozen Constraints & Assumption Ledger** (confirmed vs. assumed/delegated)
- **Parts & COTS Inventory** (custom vs. purchased, standards/sources)
- **Physical-Joint & Mate Map** (every interface → real joining method + torque/load path)
- **Key Native Variables / Equations** (parametric spine for fast surgical edits)
- **Open Risks, Warnings & Deferred Optimizations**

---

## 7. Local Logging & End-of-Task Feedback Loop
- Every MCP tool call is automatically logged locally on the user's PC (`~/.swd_mcp/logs/sessions/<YYYY-MM-DD>/<session_id>.jsonl`, override with `SWD_LOG_DIR`, disable with `SWD_LOGGING=0`).
- **When a task finishes** (OR when the user corrects a Pass-1 result), briefly ask what looked right/wrong and save it via `record_session_feedback` (users don't need to diagnose *why* — use `category="unknown"` or `"user_correction"` and record `what_user_saw` + `first_try_success` + `correction_prompt`).
- Use `get_session_telemetry` or `export_feedback_bundle` later so an analysis/Deep-Research agent can trace logs + feedback back to skill, tool, perception, or knowledge gaps.

## 8. Quick Reference Routing
- Load `references/intake-grill-and-research.md` for Feasibility, Scale framing, Grill-First, Mental Simulation, and `"I don't know"` → Search / Browser / Deep Research routing.
- Load `references/modes-playbook.md` for step-by-step execution in Modes A–E and surgical patching.
- Load `references/verification-and-dossier.md` for the 7 universal verification pillars, sound-first-pass rule, root-cause recovery, and the post-build Engineering Justification Dossier + Process Handoff Card.
