# Starter Prompt Gallery — Learn-by-Inspecting Mechanisms & CSWA/CSWP Labs

These 10 copy-paste prompts are designed to work with `swd-mcp v3.2` and the portable [`swd-engineering`](../../skills/swd-engineering/SKILL.md) skill.

## How to Use This Gallery Ethically

- **Study the feature tree, don't outsource your grade:** Use these prompts to generate parametric reference models inside SolidWorks, then drag the **Rollback Bar** feature-by-feature, inspect `Tools -> Equations`, examine mate hierarchies, and run `test_dof_wiggle` / `measure_pairwise_clearances` to learn *why* the geometry behaves the way it does.
- **Zero hardcoded recipes by design:** None of these prompts specify fastener sizes, bearing part numbers, fit tolerances, or printer clearances. Each prompt intentionally triggers `swd-engineering`'s **Grill-First** interview so the agent asks about scale, load, manufacturing process, material, and envelope *before* sketching.
- **Academic integrity:** Never submit AI-generated CAD as your own graded coursework or certification exam entry (CSWA/CSWP). Always disclose tool assistance where required and use the **Break-and-Modify Lab Challenge** on each model to verify genuine understanding.

---

## 1. Flanged Mounting Bracket

- **Academic Integrity Framing:** Ideal for practicing datum-first base features, fully defined sketches, gusset/rib reinforcement, and concentric bolt-pattern logic for CSWA part-modeling prep — rebuild from scratch afterward without looking.
- **Copy-Paste Prompt:**
  > I want to learn datum-first parametric bracket design in SolidWorks using `swd-mcp`. Help me design a flanged L-style mounting bracket with a stiffening gusset and mounting holes on both legs. Before sketching anything, grill me on the load direction and magnitude, mounting envelope, wall-load path, material, manufacturing process, and safety expectation, then propose a Global Variable equation spine and build it step by step so I can inspect the rollback tree.
- **Feature Tree Study Guide Checklist:**
  - [ ] Primary base sketch sits on a standard reference plane and shows `Fully Defined` (`inspect_sketch_status` / `GetConstrainedStatus == 3`).
  - [ ] Flange thickness, height, width, and hole offsets are driven by named Global Variables rather than hardcoded literals.
  - [ ] Gusset/rib connects both flanges cleanly with zero zero-thickness geometry.
  - [ ] All fillets/chamfers follow stress-relief and tool-radius reasoning rather than arbitrary corner radii.
  - [ ] `GetWhatsWrong` returns zero errors and `get_geometry_catalog` confirms outward-pointing planar normals.
- **Break-and-Modify Lab Challenge:**
  1. Double the vertical flange height via a Global Variable and rebuild — verify the gusset and hole pattern scale cleanly without flipping sketch relations.
  2. Suppress the gusset and compare bounding box/mass properties and `compare_visual_diff` before vs. after.

---

## 2. Spur Gear Pair

- **Academic Integrity Framing:** Use this to visualize involute tooth spacing, center-distance kinematics, and Gear Mate ratios rather than treating Toolbox gears as black boxes.
- **Copy-Paste Prompt:**
  > Guide me through building an educational two-gear meshing spur gear pair mounted on a rigid reference plate in SolidWorks via `swd-mcp`. Do not assume tooth counts, module, shaft sizes, or clearances — grill me first on desired speed/torque ratio, center-distance envelope, fabrication method, and operating speed/duty cycle, then research and verify the gear math before modeling native parametric parts and mating them so the teeth actually mesh smoothly.
- **Feature Tree Study Guide Checklist:**
  - [ ] Pitch circles are tangent (or explicitly accounted for) via equations linking module/DP, tooth count, and center distance.
  - [ ] Tooth profile uses a single cleanly constrained cut/sketch mirrored/patterned around a central axis.
  - [ ] Both shafts are fixed/constrained cleanly to the reference plate with only rotational DOF remaining on the gears.
  - [ ] A mechanical Gear Mate enforces the inverse ratio of tooth counts (check orientation/phase so teeth do not overlap).
  - [ ] `capture_motion_sweep` shows zero clash flags across multiple angular steps.
- **Break-and-Modify Lab Challenge:**
  1. Offset the base plate center distance slightly outward/inward in `Tools -> Equations`, rebuild, and inspect `measure_pairwise_clearances` between mating teeth.
  2. Reverse or suppress the Gear Mate and run `test_dof_wiggle` on the driven gear to observe which rotational DOF unlocks.

