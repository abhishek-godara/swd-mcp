# SolidWorks Parametric Equations, Global Variables & Datum-First Modeling

## 1. Core Principle: Edit Equations, Never Rebuild From Scratch
A senior SolidWorks model separates **design drivers** (Global Variables) from **feature geometry** (sketches and extrusions). When a stakeholder says *"this looks too small, scale it 1.5x"* or *"increase the shaft diameter to 8 mm"*, a properly parameterized model updates cleanly by modifying one or two Global Variables in **Tools -> Equations** (`IEquationMgr`) rather than deleting and redrawing features.

## 2. Global Variables & Driven Equations (`Tools -> Equations`)
- **Primary Drivers (Independent Global Variables):** Define envelope scale, interface dimensions, wall thickness, and hardware nominal sizes at the top of the Equations table:
  - `"Scale_Factor" = 1.0`
  - `"OD_Stator" = 42.0mm * "Scale_Factor"`
  - `"L_Body" = 60.0mm * "Scale_Factor"`
  - `"D_Shaft" = 6.0mm * "Scale_Factor"`
  - `"T_Wall" = max(2.0mm, 0.06 * "OD_Stator")`
  - `"R_Fillet_Int" = 1.3 * ("D_Tool" / 2)`
- **Linked Sketch Dimensions (`= "Global_Var"`):** Never hardcode magic numbers inside secondary features. Reference Global Variables directly in sketch dimension expressions (`="T_Wall"`, `="OD_Stator" / 2`).
- **Automatic Rebuild Order:** SolidWorks evaluates Global Variables before sketches/features when **"Automatic solve order"** is enabled in `Tools -> Equations`. Keep equations acyclic (DAG, no circular references).
- **COM / API Safety Note:** When driving equations programmatically via COM (`IEquationMgr`), prefer `Add2(-1, expr, True)` and activate configurations explicitly rather than passing config name arrays into `Add3` on SolidWorks 2026.

## 3. Master Sketches & Skeleton Geometry
- **Top-Down Master Sketch:** Place a single unconsumed **Master Layout Sketch** on the Front or Top Plane right below the Origin. Capture overall envelope, centerline axes, mounting hole pitch circle diameter (PCD), and clearance envelopes here.
- **Convert Entities & Derived Relations:** Downstream features reference the Master Sketch via `Convert Entities` or collinear/coaxial relations rather than referencing transient edges of earlier fillets or chamfers.
- **TNP (Topological Naming Problem) Immunity:** Never sketch on faces of chamfers, fillets, or thin extruded cutouts. Sketch on **Primary Reference Planes** (`Front`, `Top`, `Right`) or explicit **Offset Reference Planes** driven by Global Variables (`="L_Body" / 2`).

## 4. Datum-First Feature Ordering (Resilient Tree Discipline)
1. **Datums & Master Skeleton:** Origin, primary axes, offset planes, Master Layout Sketch.
2. **Primary Structural Mass:** Main housing, base boss, or primary revolve (`Revolve` for motors/rotors/shafts; `Extrude` for brackets/enclosures).
3. **Functional Interfaces & Fits:** Bearing bores (`H7`), shaft journals (`g6`), mounting flanges, and bolt patterns (using `Hole Wizard` or equation-driven `Circular Pattern` / `Linear Pattern`).
4. **Weight Reduction & Pockets:** Internal pockets with vertical corner fillets `>= 1.3 * R_tool` baked directly into the pocket sketch or applied before shell/draft.
5. **Cosmetic & Edge Treatments Last:** External fillets, lead-in chamfers, and deburring chamfers always sit at the **bottom** of the FeatureManager tree so upstream equation edits never break edge IDs.

## 5. Scaling & Safe Parametric Tweaks
- **Uniform Scaling via `"Scale_Factor"`:** Multiply envelope and primary shaft/housing variables by `"Scale_Factor"`, while **clamping** manufacturing minimums (`max("T_Min_Process", ...)`), standard fastener pitches, or bearing bore series if off-the-shelf hardware is retained.
- **Fastener & Bearing Snap Rule:** After scaling a dimensional family, verify whether standard metric hardware (`M3`, `M4`, `M5`, `M6`, `M8`) or standard bearing bores should **snap** to ISO/DIN discrete sizes rather than producing non-standard fractional diameters like `5.7 mm`.
