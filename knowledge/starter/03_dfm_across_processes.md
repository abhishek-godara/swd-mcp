# Design for Manufacturability (DFM) Across Manufacturing Processes

## 1. CNC Milling (3-Axis & 5-Axis)
- **Internal Vertical Corner Radii (130% Rule):** Rotating endmills cannot cut dead-sharp `R=0` internal pocket corners. Always size internal vertical corner fillets to at least `1.3 * (tool_diameter / 2)` (e.g., `R >= 3.9 mm` for a `6 mm` cutter) to prevent tool chatter and corner dwell marks.
- **Minimum Wall Thickness:** Keep machined aluminum (`6061-T6` / `7075-T6`) structural walls `>= 1.5 mm` (`>= 1.0 mm` absolute floor; `< 1.0 mm` risks clamp deflection and chatter) and engineering plastics (`Delrin/POM`, `PEEK`) `>= 2.0 mm`.
- **Hole Depth-to-Diameter (`L/D`) Ratio:** Standard DIN 338 jobber drills reliably achieve `L/D <= 4` cleanly; `4 < L/D <= 8` requires peck drilling and increases wander; `L/D > 10` requires gun-drilling or redesign.
- **Standard Drill Snapping:** Snap non-critical drilled holes to standard metric DIN 338 drill sizes (`3.3`, `4.2`, `5.0`, `6.6`, `6.8`, `8.5`, `10.2 mm`) and use ISO 273 clearance holes (`M3 -> 3.4 mm`, `M4 -> 4.5 mm`, `M5 -> 5.5 mm`, `M6 -> 6.6 mm`, `M8 -> 9.0 mm`).
- **Surface Coating Fit Trap (Type III Hardcoat Anodize):** Hardcoat anodizing (`25–50 um` total thickness) grows roughly **50% outward / 50% inward** into the aluminum substrate. A `25 um` per-side hardcoat shrinks a bore diameter by `~25 um` and grows a shaft OD by `~25 um`, turning an `H7/g6` sliding fit into interference unless pre-tank machining compensation is applied or bores are masked.

## 2. Additive Manufacturing / 3D Printing (FDM, SLA, SLS)
- **Minimum Wall & Feature Size:**
  - *FDM (`0.4 mm` nozzle):* Walls `>= 1.6 mm` (4 perimeters), minimum embossed detail `>= 0.8 mm`, horizontal overhangs `<= 45 deg` without supports.
  - *SLA / Resin:* Walls `>= 1.2 mm`, drain holes `>= 3.0 mm` on hollow enclosures to avoid cupped resin traps.
  - *SLS (PA12 Nylon):* Walls `>= 1.5 mm`, interlocking moving clearance `>= 0.4–0.5 mm` for print-in-place assemblies.
- **XY vs Z Clearance for Press/Sliding Fits:** 3D-printed vertical holes typically print slightly undersized due to layer stair-stepping and seam bulge; add `+0.2 mm` to `+0.3 mm` diametral clearance for slip fits or design for heat-set brass threaded inserts instead of direct plastic threads.
- **Orientation & Layer Shear:** Orient brackets and motor mounts so primary bending tension runs *along* XY layers rather than peeling Z-layer bonds.

## 3. Sheet Metal (`SolidWorks Sheet Metal`)
- **Uniform Gauge Thickness:** Use a single constant sheet gauge per body (e.g., `1.5 mm` or `2.0 mm` `5052-H32` / `304 SS` / `CRS`).
- **Minimum Bend Radius:** Keep internal bend radius `R_bend >= 1.0 * thickness` (`>= 1.5 * thickness` for `6061-T6` or high-strength steel to prevent outer-fiber cracking).
- **Hole-to-Bend Distance:** Place holes and slots at least `2.5 * thickness + R_bend` away from any bend tangent line so punching/laser holes do not distort into ovals during press-brake bending.
- **Bend Reliefs & Corner Hems:** Add rectangular/obround bend reliefs (`width >= thickness`, `depth >= thickness + R_bend`) wherever a flange meets an unbent edge.

## 4. Injection Molding
- **Uniform Nominal Wall Thickness:** Maintain consistent nominal wall (`1.5–3.0 mm` for ABS/PC/PA6) and transition thickness gradually (`<= 25%` change) to avoid sink marks and warp.
- **Rib & Boss Proportions:** Keep stiffening rib thickness at `50%–60%` of the adjacent nominal wall to prevent cosmetic sink marks on the A-surface; core out thick bosses.
- **Draft Angles:** Apply `>= 1.0 deg` draft on smooth exterior walls (`>= 2.0–3.0 deg` on textured faces and deep ribs) relative to the mold pull direction, and replace sharp `90 deg` internal corners with generous radii (`>= 0.5 * wall`) to reduce stress concentration and improve resin flow.