---

## 3. Planetary Gearbox

- **Academic Integrity Framing:** A classic multi-body kinematics exercise for exploring coaxial alignment, carrier geometry, sub-assembly decomposition, and epicyclic speed ratios (`sun`, `planets`, `ring`, `carrier`).
- **Copy-Paste Prompt:**
  > Walk me through designing a compact single-stage planetary gearbox (sun, equally spaced planets on a carrier, and ring gear) in SolidWorks through `swd-mcp` as a multi-part learning assembly. Grill me first on target reduction ratio, torque/input source, packaging envelope, manufacturing process, and whether this is a visual demonstrator or functional load-bearing build. Decompose into clean sub-assemblies and keep every equation linked to the epicyclic tooth-count feasibility check.
- **Feature Tree Study Guide Checklist:**
  - [ ] Epicyclic assembly condition checks (integer tooth count and equal planet spacing divisibility) are documented before modeling.
  - [ ] Carrier and ring/housing live in clean sub-assemblies (with flexible solving where needed) instead of a flat mate soup.
  - [ ] All rotating members share a common datum axis (`Right`/`Front`/axis reference) verified via `inspect_assembly_mates`.
  - [ ] Tooth phasing allows simultaneous meshing of all planets with both sun and ring gears.
  - [ ] Visual contact sheet + `capture_motion_sweep` confirm smooth rotation with zero interference warnings.
- **Break-and-Modify Lab Challenge:**
  1. Fix the ring gear and release the carrier, run `test_dof_wiggle` on the sun/carrier, then lock the carrier and free the ring gear to compare output behavior.
  2. Change one planet's angular placement deliberately in a working copy and run `measure_pairwise_clearances` to catch the tooth clash.

---

## 4. Geneva Drive Mechanism

- **Academic Integrity Framing:** Ideal for understanding intermittent-motion indexing, locking crescent clearances, and tangent/slot motion without crashing into dead-center singularity locks.
- **Copy-Paste Prompt:**
  > I want to study intermittent indexing kinematics by modeling a Geneva drive (drive crank with pin + locking crescent, slotted driven wheel, and base plate) in SolidWorks using `swd-mcp`. First interview me on number of stations/dwell ratio, target envelope, input speed/inertia, fabrication method, and clearance goals — do not guess dimensions. Derive the exact crank-to-wheel center distance and locking-arc geometry before building and mating the assembly.
- **Feature Tree Study Guide Checklist:**
  - [ ] Slot count, center distance, crank radius, and driven wheel outer radius are driven mathematically from the crank-pin entry tangency condition.
  - [ ] Locking crescent cutout matches the concave dwell arc on the driven wheel with explicit radial clearance.
  - [ ] Slot width accommodates the drive pin cleanly without binding at entry or exit.
  - [ ] Crank rotation shows smooth indexing during engagement and locked dwell during disengagement.
  - [ ] `capture_motion_sweep` spans at least one full entry-to-dwell transition with clash detection enabled.
- **Break-and-Modify Lab Challenge:**
  1. Slightly shorten the crank center distance in a working copy and run `capture_motion_sweep` to observe where interference first appears.
  2. Suppress the slot/cam or driver mate and run `test_dof_wiggle` on the driven wheel to verify its exact unconstrained rotational DOF.

---

## 5. Universal Joint (Cardan Joint)

- **Academic Integrity Framing:** Great for practicing two-axis intersecting rotations, cross-shaft (`spider`) coaxial mates, and non-uniform angular velocity transmission in flexible assemblies.
- **Copy-Paste Prompt:**
  > Help me build a learning model of a single Cardan universal joint (two yokes, cross spider, retaining hardware concept, and simple test frame) in SolidWorks via `swd-mcp`. Grill me first on max operating angle, torque/load expectation, shaft interface style, envelope size, and manufacturing method. Keep the frame angle adjustable so I can study input-to-output velocity ripple and interference limits.
- **Feature Tree Study Guide Checklist:**
  - [ ] Both yoke bore axes intersect accurately at the spider center point.
  - [ ] Cross-spider journal axes are strictly perpendicular (90 deg) and symmetric about the center datum.
  - [ ] Frame angle is controlled by a single named angle mate or Global Variable.
  - [ ] Rotating yoke ears maintain clearance against opposing yoke throats through the full operating angle range.
  - [ ] `test_dof_wiggle` confirms only the intended coupled rotation remains unlocked when input angle is unfixed.
