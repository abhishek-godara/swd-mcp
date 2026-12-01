# SolidWorks Assembly Discipline, Mates & Verification Loop

## 1. Grounded Datum & Robust Mate Strategy
- **Fix One Primary Base Component:** Ground the main frame, stator housing, or base plate at the Assembly Origin (`Fixed`). Never float all parts or rely on mating to transient edge fillets.
- **Mate to Datums and Primary Features:** Prefer mating **Reference Planes**, **Axes**, and **Primary Cylindrical/Planar B-Rep Faces** over chamfered edges or split-line vertices.
- **Avoid Overconstraining Loops (Screw-Theory Awareness):**
  - A `Concentric` + `Planar Coincident` pair forms a **Revolute (Hinge)** with `4 + 3 = 7` constraint equations, `rank(Jc) = 5` (`M = 1` rotation DOF), and `r = 2` redundant equations.
  - Two parallel `Concentric` pins between two plates create `r = 3` redundant constraints. If nominal hole pitch matches (`residual ~ 0`), that is **Benign Geometric Redundancy (YELLOW)**—sensitive to tolerance stack-up unless one hole is slotted. If hole pitch differs by `0.5 mm` (`residual > eps`), that is an **Impossible Contradictory Mate (RED)** and triggers SolidWorks rebuild errors.
- **Leave Intentional Mechanism DOFs Clear:** Do not rigidly lock rotating shafts, hinges, or linkages unless locking a sub-state; verify true Screw-Theory mobility `M = 6(N - 1) - rank(Jc)`.

## 2. Hardware Completeness & Tool Accessibility
- **Never Leave Coaxial Empty Bolt Holes:** Every aligned mounting hole pair across mated plates should carry matching ISO/DIN hardware (fastener, washer, nut, or dowel pin).
- **Two-Stage Wrench & Socket Access Check:**
  - Verify axial socket/driver clearance (`~12.5 mm` OD for M6 socket) and radial hex-key swing arcs (`>= 60 deg` clear arc) **at install order** (`RED` if obstructed by permanent flanges/ribs at installation time).
  - Separately evaluate **final assembly / serviceability** (`YELLOW` if accessible at install order and obstructed only after a removable outer cover is fastened).

## 3. Closed-Loop Senior Verification Cycle
1. **Intent & Equations Check:** Confirm all critical `DEMAND` specs or log `assumed_default` values; check Suh FR-DP coupling (`UNCOUPLED` or `DECOUPLED`).
2. **Parametric / Solver Proof:** Run ISO 286 fit checks (including anodize offsets), ISO 273 clearance / DIN 338 drill snapping, and worst-case Z3 stack-up checks.
3. **STEP / B-Rep & DFM Audit:** Export STEP AP214/AP242 (preserving `swStepAP` user preference) and verify watertight B-Rep validity, `0.0 mm^3` interference, corner radii (`130%` rule), and wall thickness.
4. **Kinematics & Tool Access Audit:** Run Screw-Theory Jacobian SVD and two-stage OCCT wrench clearance checks before releasing drawings or manufacturing files.
5. **Live SolidWorks Health Check:** When SolidWorks is open, inspect `GetWhatsWrong` items via COM and resolve every rebuild error (`0` errors/warnings) before sign-off.
