# Multi-Part Mechanisms, Master Skeletons & Assembly Takeover

## 1. Decomposing Large Multi-Part Mechanisms (BOM & Subsystems)
When designing articulated or multi-part assemblies (such as a folding chair linkage, a Festo SmartBird flapping-wing drive, a robotic gripper, or a multi-stage gearbox), never dump 15+ bodies into a flat unstructured feature pile:
1. **Separate `custom` Parts vs `cots_hardware`:** Identify which components are machined/printed/sheet-metal custom parts (frames, links, cranks, bellcranks, housings, ribs) versus off-the-shelf standard hardware (`cots_hardware`: ISO/DIN fasteners, dowel pins, flanged bushings, deep-groove ball bearings, spur/helical gears, retaining rings).
2. **Organize by Functional Subassemblies:** Group moving chains (e.g., *Ground Frame*, *Drive Crank & Gear Train*, *4-Bar Coupler & Rocker Linkage*, *Actuator/Motor Mount*) so each subassembly can be verified for DOF and interference independently before top-level mating.
3. **Topological Build Order:** Model grounded frame/datum components first, then shared drivetrain/pivot hardware, then driven links/rockers, and finally guards/covers/fasteners.

## 2. Shared Master Skeleton & Cross-Part Global Equations
To prevent cascading rebuild failures when an engineer changes a hinge pin diameter, link length, or gear center distance:
- **Top-Level Assembly Master Layout Sketch:** Create an unconsumed **Master Skeleton Sketch** on the top-level Assembly Origin (`Front` / `Top` planes) defining pivot centerlines, link lengths (`L_Crank`, `L_Coupler`, `L_Rocker`), gear pitch circle center distances (`CD_Gear = (m * (Z1 + Z2)) / 2`), and travel stops.
- **Cross-Part Global Variables (`equations.txt`):** Link part dimensions to a shared equation file or top-level Global Variables (`"D_Hinge_Pin"`, `"C_Gear_Distance"`, `"T_Link_Arm"`, `"Clearance_Slip"`).
  - Changing `"D_Hinge_Pin"` from `6.0 mm` to `8.0 mm` automatically updates the pin OD (`g6`), the clevis bore ID (`H7`), the bushing/bearing seat, and adjacent boss wall thickness (`>= 2.0 * D_Hinge_Pin`).
- **Explicit Interface & Mate Contract Table:** Document every `Part A <-> Part B` boundary before modeling: mate type (`REVOLUTE`, `CONCENTRIC`, `PLANAR_COINCIDENT`, `GEAR`, `RIGID`), ISO 286 fit or clearance (`H7/g6` sliding, `H7/p6` press, ISO 273 bolt clearance), axial endplay (`0.15–0.30 mm` thrust shim/washer gap), and lead-in chamfer (`0.5 mm x 45 deg`).

## 3. Pre-Made Complex Assembly Takeover & Mate-Conflict Resolution
When taking over an existing STEP assembly or live SolidWorks `.SLDASM` built by someone else:
1. **Build the Assembly Context Map First:** Extract every solid's bounding box, centroid, volume, adjacency contacts (`TOUCHING` vs `INTERFERING` vs `CLEARANCE`), recognized holes/axes, and coaxial hole pairs before making any edits.
2. **Audit Mates via Screw-Theory & Native `GetWhatsWrong` / `IMate2`:**
   - **Overdefined / Redundant Benign (`r > 0, residual ~ 0`):** E.g., two coaxial hinges or two parallel dowel pins on matching nominal pitch — replace one round hole with a tangential slot or relax secondary perpendicular rotations (`YELLOW`).
   - **Impossible / Contradictory (`r > 0, residual > eps`):** E.g., misaligned clevis ears or mismatched gear/hole center distances — pinpoint the conflicting mate, measure the delta, and update the Master Skeleton or part hole spacing (`RED`).
3. **Ripple-Effect Change Planning:** Before editing any single dimension (e.g., *"grow hinge pin to 8 mm"* or *"shift gear center distance +4 mm"*), trace all adjacent parts, coaxial hole pairs, mating hardware (`cots_hardware`), and active mates along the adjacency graph so every coupled interface updates together.