- **Break-and-Modify Lab Challenge:**
  1. Step the joint operating angle upward in increments via `capture_motion_sweep` until yoke-to-yoke interference triggers — record the real geometric limit angle.
  2. Rotate one yoke's mate alignment by 180 deg in a working copy and inspect `assembly_diff` (`Transform2` delta) + `compare_side_by_side`.

---

## 6. Bench Vise

- **Academic Integrity Framing:** A benchmark CSWP-style multi-part assembly combining fixed base, sliding jaw, leadscrew actuation, guide ways, and wear/retention interfaces.
- **Copy-Paste Prompt:**
  > I want to learn multi-part mechanical assembly modeling by building a bench vise in SolidWorks using `swd-mcp` (fixed jaw body, sliding jaw, leadscrew/handle, and physical retention/guide interfaces). Grill me first on jaw opening capacity, clamping force class, mounting style, manufacturing process (e.g., cast/machined/printed demonstrator), and material expectations before planning the sub-assemblies and mates.
- **Feature Tree Study Guide Checklist:**
  - [ ] Fixed body acts as the grounded datum anchor (`IsFixed == True`); sliding jaw travels strictly along one linear guide axis.
  - [ ] Guide ways prevent pitch/yaw twisting (check remaining DOFs with `test_dof_wiggle`).
  - [ ] Leadscrew axial thrust shoulder and handle retention are modeled as physical mechanical interfaces — zero floating parts.
  - [ ] Jaw faces align parallel and close symmetrically at zero opening.
  - [ ] `inspect_assembly_mates` reports zero redundant or contradictory mates across both jaws and screw.
- **Break-and-Modify Lab Challenge:**
  1. Drive the jaw opening mate from closed to max opening using `capture_motion_sweep` and verify zero rear-collar clashes.
  2. Suppress one guide-way mate and run `test_dof_wiggle` on the sliding jaw to see which rotational/lateral DOF becomes unstable.

---

## 7. Pillow Block Bearing Housing

- **Academic Integrity Framing:** Strong practice for cast/machined symmetry, rib-to-boss blending, counterbored/slotted mounting feet, and precision bore-vs-housing fit verification.
- **Copy-Paste Prompt:**
  > Walk me through modeling a parametric split or solid pillow block bearing housing assembly (housing, mounting slots, seating shoulder, and placeholder/standard bearing concept) in SolidWorks with `swd-mcp`. Grill me first on shaft load & orientation, bearing style preference, base mounting pattern, manufacturing process, and material/corrosion environment before deriving seat geometry and tolerances.
- **Feature Tree Study Guide Checklist:**
  - [ ] Centerline height (`shaft axis to base plane`) is a single top-level Global Variable driving both boss and gussets.
  - [ ] Bearing pocket includes physical axial seating/retention geometry (shoulder, snap-ring groove concept, or cap interface).
  - [ ] Mounting foot slots/holes align symmetrically using mirror features referenced to standard mid-planes.
  - [ ] Wall thickness transitions and fillets pass DfM review (`render_dfam_heatmap` if printed, CNC checks via `check_fit_and_dfm` if machined).
  - [ ] Named functional faces (`SeatingFace`, `PivotBore` / bearing bore) make assembly mating deterministic.
- **Break-and-Modify Lab Challenge:**
  1. Raise the shaft centerline height Global Variable and inspect whether the stiffening ribs and base blend cleanly without `GetWhatsWrong` warnings.
  2. Run `render_dfam_heatmap` (`wall_thickness` and `overhang`) on a temporary export to spot thin webs or unsupported housing arches, then confirm temp files are deleted.

---

## 8. Slider-Crank Mechanism

- **Academic Integrity Framing:** The foundational four-link planar mechanism for validating loop-closure geometry, dead-center limits, and motion-sweep clash checks.
- **Copy-Paste Prompt:**
  > Help me build an educational inline or offset slider-crank mechanism (grounded frame with guide rail, crank, connecting rod, piston/slider, and wrist/crank pins) in SolidWorks via `swd-mcp`. Do not hardcode link lengths or pin diameters — grill me first on desired stroke, offset vs. inline layout, speed/load class, material/fabrication method, and packaging envelope. Build it so I can drive the crank angle smoothly through 360 degrees.
