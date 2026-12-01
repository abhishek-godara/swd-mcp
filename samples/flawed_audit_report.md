# Audit Report: `flawed_bracket_assembly.step`

- **Overall Status:** FAIL (RED violations present)
- **Summary:** 5 RED | 0 YELLOW | 1 GREEN

| Severity | Rule ID | Tier | Message | Face / Ref | Remediation |
|---|---|---|---|---|---|
| GREEN | `BREP-001` | Tier-B | All 2 solids passed OCCT B-Rep validity and trimesh watertightness checks. | - | - |
| RED | `ASM-INTERF-001` | Tier-B | Solid interference between 'solid_0' and 'solid_1': 7223.15 mm^3 overlap volume. | solid_0<->solid_1 | Adjust mate offsets or cut clearance relief to eliminate solid overlap. |
| RED | `ASM-FASTENER-001` | Tier-B | Coaxial empty fastener hole pair between p0 and p1 (Ø6.6 mm at (-28.0, 0.0, 12.0)) has no seated bolt/pin solid. | p0/p1@(-28.0,0.0) | Insert matching ISO metric fastener / dowel pin into coaxial hole pair. |
| RED | `ASM-FASTENER-001` | Tier-B | Coaxial empty fastener hole pair between p0 and p1 (Ø6.6 mm at (28.0, 0.0, 12.0)) has no seated bolt/pin solid. | p0/p1@(28.0,0.0) | Insert matching ISO metric fastener / dowel pin into coaxial hole pair. |
| RED | `DFM-CORNER-001` | Tier-A | Product 'p0' contains an unfilleted sharp internal pocket corner (20.0 x 16.0 mm, R=0); cannot be milled with a rotating endmill. | p0 | Add internal vertical corner fillets >= 3.90 mm (130% of R_tool=3.00 mm). |
| RED | `DFM-WALL-001` | Tier-B | Solid 'solid_0' has a thin wall of 0.600 mm (< 1.00 mm limit); risks clamp deflection and milling chatter. | solid_0 | Increase wall thickness to >= 1.00 mm or add stiffening ribs. |

## Metadata

- **solid_count:** `2`
- **total_interference_mm3:** `7223.152`
- **coaxial_empty_hole_pairs:** `2`
- **thin_wall_count:** `1`
- **sharp_pocket_count:** `1`
- **quiddity_features:** `{'p0': {'holes': 2, 'pockets': 1, 'blends': 0, 'fillets': 0, 'chamfers': 0, 'thin_wall_bodies': 0}, 'p1': {'holes': 2, 'pockets': 0, 'blends': 0, 'fillets': 0, 'chamfers': 0, 'thin_wall_bodies': 0}}`
- **mesh_checks:** `[{'label': 'solid_0', 'brep_valid': True, 'volume_mm3': 45258.913, 'mesh_watertight': True, 'mesh_volume_mm3': 45259.254}, {'label': 'solid_1', 'brep_valid': True, 'volume_mm3': 31452.609, 'mesh_watertight': True, 'mesh_volume_mm3': 31452.836}]`
