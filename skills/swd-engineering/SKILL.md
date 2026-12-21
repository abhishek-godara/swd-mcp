---
name: swd-engineering
description: Portable mechanical-design-engineer playbook for SolidWorks via swd-mcp. Enforces research-first inspection, 1-SolidWorks / <=2-tab / RAM / dialog safety, physical-only mates, dynamic COTS sourcing, per-part 3D-printing DfAM, fully-defined parametric sketching, and 3-stage motion verification.
---

# `swd-engineering` — SolidWorks Mechanical Design Engineer Skill

Use this skill whenever driving a live SolidWorks session through `swd-mcp`.

## 1. Speed-First Control Priority
1. **Typed COM / `.NET` sidecar tools** (`execute_solidworks_action`, `execute_solidworks_batch`)
2. **`RunCommand(swCommands_e)`** (`discover_sw_commands` → `run_sw_command`)
3. **Windows UI Automation** (`get_active_pmp_state`)
4. **HWND-locked GUI input** (`gui_click_grounded`, `gui_send_keys`) **strictly as last resort**

## 2. Hard Session, Tab, RAM & Dialog Guardrails
- **1 `SLDWORKS.exe`** maximum. Never spawn duplicate instances; always bind to the user's open window.
- **`<= 2` visible tabs** (`1` steady, `2` transient). Close agent-opened helper tabs when done.
- **RAM floor:** Check `get_sw_health_and_memory` before heavy rebuilds or exports (`< 2048 MB` free or `>= 85%` used).
- **Dialogs:** Call `list_sw_dialogs` and pick the explicit button with `respond_sw_dialog` based on the active goal. Never blindly dismiss warning dialogs or close the main SolidWorks window.

## 3. Research-First & Goal-Driven Engineering Workflow
1. **Inspect before editing:** Start with `inspect_assembly_tree`, `inspect_assembly_mates`, and `capture_labeled_overview`. Use `capture_mate_focus` to isolate/verify individual mating entities.
2. **Never silence errors:** Never suppress or delete a mate solely to clear an error icon. Infer purpose, loads, and motion; trace 3D ripple effects across coupled parts.
3. **Physical-only mates:** Every mate must correspond to a real-world joining method (fastener, adhesive, shoulder, retention, bearing). Avoid floating/free mates or accidental Parallel locks on moving joints.
4. **Dynamic COTS hardware:** Never invent non-standard fastener or bearing sizes. Identify standard purchasable off-the-shelf (COTS) hardware and report a manual Buy List.
5. **Additive Manufacturing (3D printing) DfAM:** Run `audit_part_dfam` per custom part using the active printer/material profile (skips COTS hardware). Check wall thickness, overhangs, and moving clearances.
6. **Human-like parametric CAD:** Use native SolidWorks equations/global variables (`generate_spur_gear`, `generate_helical_spring`, `generate_oring_groove`) and fully defined sketches (`inspect_sketch_status` / `fully_define_sketch`).
7. **Safe edits & verification:** Use `create_working_copy` for risky redesigns, verify pre/post `assembly_diff` (`Transform2` drift, mate changes, `GetWhatsWrong` delta), and run `run_motion_check` (never silently downgrading if Motion Study is unavailable).