- **Feature Tree Study Guide Checklist:**
  - [ ] Rod-to-crank length ratio respects non-locking kinematics (verified mathematically before sketching).
  - [ ] Frame guide rail is grounded; crank rotates purely around one pin axis; slider translates purely along the rail axis.
  - [ ] Concentric pin mates keep every link layered on distinct axial offsets so crank, rod, and frame never pass through each other.
  - [ ] Single driving Angle Mate on the crank fully constrains the mechanism for sweep testing.
  - [ ] Full 360-degree `capture_motion_sweep` reports zero interference clashes at both TDC and BDC dead centers.
- **Break-and-Modify Lab Challenge:**
  1. In a working copy, shorten the connecting rod below the geometric crank-radius threshold and inspect SolidWorks mate solver errors (`GetWhatsWrong` / `inspect_assembly_mates`).
  2. Add a small lateral offset to the slider guide rail and compare peak angular sweep visual overlays via `compare_visual_diff`.

---

## 9. Parallel-Jaw Robotic Gripper

- **Academic Integrity Framing:** Excellent multi-linkage capstone exercise integrating symmetric four-bar pantograph arms, central actuator linkage, parallel jaw constraint, and workspace/pinch-clearance sweeps.
- **Copy-Paste Prompt:**
  > Guide me through designing a symmetric parallel-jaw robotic gripper mechanism in SolidWorks via `swd-mcp` (base mount, mirrored four-bar linkage arms, parallel jaws, and an actuation input concept). Grill me first on object size range & weight, gripping force/friction assumption, actuator type, robot wrist interface, envelope, and manufacturing method before locking the linkage math or creating parts.
- **Feature Tree Study Guide Checklist:**
  - [ ] Left and right four-bar linkages mirror cleanly about a shared mid-plane datum so both jaws travel symmetrically.
  - [ ] Opposite parallelogram links share equal center-to-center pivot equations (`Global Variables`) to guarantee jaws remain parallel.
  - [ ] Pin joints have axial stack-up clearance separating inner and outer links across full travel.
  - [ ] Actuation input drives both jaws smoothly without toggling through a singular straight-line lock.
  - [ ] `measure_pairwise_clearances` verifies open and closed jaw limits with zero arm-to-base collisions.
- **Break-and-Modify Lab Challenge:**
  1. Slightly break symmetry by altering one arm's link length in a working copy — observe how `GetWhatsWrong` and jaw angle drift reveal the overconstraint or non-parallelism immediately.
  2. Suppress one parallel-link mate and run `test_dof_wiggle` on a jaw pad to verify the exact rocking DOF introduced.

---

## 10. Adjustable Shaft-Collar Clamp

- **Academic Integrity Framing:** A focused CSWA/CSWP-ready exercise covering split-ring flexure slots, tangent-axis hole alignment, clamping-bolt load paths, and DfM slit/wall checks.
- **Copy-Paste Prompt:**
  > I want to learn split-clamp and flexural-relief CAD modeling by building an adjustable shaft-collar clamp in SolidWorks through `swd-mcp`. Grill me first on target shaft size/material, expected axial holding or torque load, adjustment frequency, fabrication process, and envelope restrictions before deriving the split width, clamping ear thickness, hole alignment, and fastener interface.
- **Feature Tree Study Guide Checklist:**
  - [ ] Bore center, split gap, and clamping ear bosses are cleanly parameterized and symmetric about the central datum plane.
  - [ ] Clamping bolt axis runs perpendicular to the split plane with sufficient outer ear edge distance and wrench/socket access (`audit_wrench_access` if exported).
  - [ ] One side of the split is modeled with a clear through/clearance geometry path and the opposing side with a physical clamping/nut-pocket/thread engagement concept.
  - [ ] Relief fillets eliminate sharp internal stress risers at the back of the split slot or flexure hinge.
  - [ ] `get_geometry_catalog` confirms accurate bore cylindrical face sense (`is_likely_hole == True`) and outward normals.
- **Break-and-Modify Lab Challenge:**
  1. Narrow or widen the split slot width via Global Variable and run `render_dfam_heatmap` (`wall_thickness`) to observe how the thin flexure web responds.
  2. Change the clamping ear edge offset closer to the outer silhouette and inspect `compare_side_by_side` + tool-access clearance.
