# Assembly Auditing, Constraint & DOF Analysis, Assembly Sequence Planning, Semantic Hardware Detection, and Physics/Simulation Verification

> **Research Scope:** Pillar #3 of the Senior-Engineer CAD Copilot — taking rough, incomplete, or "broken" 3D CAD models and assemblies (SolidWorks / STEP / B-Rep) and deterministically + intelligently auditing everything wrong or missing for real-world kinematics, assembly feasibility, standard hardware, mechanical interfaces, and structural/thermal sanity.
>
> **Verification Standard:** All URLs, libraries, papers, APIs, and licenses below were directly observed in public documentation, repository metadata, or academic search results during this research pass. License incompatibilities (especially GPL/AGPL/CC-BY-NC-SA vs. permissive Apache-2.0/MIT/BSD) and commercial TOS boundaries are explicitly flagged.

---

## Executive Synthesis: Why Pure VLM / Naive CAD Auditing Fails (and the 4-Tier Audit Architecture)

Asking an LLM or Vision-Language Model (VLM) to eyeball screenshots of a CAD assembly misses internal interferences, micron-scale center-distance mismatches, helical gear hand errors, hidden fastener tool-access collisions, rank-deficient overconstraints, and missing retention grooves. Conversely, running full nonlinear FEA on an uncleaned 200-part STEP assembly takes minutes to hours and crashes on sliver faces.

A senior-engineer-level CAD auditing engine requires a **4-tier progressive pipeline** operating directly on B-Rep topology + Mate/Liaison Graphs + Lightweight Tessellations:

1. **Tier 1 — Mathematical Mate & Kinematic Audit (Milliseconds–Seconds):** Extract native mates (via SolidWorks COM API) or infer contact liaisons/STEP AP242 kinematics (`OCCT StepKinematics` / `JoinABLe`), build the constraint Jacobian $J_c$ and Liaison Graph, detect rank deficiency (overconstraints/redundancy), check closed kinematic loop consistency, and simulate mobility (`OndselSolver` / `MuJoCo` / `Pinocchio` / `PyChrono`).
2. **Tier 2 — Semantic Hardware & Interface Audit (Seconds):** Build an Attributed Adjacency Graph (`Analysis Situs` `asiAlgo_AAG` / `OCP`) over every solid in the assembly. Detect coaxial hole pairs missing bolts/nuts/washers/pins, direct shaft-to-bore contact missing bearings/bushings/keyways/DIN 471 circlips, bad gear meshing (center distance, module, **LH vs. RH helix hand**, bevel apex mismatch, rotational sweep clash, **missing thrust bearing support**), and missing DIN 76/509 reliefs and lead-in chamfers.
3. **Tier 3 — Assembly Sequence Planning (ASP) & Tool Accessibility Audit (Seconds–Minutes):** Build Directional/Non-Directional Blocking Graphs (DBG/NDBG) and AND/OR graphs; run assembly-by-disassembly (`Assemble Them All` / `ASAP` style SDF/convex collision + gravity stability checks via `CoACD` + `coal` + `OMPL`); cast ray/swept-cylinder + wrench-swing envelopes from every fastener head at **both** assembly-step time and final serviceability state.
4. **Tier 4 — Multi-Fidelity Structural, Thermal & Tolerance Sanity Audit (Milliseconds to Minutes):**
   - *Tier 4a (Instant Analytical):* Bolted-joint VDI 2230 checks (`BoltedJointCalculation`), ISO 286 fits (`isofits`), ISO 6336/AGMA gear checks (`python-gearbox`), cross-section & beam mechanics (`sectionproperties`, `anaStruct`), fatigue (`pylife`).
   - *Tier 4b (Neural Surrogates):* `GINO` (NVIDIA PhysicsNeMo), `Transolver`, `MeshGraphNets` trained on `SimJEB` / `DeepJEB++`.
   - *Tier 4c (Headless Automated FEA):* `Analysis Situs` defeaturing $\rightarrow$ `Gmsh` (`TET10`) $\rightarrow$ `CalculiX` / `FEniCSx` / `Elmer` / `Code_Aster` / `SfePy`, with mate-to-boundary-condition translation (`AutoFEA`).

---

## 1. Mathematical Mate, Screw Theory, & Kinematic Auditing

### 1.1 Theoretical Foundations: Screw Theory, Datum Flow Chains, and Jacobian Rank

#### Why Grübler-Kutzbach Mobility Fails
The classical Grübler-Kutzbach formula:
$$M = 6(N - 1 - j) + \sum_{i=1}^{j} f_i$$
assumes all joint constraints are **linearly independent**. In real mechanical CAD assemblies, it constantly predicts false lockups ($M \le 0$) on perfectly functional assemblies (e.g., a door hung on **two coaxial hinges**, a 4-bolt flange, a shaft supported by two collinear bearings, or classic overconstrained spatial mechanisms like Bennett or Sarrus linkages).

#### Screw Theory & Reciprocal Twist/Wrench Formulation
In Screw Theory (see Adams & Whitney 2001, *"Application of Screw Theory to Constraint Analysis of Assemblies Joined by Features"*, ASME *Journal of Mechanical Design*, Vol. 123(1), pp. 26–32, DOI: [10.1115/1.1343854](https://doi.org/10.1115/1.1343854) / [ASME Digital Collection](https://asmedigitalcollection.asme.org/mechanicaldesign/article/123/1/26/438363/Application-of-Screw-Theory-to-Constraint-Analysis); related motion-analysis manuscript on [ResearchGate](https://www.researchgate.net/publication/3811550_Application_of_screw_theory_to_motion_analysis_of_assemblies_of_rigid_parts); and Daniel E. Whitney's *Mechanical Assemblies: Their Design, Manufacture, and Role in Product Development*, Oxford University Press, 2004):

- **Infinitesimal Motion (Twist $\boldsymbol{\xi}$):** Represented in Plücker coordinates $\boldsymbol{\xi} = [\boldsymbol{\omega}; \mathbf{v}] \in \mathbb{R}^6$, spanning a body's permitted motion subspace.
- **Constraint Force/Moment (Wrench $\mathbf{w}$):** Represented in Plücker coordinates $\mathbf{w} = [\mathbf{f}; \boldsymbol{\tau}] \in \mathbb{R}^6$.
- **Reciprocity Condition:** A rigid body can move along twist $\boldsymbol{\xi}$ without violating a constraint wrench $\mathbf{w}$ iff they are reciprocal:
  $$\mathbf{w}^T \boldsymbol{\Pi} \boldsymbol{\xi} = \mathbf{f} \cdot \mathbf{v} + \boldsymbol{\tau} \cdot \boldsymbol{\omega} = 0$$
  (or $\mathbf{w} \cdot \boldsymbol{\xi} = 0$ depending on axis/ray coordinate ordering convention).
- **Mapping CAD Mates to Constraint Wrench Subspaces:**
  - *Planar Coincident:* Removes 1 translation (normal $\hat{n}$) + 2 rotations (in-plane axes) $\rightarrow$ 3 independent constraint wrenches (rank 3), leaving 3 DOF (2 in-plane translations + 1 normal rotation).
  - *Concentric (Cylindrical):* Removes 2 translations + 2 rotations perpendicular to axis $\hat{a}$ $\rightarrow$ 4 independent constraint wrenches (rank 4), leaving 2 DOF (axial slide + axial spin).
  - *Concentric + Planar Coincident (Revolute / Hinge):* $4 + 3 = 7$ constraint rows, but the 2 perpendicular rotations are **shared** by both mates! Combined rank is **5** (not 7), leaving 1 rotational DOF — and flagging 2 redundant constraint equations!
  - *Spherical / Ball (Point-Coincident):* Removes 3 translations (rank 3), leaving 3 rotations.
  - *Parallel / Perpendicular / Angle:* Removes 2 or 1 rotational DOFs depending on geometric definition.

#### Datum Flow Chains (DFC) & Constraint Jacobian Rank Diagnostics
From Whitney's *Datum Flow Chain* methodology and constraint Jacobian analysis:
1. Build the **Assembly Constraint Jacobian** $J_c(\mathbf{q}) \in \mathbb{R}^{m \times 6(N-1)}$, where each row is the spatial wrench/constraint gradient contributed by a single mate constraint equation and columns correspond to the $6$ generalized coordinates of each non-grounded body.
2. Compute the **Singular Value Decomposition (SVD)** or **rank-revealing QR with column pivoting**:
   - **True Instantaneous Mobility (DOF):**
     $$M_{\text{true}} = 6(N - 1) - \operatorname{rank}(J_c)$$
   - **Nullspace $\ker(J_c)$:** Every basis vector in the right nullspace (`scipy.linalg.null_space(Jc)`) directly reveals **exact unrestrained degrees of freedom** (e.g., an unintended spinning bolt, floating washer, or unconstrained translation of a subassembly).
   - **Redundant / Overconstrained Count:**
     $$r = m - \operatorname{rank}(J_c)$$
     If $r > 0$, perform QR pivoting or row-rank inspection on $J_c^T$ to pinpoint *which specific mate rows* are linearly dependent.
   - **Conflicting vs. Geometrically Redundant Overconstraints:** Evaluate the constraint residual norm $\|\boldsymbol{\Phi}(\mathbf{q})\|_2$ at the current CAD assembly configuration:
     - If $r > 0$ AND $\|\boldsymbol{\Phi}(\mathbf{q})\| \approx 0$ (within CAD tolerance, e.g., $10^{-6}$ m): **Benign / Geometric Redundancy** (e.g., two coaxial hinges aligned perfectly in nominal CAD — *warning*: flag as sensitive to manufacturing tolerances unless one hinge floats or uses oversized holes!).
     - If $\|\boldsymbol{\Phi}(\mathbf{q})\| > \epsilon$ OR Newton-Raphson fails to converge: **Impossible / Contradictory Mate** (e.g., mating two parallel holes whose center-to-center distances differ by 0.5 mm, or forcing non-orthogonal faces coincident).
   - **Kinematic Singularity Detection:** Track the smallest non-zero singular value $\sigma_{\min}(J_c)$ across motion increments; a sudden drop in $\sigma_{\min}$ or rank jump indicates toggle lockup or dead-center bifurcation.

#### Kinematic Loop Closure Checking
1. Represent parts as nodes $V$ and mates/joints as undirected edges $E$ in a NetworkX multigraph.
2. Extract a **minimum cycle basis** (`nx.cycle_basis` or fundamental cycles relative to a spanning tree from the grounded/fixed base part).
3. For every independent closed loop $C = (e_1, e_2, \dots, e_k)$:
   - Check SE(3) loop holonomy: $\prod_{i=1}^{k} T_{e_i}(\mathbf{q}) = I_{4 \times 4}$.
   - Check loop mobility via screw-space intersection/union rather than global Grübler-Kutzbach (a 4-bar planar linkage has $N=4, j=4$ revolute joints; global GK predicts $6(3-4)+4 = -2$ [locked!], whereas planar-subspace/Jacobian rank correctly gives $M = 1$).
   - Flag **accidental kinematic lockups** (e.g., adding a rigid bracket across a moving linkage or adding a second non-coaxial pin to a rotating lever).

---

### 1.2 Mate Extraction Bridges: SolidWorks API vs. STEP AP242 & Neutral B-Rep Inference

> **Critical Architectural Finding:** Exporting an assembly from SolidWorks to **STEP (even STEP AP242)** **LOSES** all native assembly mates (`Coincident`, `Concentric`, `Distance`, `Gear`, `Cam`, etc.) and motion studies! SolidWorks STEP AP242 export preserves the assembly product hierarchy, 3D world placement transforms, B-Rep geometry, and semantic PMI/MBD (if enabled), **not** parametric mates (`IMate2`).

Therefore, an industrial-grade auditing system needs a **Dual-Path Ingestion Strategy**:

1. **Path A — Live SolidWorks COM / .NET API Inspection (Native Intelligence Preserved):**
   - Traverse the FeatureManager tree (`IFeature` $\rightarrow$ `MateGroup` $\rightarrow$ `IMate2` $\rightarrow$ `IMateEntity2` and `IMateEntity2::ReferenceComponent`) to extract exact mate types, alignment flags, distance/angle values, and mated B-Rep faces/edges/axes.
   - Query native SolidWorks diagnostics before doing redundant work:
     - Mate error statuses (*Not Satisfied*, *Overdefined*, *Dangling*) via feature suppression/error flags and **MateXpert** diagnostics.
     - **`IInterferenceDetectionMgr`** and **`ICollisionDetection`** for static overlaps and dynamic swept clashes inside an active SolidWorks session.
     - **`AssemblyXpert`** metrics (component counts, mate load, subassembly depth).
2. **Path B — Neutral STEP / STEP AP242 / Dumb B-Rep Ingestion:**
   - **ISO 10303-242 (STEP AP242) + ISO 10303-105 (Kinematics):** OpenCASCADE (`OCCT 7.6.0+`) includes the `StepKinematics` module inside `TKDESTEP` (`StepKinematics_RevolutePair`, `StepKinematics_CylindricalPair`, `StepKinematics_PrismaticPair`, etc.) to parse kinematic structures exported by high-end systems like CATIA or NX.
   - **NIST STEP File Analyzer and Viewer (`SFA`):** [https://github.com/usnistgov/SFA](https://github.com/usnistgov/SFA) (U.S. Federal Government work under 17 U.S.C. § 105 — public domain in the US, royalty-free worldwide). Parses ISO 10303 STEP files including AP242 PMI, validation properties, assembly trees, and kinematics into structured spreadsheets/reports for automated auditing.
   - **Geometric Mate Reconstruction (When Mates Are Stripped):** When given a raw STEP assembly with no mate graph, reconstruct implied mates/liaisons automatically via:
     - B-Rep face-pair proximity (`BRepExtrema_DistShapeShape < tol`), normal anti-parallelism (planar contact), and coaxial cylinder alignment (cylindrical/revolute pairs).
     - Learned B-Rep joint prediction: **`JoinABLe`** ([https://github.com/AutodeskAILab/JoinABLe](https://github.com/AutodeskAILab/JoinABLe), CVPR 2022, uses Fusion 360 Gallery Dataset — *non-commercial research license*), **`AutoMate`** (`deGravity/automate`, MIT code, SIGGRAPH Asia 2021 — *caveat: relies on OpenCASCADE plus proprietary Parasolid `.x_t` dataset/extensions*), and **Vergez, Polette & Pernot (2024)** *"Interface-Based Search and Automatic Reassembly of CAD Models for Database Expansion and Model Reuse"* (*Computer-Aided Design*, 2024 — slot-hashing + collision-free kinematic solver).

---

### 1.3 Open-Source Constraint & Multibody Kinematic Solvers Comparison

| Solver / Library | Repository / Source | License | Formulation & Strengths for Auditing | Closed Loops & Redundancy Handling |
| :--- | :--- | :--- | :--- | :--- |
| **OndselSolver** | [github.com/Ondsel-Development/OndselSolver](https://github.com/Ondsel-Development/OndselSolver) | **LGPL-2.1** | C++ multibody dynamics & 3D assembly constraint solver (powers FreeCAD's modern Assembly workbench). Solves nonlinear position/velocity constraints & motion drivers. | Evaluates Jacobian rank deficiency (SVD/QR) to isolate dependent/redundant constraints rather than crashing. |
| **PlaneGCS** | Extracted from FreeCAD Sketcher (e.g., CadQuery / Python / WASM forks) | **LGPL-2.1-or-later** | 2D sketch geometric constraint solver (DogLeg, Levenberg-Marquardt, BFGS). | Reports conflicting/redundant 2D constraints and remaining DOF. |
| **SolveSpace (`libslvs` / `py-slvs`)** | [github.com/realthunder/slvs_py](https://github.com/realthunder/slvs_py) / [pypi.org/project/py-slvs/](https://pypi.org/project/py-slvs/) *(Note: `KmolYuan/python-solvespace` is deprecated in favor of `KmolYuan/pyslvs` which is **AGPL-3.0+**)* | **GPL-3.0** *(Watch copyleft!)* | 2D/3D parametric constraint solver using Newton-Raphson + QR/rank analysis on entity parameters. Exposes `.dof()` and `sys.failures()`. | Explicitly highlights conflicting constraint handles and computes exact DOF count. |
| **Pinocchio** | [github.com/stack-of-tasks/pinocchio](https://github.com/stack-of-tasks/pinocchio) | **BSD-2 / BSD-3-Clause** | Ultra-fast C++/Python rigid-body dynamics with analytical derivatives; pairs seamlessly with `coal` for collision. | Modern versions support **closed kinematic loops** and contact constraints with friction cones. |
| **MuJoCo** | [github.com/google-deepmind/mujoco](https://github.com/google-deepmind/mujoco) | **Apache-2.0** | Hybrid reduced/maximal coordinate physics engine; MJCF XML; fast contact + constraint solver. | Handles closed loops and gear/transmission couplings via `<equality>` tags (`connect`, `weld`, `joint`, `tendon`). |
| **Project Chrono (`PyChrono`)** | [github.com/projectchrono/chrono](https://github.com/projectchrono/chrono) | **BSD-3-Clause** | Heavy-duty C++/Python DAE multibody + FEA + granular physics; includes OpenCASCADE STEP/CAD module. | Native closed loops via Lagrange multipliers + specialized **`ChLinkMateGear` / `ChLinkGear`**, planetary, and cam constraints. |
| **Exudyn** | [github.com/jgerstmayr/EXUDYN](https://github.com/jgerstmayr/EXUDYN) | **Exudyn General License** *(Check `LICENSE.txt`)* | C++/Python flexible multibody dynamics (rigid + ANCF / geometrically exact beams). | Strong closed-loop, gear, and algebraic constraint equation handling with redundant-constraint diagnostics. |
| **Drake** | [github.com/RobotLocomotion/drake](https://github.com/RobotLocomotion/drake) | **BSD-3-Clause** | `MultibodyPlant` + `SceneGraph`; **`HydroelasticContact`** gives smooth pressure-field contact patches instead of brittle point contacts. | Supports loop closure constraints and rigorous optimization/verification tooling. |
| **OpenSim / Simbody** | [github.com/opensim-org/opensim-core](https://github.com/opensim-org/opensim-core) / `simbody/simbody` | **Apache-2.0** | Mobilizer-based multibody coordinates (Simbody) + loop closure constraints. | Mature closed-loop constraint enforcement + residual checking. |
| **MBDyn** | [public.gitlab.polimi.it/DAER/mbdyn](https://public.gitlab.polimi.it/DAER/mbdyn) | **GPL-2.0-or-later** | General-purpose DAE multibody dynamics solver (rigid/flexible/control). | Supports redundant constraint elimination and nonlinear loop mechanisms. |
| **PyBullet** | `bulletphysics/bullet3` | **Zlib** | Fast rigid-body simulation & collision queries (`createConstraint`, `getContactPoints`). | Supports closed loops via point-to-point/fixed `createConstraint` (though softer/penalty-tuned than Chrono/Drake). |
| **SymPy `physics.mechanics`** | `sympy/sympy` | **BSD-3-Clause** | Symbolic Kane's & Lagrange's equations; exact symbolic Jacobian rank & singularity checks. | Best for symbolic verification of small linkage topologies (4-bars, Stewart platforms). |
| **ModernRobotics / SpatialMath / CasADi** | [github.com/NxRLab/ModernRobotics](https://github.com/NxRLab/ModernRobotics) / [github.com/petercorke/spatialmath-python](https://github.com/petercorke/spatialmath-python) / `casadi/casadi` | **MIT** (`ModernRobotics`, `spatialmath-python`), **LGPL-3.0+** (`CasADi`) | Screw theory, $SE(3)$ exponentials, Plücker twists/wrenches, nonlinear kinematics optimization. | Ideal lightweight foundation for custom Screw-Theory Jacobian rank auditors in pure Python without GPL restrictions. |
| **Genesis** | [github.com/Genesis-Embodied-AI/genesis-world](https://github.com/Genesis-Embodied-AI/genesis-world) | **Apache-2.0** | GPU-accelerated unified multi-physics robotics simulation platform. | Useful for massively parallel physical insertion/stability rollouts. |

> **License Strategy Note:** For a commercializable or permissive-license SolidWorks/Python backend, build the Screw-Theory Jacobian auditor on `NumPy`/`SciPy` + `spatialmath-python` (MIT) + `OndselSolver` (LGPL-2.1) or `PyChrono`/`Pinocchio` (BSD-3-Clause), and avoid linking `SolveSpace`/`libslvs`/`MBDyn` in-process unless GPLv3 compatibility is acceptable (or run them strictly as isolated external CLI/IPC subprocesses if allowed by your distribution model — verify with legal counsel).

---

## 2. "Can This Actually Be Assembled?" (Assembly Sequence Planning & Tool Accessibility)

A CAD model frequently satisfies static interference checks (`0 mm³` overlap in the final state) yet is **physically impossible to assemble** (e.g., an internal retaining ring trapped behind a stepped bore smaller than its uncompressed OD, a bolt captured inside a pocket shorter than the bolt shank, or a subassembly that falls apart under gravity before fasteners are installed).

### 2.1 Classical Graph Frameworks: Liaisons, AND/OR, DBG, and NDBG

1. **Liaison Graph (Bourjault, 1984):** Undirected graph $G_L = (V, E)$ where vertices $V$ are parts and edges $E$ represent physical contacts, fits, or fastener connections extracted from B-Rep proximity ($d \le \epsilon_{\text{contact}}$).
2. **AND/OR Graph (Homem de Mello & Sanderson, 1990/1991):** Compactly encodes all valid assembly/disassembly plans via recursive graph cut-sets on $G_L$:
   - **OR nodes:** Alternative ways to partition an assembly $S$ into two subassemblies $(S_1, S_2)$.
   - **AND nodes:** Both subassemblies $S_1$ and $S_2$ must be independently assemblable and mutually joinable without collision.
3. **Directional Blocking Graph — DBG(d) & Non-Directional Blocking Graph — NDBG (Wilson & Latombe, 1994):**
   - For a given translational/infinitesimal motion direction $\mathbf{d} \in S^2$, **DBG($\mathbf{d}$)** is a directed graph where edge $A \to B$ means part $B$ blocks part $A$ from moving in direction $\mathbf{d}$. A subassembly $S_1$ can separate from $S \setminus S_1$ along $\mathbf{d}$ iff there are **no outgoing edges** from $S_1$ to $S \setminus S_1$ in DBG($\mathbf{d}$).
   - **NDBG:** Because $S^2$ is continuous, local face contact normals (planar/cylindrical constraints) partition the sphere $S^2$ into a finite arrangement of spherical cells inside which the blocking graph DBG($\mathbf{d}$) is **qualitatively invariant**. Evaluating one representative direction per cell solves infinite-direction disassembly combinatorially!

### 2.2 Physics-Based & GNN Assembly Sequence Planning (Modern Breadcrumbs)

Classical NDBG only checks **infinitesimal rigid translations** and fails on helical screw threads, flexible snap-fits, multi-step curved extraction paths, and gravity stability. Modern robotics/CAD research solves this via **Assembly-by-Disassembly**:

- **Assemble Them All: Physics-Based Planning for Generalizable Assembly by Disassembly** (Tian et al., MIT CSAIL / Autodesk Research / Texas A&M — SIGGRAPH Asia 2022, [arXiv:2211.03977](https://arxiv.org/abs/2211.03977), [github.com/yunshengtian/Assemble-Them-All](https://github.com/yunshengtian/Assemble-Them-All), **MIT License** for code; derived dataset uses Fusion 360 Gallery terms):
  - Reverses physically simulated disassembly trajectories to discover valid assembly paths without searching giant $C$-space trees blindly.
  - Uses a **Signed Distance Field (SDF)** rigid-body physics simulator that accurately models **helical screw threads** and tight clearance fits where convex-hull approximations fail.
- **ASAP: Automated Sequence Planning for Complex Robotic Assembly with Physical Feasibility** (Tian et al., ICRA 2024, [github.com/yunshengtian/ASAP](https://github.com/yunshengtian/ASAP), **MIT License**):
  - Combines **Graph Neural Networks (GNNs)** + tree search with physics-based **gravity & fixture stability checks**. Catches assemblies where intermediate subassemblies topple or separate before fasteners are inserted!
- **`PyCAALP`** ([github.com/TUM-utg/PyCAALP](https://github.com/TUM-utg/PyCAALP), **MIT License**): Python Computer-Aided Assembly and Line Planning using Mixed-Integer Programming (MIP) + geometric/kinematic collision feasibility.
- **`ORASP-Code`** ([github.com/labicon/ORASP-Code](https://github.com/labicon/ORASP-Code), **MIT License**): Sequential decision-making robotic assembly sequence planning using Python, NetworkX, and PyTorch.

### 2.3 Collision-Free Path Planning, Convex Decomposition, & Swept Volumes

To verify that part $P$ (or a fastener of length $L$) can actually travel from outside the assembly to its mated pose $T_{\text{goal}}$:

| Component | Recommended Library | Repo / Source | License | Technical Role & Watch-outs |
| :--- | :--- | :--- | :--- | :--- |
| **Convex Decomposition** | **CoACD** | [github.com/SarahWeiii/CoACD](https://github.com/SarahWeiii/CoACD) | **MIT** | Superior to older **V-HACD** (`kmammou/v-hacd`, BSD-3-Clause) at preserving concave holes, slots, and pockets needed for insertion path checks. |
| **Collision & CCD** | **Coal** (formerly `hpp-fcl`) | `coal-library/coal` | **BSD-2-Clause** | Fast BVH collision, exact signed distance, and **Continuous Collision Detection (CCD)** with Python `nanobind` bindings. |
| **Path Planning** | **OMPL** | `ompl/ompl` | **BSD-3-Clause** | Sampling-based `RRTConnect`, `PRM`, `BIT*` over $SE(3)$ configuration space coupled with `coal` validity checker. |
| **GPU Raycast / BVH** | **NVIDIA Warp** | `NVIDIA/warp` | **Apache-2.0** | GPU-accelerated BVH mesh queries, raycasting, and collision across dense assemblies in milliseconds. |
| **Mesh / Ray Ops** | **trimesh** / **FCPW** | `mikedh/trimesh`, `rohan-sawhney/fcpw` | **MIT** | `trimesh` for quick watertight mesh + Embree ray intersections; `fcpw` for ultra-fast closest-point/ray queries. |
| **Exact Swept Volumes** | **Swept Volumes via Spacetime Numerical Continuation** / **gpytoolbox** / **libigl** | `sgsellan/swept-volumes` (SIGGRAPH 2021), `libigl/libigl` | **MIT** *(Note: repo cites 2021 Adobe pending US patent!)* / **MPL-2.0** (`libigl`) | Generates exact 3D boundary of swept tool/part motion; check Adobe patent notice before commercial deployment. |
| **Minkowski Sums** | **CGAL 3D Minkowski Sum & Nef Polyhedra** | `CGAL/cgal` | **GPL-3.0+** or Commercial | Exact $C$-space obstacle inflation $B \oplus (-A)$, but **GPLv3+** forces copyleft unless GeometryFactory commercial license is purchased. |

---

### 2.4 Fastener & Tool Accessibility Auditing (Raycasting, Visibility Cones & Wrench Swing)

**The Classic Engineering Trap:** A bolt is modeled with 0 mm collision in CAD, and even inserts freely along its axis—until a technician tries to put a 3/8" socket + ratchet or an Allen L-key on the head and slams into a flange or cooling fin 5 mm away.

#### Geometric Theory (CAD Literature)
- **Spyridi & Requicha** established **Local Accessibility Cones (LAC)** (obstructions from the immediate feature pocket/counterbore) vs. **Global Accessibility Cones (GAC)** (obstructions from the entire assembly) using Gauss Maps and Minkowski sums.
- **Spitz & Requicha / Kang & Suh / Morimoto & Inui** map blocked approach directions onto **Binary Spherical Maps (BSM)** via raycasting or GPU depth-buffer projections.
- Modern modular CAD research couples **tool AABBs/swept envelopes** with **non-homogeneous GACs** to evaluate ratchet/wrench swivel arcs cleanly.
- *Commercial Benchmark (Public Docs):* **HCL DFMPro** explicitly includes assembly-level rules for fastener clearance, hole alignment, and tool accessibility (socket/driver/wrench reach), whereas **SolidWorks DFMXpress** only handles basic single-part machining rules and **does not** audit assembly tool access.

#### Exact Implementation Algorithm for STEP / SolidWorks Assemblies
1. **Locate Every Fastener & Drive Type:**
   - Identify bolt/screw/nut solids (via SolidWorks Toolbox metadata, `cq_warehouse` tags, or B-Rep fastener classification — see Section 3.1).
   - Extract the **drive center point** $\mathbf{p}_0$, **approach axis** $+\hat{\mathbf{a}}$ (outward from head/nut face), head diameter $d_h$, and socket/hex across-flats size $s$ (e.g., M6 SHCS $\rightarrow s=5\text{ mm}$ hex, $d_h = 10\text{ mm}$; M6 hex bolt $\rightarrow s=10\text{ mm}$).
2. **Instantiate Parametric Tool Envelopes (Standard Dimensions):**
   - **Axial Bit / Driver / Socket Envelope:** Cylinder of radius $R_{\text{tool}}$ (e.g., power bit holder / socket OD $\approx 12\text{–}14\text{ mm}$ for M6, torque screwdriver $\approx 35\text{–}45\text{ mm}$ OD $\times 150+\text{ mm}$ deep) starting at $\mathbf{p}_0$ and extending along $+\hat{\mathbf{a}}$ by $L_{\text{driver}}$, plus insertion travel $L_{\text{shank}}$ if the bolt must drop in axially!
   - **Hex Key (L-Key) / Ratchet / Open-End Wrench Lateral Swing Envelope:**
     - Axial engagement height $h_{\text{head}}$ + radial handle arm $R_{\text{arm}}$ swept through minimum swing sector $\Delta\theta \ge 30^\circ\text{–}60^\circ$ (or $\ge 15^\circ$ incremental flip for 12-point/open-end wrench; $\pm 25^\circ$ conical clearance for ball-end hex drivers).
   - **Human Finger / Pinch Zone (Hand-Tightened Thumbscrews/Nuts/Clips):** Cylinder/capsule envelope ($\varnothing 20\text{–}25\text{ mm}$ finger tip + approach corridor).
3. **Evaluate Clearance in Two Assembly States (Eliminates False Positives!):**
   - **Installation-State Check:** Using the ASP order from Section 2.1, test collision against only parts $P_{\text{installed}}$ already present when fastener $F_i$ is installed! *(Prevents falsely flagging an internal motor-mount bolt just because an outer housing lid is bolted on 3 steps later.)*
   - **Serviceability-State Check:** Test collision against the **full** assembly; if blocked only by removable covers, mark *"Accessible for assembly; requires cover removal for service"* rather than *"Impossible to assemble."*
4. **Fast Geometric Execution:**
   - Run broad-phase **raycast bundle** (`trimesh` / `NVIDIA Warp` / `fcpw`) on a dense circular disk of rays parallel to $+\hat{\mathbf{a}}$ out to $L_{\text{tool}}$.
   - For radial wrenches, boolean/collision-check the $30^\circ\text{–}60^\circ$ angular sweep wedges (`coal` or `BRepAlgoAPI_Common`) at $5^\circ$ increments around $360^\circ$ to verify at least one contiguous collision-free swing sector $\ge \Delta\theta_{\min}$ exists.

---

## 3. Detecting Missing Hardware & Bad Mechanical Interfaces

### 3.1 B-Rep & Mesh Feature Recognition Stack

To perform semantic checks on arbitrary "dumb" STEP files (imported from vendors, students, or Grabcad/Thingiverse), the system first recovers mechanical features:

- **Analysis Situs** ([analysissitus.org](https://analysissitus.org/) | [gitlab.com/ssv/AnalysisSitus](https://gitlab.com/ssv/AnalysisSitus), **BSD-3-Clause**, built on **OCCT**):
  - Constructs an **Attributed Adjacency Graph (`asiAlgo_AAG`)**: nodes = B-Rep faces (surface type, area, normal, curvature); edges = shared topological edges (convex/concave dihedral angles).
  - Ships built-in rule/graph recognizers: **`asiAlgo_RecognizeDrillHoles`** (drilled, stepped, counterbored, countersunk, blind/through holes with exact axes and depths), **`asiAlgo_RecognizeShafts`** (external cylindrical shafts/protrusions), and blend/fillet chains.
  - Serializes AAGs to JSON/binary for Python/ML pipelines.
- **AAGNet** (`whjdark/AAGNet`, **MIT License**, *Robotics and Computer-Integrated Manufacturing*, Vol. 86, 102661, 2024): Geometric AAG GNN performing multi-task semantic segmentation, intersecting feature **instance segmentation**, and bottom-face segmentation (`MFCAD`, `MFCAD++`, `MFInstSeg`).
- **UV-Net** ([github.com/AutodeskAILab/UV-Net](https://github.com/AutodeskAILab/UV-Net), [arXiv:2006.10211](https://arxiv.org/abs/2006.10211), **MIT License**, CVPR 2021): Samples 2D $(U, V)$ surface grids + adjacency graph.
- **BRepNet** ([github.com/AutodeskAILab/BRepNet](https://github.com/AutodeskAILab/BRepNet), [arXiv:2104.00706](https://arxiv.org/abs/2104.00706), **CC BY-NC-SA 4.0** — *warning: non-commercial share-alike!*): Topological message passing over oriented coedges.
- **Mechanical Components Benchmark (`MCB`)** ([github.com/stnoah1/mcb](https://github.com/stnoah1/mcb), **MIT License**): Annotated dataset for classifying standard hardware (gears, bearings, bolts, nuts, springs, retaining rings).
- **Tessellated Fastener Detection:** Rafibakhsh, Huang & Campbell (2018), *"Automatic Detection of Fasteners From Tessellated Mechanical Assembly Models"*, ASME *JCISE* — introduces **Projected Thread Detectors (PTD)** and **Helix Detectors (HD)** to classify bolts/screws/nuts even on pure STL/mesh models without B-Rep feature trees.

---

### 3.2 Audit Algorithm A: Missing Fasteners, Washers, Nuts, & Dowel Pins

Given solids $\{S_1, \dots, S_n\}$ in a STEP assembly:

1. **Extract Concave Cylindrical Holes:**
   - Using `asiAlgo_RecognizeDrillHoles` or `OCCT` (`TopExp_Explorer` on `TopAbs_FACE` with `GeomAbs_Cylinder`, verifying inward material curvature via face orientation `TopAbs_REVERSED` vs `TopAbs_FORWARD` and local solid normal).
   - Record `(solid_id, axis_origin, axis_dir, diameter, z_min, z_max, has_counterbore, has_countersink)`.
2. **Cluster Coaxial Holes Across Mating Interfaces:**
   - Group holes on distinct solids where $|\hat{\mathbf{a}}_1 \cdot \hat{\mathbf{a}}_2| > \cos(1^\circ)$, axis-to-axis lateral offset $< 0.25\text{ mm}$ (or radial clearance), and mating planar faces touch or have a gap $\le t_{\text{washer}} + \epsilon$.
3. **Verify Hole Diameter Standards (ISO 273 & Tap Drills):**
   - Compare hole diameters against **ISO 273** clearance standards:
     - E.g. M3 (`3.2` fine / `3.4` med / `3.6` coarse), M4 (`4.3 / 4.5 / 4.8`), M5 (`5.3 / 5.5 / 5.8`), M6 (`6.4 / 6.6 / 7.0`), M8 (`8.4 / 9.0 / 10.0`), M10 (`10.5 / 11.0 / 12.0`), M12 (`13.0 / 13.5 / 14.5`) [mm].
   - If Part A has an ISO 273 clearance hole (or counterbore/countersink) and Part B has a coaxial hole matching a **tap drill** diameter (e.g., $\varnothing 5.0\text{ mm}$ for M6 $\times 1.0$) or matching clearance hole:
     - **Check Occupancy:** Intersect the coaxial cylindrical volume with all *other* solids $S_k \notin \{S_A, S_B\}$ (`BRepExtrema_DistShapeShape` or axial ray sampling).
     - **Flag 1 — Empty Aligned Hole Pair:** Zero solid occupies the coaxial hole pair $\rightarrow$ **Missing Screw/Bolt or Dowel Pin**! (Also check if **SolidWorks Hole Series** / pattern has 3 of 4 bolts populated.)
     - **Flag 2 — Countersink/Counterbore Mismatch:** E.g., flat-head screw in cylindrical counterbore, or socket-head cap screw in $90^\circ$ countersink, or shallow counterbore leaving head proud.
4. **Check Fastener Termination (Missing Nut / Insufficient Thread Engagement):**
   - If a bolt occupies Part A (clearance) and Part B (clearance, i.e., $D_B > d_{\text{major}}$) and the bolt shank ends *without* an enclosing nut solid or PEM clinch nut on the exit face $\rightarrow$ **Flag: Missing Nut / Unthreaded Exit Hole**.
   - If Part B is tapped (or hole diameter $\le d_{\text{tap}} + 0.1\text{ mm}$): check thread engagement length $L_e$ against material rule-of-thumb ($L_e \ge 1.0 D$ steel, $1.5 D$ cast iron/brass, $2.0 D$ aluminum/plastics) and verify tip clearance to blind hole bottom (thread relief/runout).
5. **Check Missing Washers:**
   - Check for a thin annular solid between the bolt head bearing plane and Part A top face (or under hex nut on exit). Flag missing washer when:
     - Top hole is a **slotted hole** (`slot` feature in `asiAlgo_AAG`),
     - Top hole is **ISO 273 Coarse** or oversized,
     - Part material (from STEP/SolidWorks material property) is **aluminum, composite, or polymer** under high clamp load (galling/embedment risk).
6. **Check Precision Dowel Pins:**
   - Coaxial precision unthreaded blind/through holes across flat locating surfaces with zero bolt head/counterbore $\rightarrow$ classify as dowel-pin pair. Flag if empty, OR if **$\ge 3$ dowel pins** exist on a single rigid planar interface (classic kinematic overconstraint unless diamond/round pin geometry is used!).

---

### 3.3 Audit Algorithm B: Shaft-to-Bore Contact (Bearings, Bushings, Axial Retention, Torque Transfer)

1. **Detect Shaft-to-Bore Pairs:** Match convex cylinder face on Solid A (shaft, radius $r_s$) with concave cylinder face on Solid B (bore, radius $r_b$) sharing coaxial axes and overlapping axial intervals $[z_{\min}, z_{\max}]$.
2. **Fit & Bearing/Bushing Audit:**
   - Query ISO 286 tolerance zone calculations using **`isofits`** ([github.com/parkergreene/isofits](https://github.com/parkergreene/isofits) | [pypi.org/project/isofits/](https://pypi.org/project/isofits/), **MIT License**) if PMI/tolerance metadata is attached, or check geometric radial clearance $\Delta r = r_b - r_s$.
   - Cross-check kinematic intent (if Revolute/Cylindrical mate exists, or if Solid B is a pulley/gear/wheel/housing):
     - **Flag — Direct Metal-on-Metal Rotary Sliding:** Shaft touches housing bore directly ($\Delta r \approx 0$) with relative rotation and **no intermediate bearing or bronze/polymer sleeve bushing solid**!
3. **Axial Retention Audit (Shoulder / Circlip / Spacer Check):**
   - For every bearing, gear, or pulley mounted on a shaft segment $[z_1, z_2]$:
     - Search both axial ends $z_1^-, z_2^+$ along the shaft for an axial stop:
       - **Shaft Shoulder:** Stepped convex face / planar annular wall where $D_{\text{step}} > D_{\text{bore}}$.
       - **DIN 471 External Circlip Groove** (or **DIN 472** internal housing groove): Narrow concave rectangular groove along the shaft/bore matching DIN 471 ratios (e.g., for $\varnothing 25\text{ mm}$ shaft: $d_2 = 23.9\text{ mm}$, groove width $m = 1.3\text{ mm}$, depth $t = 0.55\text{ mm}$) — check if a retaining ring solid actually sits in the groove!
       - **Locknut / Spacer / Clamped End Cap:** Adjacent retained solid or threaded end-cap.
     - **Flag — Unconstrained Axial Float:** Zero axial stop on one or both sides of a bearing/gear (extremely common in student CAD assemblies!).
4. **Torque Transmission Audit:**
   - If a gear, sprocket, coupling, or pulley is mounted on a smooth circular shaft: scan the shaft-hub interface for a **DIN 6885 keyway** (prismatic axial slot in both shaft and hub + key solid), **spline** (periodic angular teeth), **D-flat**, **taper-lock**, **cross-pin hole**, or **radial tapped set-screw hole**.
   - **Flag — Free-Spinning Torque Component:** Hub has pure smooth cylindrical bore on smooth shaft with no torque-transfer feature!

---

### 3.4 Audit Algorithm C: Bad Gear Meshing & Gear Train Auditing

#### Open-Source Gear Synthesis & Rating Ecosystem
- **`py_gearworks`** (`GarryBGoode/py_gearworks`, **Apache-2.0**): Built on `build123d` / OCCT; creates exact B-Rep spur, helical, bevel, cycloid, and internal ring gears with profile shifts, undercuts, and crowning.
- **`python-gearbox`** ([github.com/efirvida/python-gearbox](https://github.com/efirvida/python-gearbox), **MIT License**): Performs **ISO 6336:2019 (Parts 1, 2, 3)** and **AGMA 2001-D04** pitting & root-bending failure checks, AND generates structured 2D/3D hex/quad meshes via **Gmsh** to solve tooth bending and contact stress in **CalculiX** (`ccx`).
- **`FCGear`** (`looooo/FCGear` / `looooo/freecad.gears`, **GPL-3.0**) & **`cq_gears`** (`meadiode/cq_gears`, **GPL-3.0-or-later**): Comprehensive parametric involute/cycloid/bevel/worm generators (note GPLv3!).

#### 6-Point Gear Mesh Audit Algorithm on Dumb STEP / SolidWorks Assemblies
1. **Gear B-Rep Parameter Recovery:**
   - Identify gear solids via periodic angular repetition of tooth flank faces around shaft axis $\hat{\mathbf{a}}$ (count angular periodicity $z$ via circular histogram/FFT of tooth tip or flank centroids).
   - Extract tip diameter $d_a$ (outer bounding cylinder) and root diameter $d_f$ (inner root cylinder); estimate transverse module $m_t \approx \frac{d_a}{z + 2}$ (for standard $x=0$ full-depth gears; refine via tooth height $h = d_a/2 - d_f/2 \approx 2.25 m_n$!).
   - Detect **helix angle $\beta$ & helix hand (LH vs. RH):** Measure tooth flank face normal / edge tangent $\hat{\mathbf{t}}$ relative to axis $\hat{\mathbf{a}}$ at radial vector $\mathbf{r}$:
     $$\beta = \arccos(|\hat{\mathbf{t}} \cdot \hat{\mathbf{a}}|), \quad \text{hand} = \operatorname{sign}\big((\mathbf{r} \times \hat{\mathbf{t}}) \cdot \hat{\mathbf{a}}\big)$$
2. **Center Distance & Pitch Cylinder Tangency Check:**
   - For parallel-axis spur/helical pair $(z_1, z_2)$ with axis-to-axis distance $a_{\text{actual}}$:
     $$a_{\text{theoretical}} = \frac{m_n (z_1 \pm z_2)}{2 \cos\beta}$$
     ($+$ external, $-$ internal). Flag if $|a_{\text{actual}} - a_{\text{theoretical}}|$ exceeds backlash/profile-shift envelope!
3. **Module & Pressure Angle Compatibility Check:** Verify $m_{n1} \approx m_{n2}$ and flank tangent profile angle ($\alpha = 20^\circ$ vs $14.5^\circ$ vs $25^\circ$) match.
4. **Helix Hand Compatibility Check (Massive Real-World Student Error!):**
   - **Parallel-axis external helical gears MUST have opposite hands (1 LH + 1 RH)** with $|\beta_1| = |\beta_2|$. Two RH helical gears on parallel shafts look fine in static CAD if teeth happen to sit in gaps, yet jam instantly when rotated!
   - **Internal + external helical pair MUST have the SAME hand.**
   - **Crossed-helical / worm pairs:** Shaft angle $\Sigma$ must obey $\Sigma = |\beta_1 \pm \beta_2|$ matching lead direction.
5. **Bevel Gear Cone Apex Coincidence Check:**
   - Fit pitch cone vertices from tooth-top/root cone faces; verify both bevel gears' pitch cone apices converge to the **exact same 3D intersection point** of their shafts and cone angles sum to the shaft angle ($\delta_1 + \delta_2 = \Sigma$).
6. **Multi-Phase Rotational Kinematic Sweep Clash:**
   - Rotate Gear 1 across one full tooth pitch $\theta_1 \in [0, 2\pi / z_1]$ in $K \ge 12$ steps while rotating Gear 2 synchronously by $\theta_2 = \mp \frac{z_1}{z_2}\theta_1$ (plus test slight initial phase offset search to avoid false clashes from un-phased static CAD import!).
   - Run `BRepAlgoAPI_Common` (or `coal` BVH check) at each phase step: if volumetric tooth intersection persists across *every* possible starting phase $\phi_0$, flag **Hard Tooth Interference / Zero Backlash / Wrong Module**!
7. **Missing Axial Thrust Support Check:**
   - Single-helical, bevel, and worm gears generate significant axial thrust force ($F_a = F_t \tan\beta$ for helical; $F_a = F_t \tan\alpha \sin\delta$ for straight bevel). Cross-check the shaft's bearings: if the shaft uses only radial needle bearings or floating cylindrical rollers with no thrust-capable bearing (deep groove ball, angular contact, tapered roller, or thrust bearing) and axial retention shoulders $\rightarrow$ **Flag: Unsupported Gear Axial Thrust**.

---

### 3.5 Audit Algorithm D: Missing Chamfers/Lead-ins, Stress-Relief Fillets & Thread Undercuts

- **Missing Assembly Lead-In Chamfers:** Inspect circular boundary edges at entrances of precision bores (for press-fit dowel pins/bearings) and O-ring piston/bore grooves. Check whether adjacent faces include a conical chamfer (`GeomAbs_Cone` at $15^\circ\text{–}30^\circ$); absence risks O-ring pinching/shearing or press-fit galling.
- **Missing DIN 509 Shaft Undercuts / Corner Reliefs:** On stepped shafts supporting bearings or flush-mated shoulders, a sharp $90^\circ$ internal corner with zero fillet ($R=0$) causes massive fatigue stress concentration, whereas a large arbitrary fillet ($R > r_{\text{bearing}}$) collides with the bearing inner-ring chamfer! Check for either a proper fillet $R < r_{\text{bearing,max}}$ or a **DIN 509 Type E/F** relief undercut.
- **Missing DIN 76 Thread Runouts / Undercuts:** On externally threaded shafts running into a shoulder (or blind internal tapped holes), flag zero relief groove at the shoulder (standard **DIN 76-1** requires $\approx 3.5 P$ Type A or $2.5 P$ Type B runout/undercut so standard threading tools clear without crashing and mating nuts seat flush).

---

### 3.6 Standard Hardware Libraries & Legal Catalog Sourcing (TOS & Copyright Boundaries)

| Source / Library | Access / URL | License / Legal Status | Guidance for System Design |
| :--- | :--- | :--- | :--- |
| **`cq_warehouse`** | [github.com/gumyr/cq_warehouse](https://github.com/gumyr/cq_warehouse) | **Apache-2.0** | Generates parametric ISO/DIN/ANSI hex bolts, socket caps, nuts, washers, bearings, sprockets in CadQuery/OCP **cleanly and legally from open dimensions**. |
| **`bd_warehouse`** | [github.com/gumyr/bd_warehouse](https://github.com/gumyr/bd_warehouse) | **Apache-2.0** | `build123d` successor/companion to `cq_warehouse` for programmatic hardware synthesis and auto-fix insertion. |
| **`BOLTS` (FreeCAD)** | Open technical spec library | Open source | Standard mechanical component definitions for FreeCAD. |
| **`MCB`** | [github.com/stnoah1/mcb](https://github.com/stnoah1/mcb) | **MIT License** | Benchmark dataset of classified mechanical parts (gears, bearings, fasteners) for recognition model training. |
| **TraceParts** | TraceParts API Gateway (REST / Web Components) | Commercial B2B API Terms | **Sanctioned API path** for authorized integrations; scraping public portal is prohibited. |
| **McMaster-Carr** | Public website only (enterprise eProcurement only) | **Strict Proprietary TOS** | **NO open public API.** TOS explicitly prohibits bulk scraping, third-party CAD redistribution, **and using models/data to train, fine-tune, or operate AI/ML systems**. **Do NOT scrape or include McMaster models in ML training or SaaS redistribution!** Let the user manually insert their own downloaded parts if needed, or synthesize open ISO/DIN/ASME parts via `cq_warehouse`/`bd_warehouse`. |
| **Misumi** | Web configurator downloads | **Strict Proprietary TOS** | Bulk scraping blocked; transferring/sublicensing downloaded CAD files to third parties prohibited without consent. |

---

### 3.7 Audit Algorithm E: Sheet-Metal & Weldment Assembly Audits

Sheet-metal enclosures and tubular weldments account for massive real-world assembly failures that standard solid-machining rules ignore:

1. **Tab-and-Slot Interlocking & Fit Audits (Sheet Metal):**
   - Detect mating edge protrusions (`tab`) intersecting planar cut slots (`slot`) across orthogonal sheet-metal bodies (`thickness` $t$ extracted via opposite parallel planar face pairing in `asiAlgo_AAG`).
   - **Geometry & Clearance Checks:** Verify recommended tab width $1.0t\text{–}1.5t$, tab engagement length $1.0t\text{–}1.2t$, and slot kerf clearance $+0.1\text{–}0.2\text{ mm}$ over nominal sheet thickness (flag $0.0\text{ mm}$ line-to-line fits or $> 0.4\text{ mm}$ sloppy gaps).
   - **Poka-Yoke Asymmetry Check:** Detect whether symmetric 2-tab or 4-tab patterns allow $180^\circ$ reversed assembly; recommend offset tab spacing or unequal tab widths.
2. **Self-Clinching Hardware (PEM Nuts/Studs/Standoffs) Audits:**
   - Using PennEngineering (PEM) public design constraints:
     - **Minimum Sheet Thickness:** Flag clinch hardware placed in sheets below manufacturer minimum ($t < 0.8\text{ mm}$ / $0.030\text{"}$ typical) where cold-flow material cannot fill the undercut groove.
     - **Edge & Bend-Zone Proximity:** Verify hole centerline-to-sheet-edge distance prevents cold-flow bulging, AND verify hole center lies outside the internal bend deformation zone ($\ge 2.5t + R_{\text{bend}}$ from bend tangent line) so press-brake bending does not ovalize the mounting hole.
     - **Press Anvil / Punch Access:** Run cylinder-sweep clearance checks on **both sides** of the sheet panel (parallel squeezing force requires unobstructed vertical access for both punch and anvil!).
3. **Bend, Hem, & Flat-Pattern Unfold Collision Checks:**
   - Unfold sheet-metal solids (via SolidWorks `Flatten` state or OCCT sheet-metal bend recognizer) and run 2D planar self-intersection checks + 3D flange-to-flange interference across sequential bend angles ($0^\circ \to \theta_{\text{bend}}$) to catch bent flanges colliding with press-brake tooling or neighboring flanges.
   - Check ventilation slot web spacing ($\text{web} \ge t$) to prevent thermal sag during laser cutting and powder coating.
4. **Tubular & Structural Weldment Audits (`AWS D1.1/D1.2` & `ASTM A385`):**
   - **Un-Coped / Un-Mitered Tube Intersections:** Check intersecting cylindrical/rectangular HSS solids via `BRepAlgoAPI_Common`: flag volumetric tube penetration (designer forgot saddle coping) or point/line-only contact gaps $> 1.5\text{ mm}$ that prevent sound fillet welding.
   - **Missing Gussets & Sealed Overlap Acid Traps:** Flag high-aspect cantilevered welded T-joints lacking gussets, and flag overlapping welded lap joints that are neither fully seal-welded nor vented (pickling acid entrapment causes post-coating "weeping" rust stains).
   - **Weld Distortion & HAZ Near Precision Bearing Bores:** Cross-check the distance from weld seams / mating weld joints to precision H7/h6 bearing bores or reamed dowel holes. Flag precision finished bores fabricated directly into laser-cut weldment plates without a **post-weld line-boring/reaming machining allowance** (undersized pilot hole prior to bending/welding).
   - **Closed Hollow Tube Vent & Drain Holes (`ASTM A385` Hot-Dip Galvanizing & Powder Coating):** Graph-check every hollow tube / box enclosure for closed air cavities. Flag unvented enclosed tubes or internal gussets lacking cropped corners/center holes (explosion/rupture hazard in $840^\circ\text{F}$ galvanizing baths and outgassing blowouts in powder-coat curing ovens; `ASTM A385` requires vent/drain placement at highest/lowest dipping points within $\approx 0.5\text{"}$ of end welds, typically $\ge 3/8\text{"–}1/2\text{"}$ min diameter or $25\text{–}30\%$ of tube cross-section).

---

## 4. Fast Structural, Thermal, & Physics Sanity Auditing

### 4.1 Tier 1: Sub-Second Analytical & Standards Calculators (Zero-Mesh)

Before meshing anything in 3D, run deterministic handbook/standards checks in pure Python:

- **Bolted Joint Integrity (VDI 2230 & Shigley/Norton):**
  - **[`stephanscheidl/BoltedJointCalculation`](https://github.com/stephanscheidl/BoltedJointCalculation)** (**MIT License**): Implements systematic **VDI 2230** single-bolt joint calculations (stiffness, preload loss, separation, stress).
  - **[`misams/BAT`](https://github.com/misams/BAT)** (**GPL-3.0**): Space-industry bolted joint analysis (ESA PSS-03-208 / ECSS-E-HB-32-23A + VDI 2230 thermal differential expansion method).
  - **[`slehmann1/Fastenating`](https://github.com/slehmann1/Fastenating)** (**MIT License**): Machine-design bolted joint diagrams, separation, yield, and fatigue factors.
  - **[`kcibv/pyflange`](https://github.com/kcibv/pyflange)** (**GPL-3.0-or-later**): Multi-bolt ring-flange polynomial segment + Monte Carlo fatigue assessment.
- **Cross-Sections, Beams, Frames, & Fatigue:**
  - **`sectionproperties`** (`robbievanleeuwen/section-properties`, **MIT License**): Computes exact 2D FE cross-section properties ($I_{xx}, I_{yy}, J$ Saint-Venant torsion, warping constant $\Gamma$, shear center, stress contours) directly from any B-Rep planar cut!
  - **`anaStruct`** (`anastruct/anaStruct`, **LGPL-3.0-or-later**): Fast 2D structural frame/truss beam analysis.
  - **`SymPy physics.continuum_mechanics.beam`** (**BSD-3-Clause**): Symbolic shear, bending moment, and deflection checks.
  - **`pyLife`** (`boschresearch/pylife`, **Apache-2.0**): Bosch Research fatigue & durability library (rainflow counting, Haigh/S-N curves, Palmgren-Miner damage, stress-gradient notch support).
- **Gear Strength & Durability:**
  - **[`efirvida/python-gearbox`](https://github.com/efirvida/python-gearbox)** (**MIT License**): Analytical **ISO 6336:2019** (Parts 1–3) & **AGMA 2001-D04** pitting/bending checks + automated `Gmsh` $\rightarrow$ `CalculiX` contact FEA.
- **Thermal Sanity Heuristics:**
  - Flag high-power electronics/motor mounts with high thermal resistance $R_{\text{cond}} = \frac{L}{k A}$, unmodeled air gaps at bolted thermal interfaces missing Thermal Interface Material (TIM), and thin-wall / high-aspect-ratio heatsink fins violating convective boundary clearance.

---

### 4.2 Tier 2: Automated Headless STEP-to-FEA Pipeline

When analytical checks flag high-stress zones or complex 3D brackets require full validation:

1. **Pre-Mesh Geometry Audit & Defeaturing:**
   - Run OCCT `BRepCheck_Analyzer` and `BOPAlgo_CheckerSI` to catch self-intersecting lofts, sliver faces, and tiny edges ($< 0.1\text{ mm}$) that crash tetrahedron meshers.
   - Use **Analysis Situs** (`BSD-3-Clause`) to suppress cosmetic fillets, logos, and small non-structural holes automatically before meshing.
2. **Automated Meshing:**
   - **Gmsh** ([gitlab.onelab.info/gmsh/gmsh](https://gitlab.onelab.info/gmsh/gmsh), **GPL-2.0+ with linking exception for OCCT/METIS/Netgen**): Python API (`gmsh.model.occ.importShapes()`) meshes STEP assemblies into quadratic tetrahedral (`TET10`) or structured meshes with automatic conformal interface tagging.
   - **Netgen / NGSolve (`-DUSE_OCC=ON`):** Alternative OCC-native quadratic mesher.
3. **CAD-Mate-to-BC Translation (`AutoFEA` Pattern):**
   - Map fixed/grounded base faces $\rightarrow$ Dirichlet fixed displacement BCs; map concentric pin/bolt interfaces $\rightarrow$ cylindrical bearings or CalculiX `*PRE-TENSION SECTION` + rigid/distributed coupling spiders; map planar contact pairs $\rightarrow$ bonded or frictional contact.
   - **Research Breadcrumb — `AutoFEA` (AAAI-25):** Hou, Johnson, Makhija, Chen & Ye, *"AutoFEA: Enhancing AI Copilot by Integrating Finite Element Analysis Using Large Language Models with Graph Neural Networks"*, *Proceedings of AAAI-25*, Vol. 39, pp. 24078–24085, DOI: [10.1609/aaai.v39i22.34582](https://doi.org/10.1609/aaai.v39i22.34582) — combines LLMs + GNNs over CAD topology to automate BC assignment and solver input-deck generation.
4. **Open-Source FEA Solvers & Wrappers:**

| Tool | Repository / Source | License | Best Role in Automated Auditing |
| :--- | :--- | :--- | :--- |
| **CalculiX (`ccx`)** | [calculix.de](http://www.calculix.de/) / [github.com/Dhondtguido/CalculiX](https://github.com/Dhondtguido/CalculiX) | **GPL-2.0-or-later** | Industry-proven Abaqus-syntax nonlinear contact, bolt pre-tension, thermo-mechanical stress solver. |
| **pycalculix** | `spacether/pycalculix` | **Apache-2.0** | Clean Python wrapper for building/solving CalculiX models programmatically. |
| **PrePoMax** | [github.com/PrePoMax/PrePoMax](https://github.com/PrePoMax/PrePoMax) | **GPL-3.0** | Modern open-source CalculiX pre/post-processor (useful reference for automated `.inp` workflows & GUI review). |
| **FEniCSx (`DOLFINx`)** | `FEniCS/dolfinx` | **LGPL-3.0-or-later** *(Basix: MIT)* | Fast Python/MPI PDE solver for linear elasticity, modal analysis, and steady-state/transient thermal conduction. |
| **SfePy** | `sfepy/sfepy` | **BSD-3-Clause** | Permissive BSD Python/Cython FEM solver — easiest to embed directly in permissive commercial/student stacks. |
| **scikit-fem** | `kinnala/scikit-fem` | **BSD-3-Clause** | Ultra-lightweight pure-Python FEM assembly for fast screening checks. |
| **Elmer FEM** | `ElmerCSC/elmerfem` | **LGPL** (`libelmersolver`) / **GPL-2.0+** (GUI/modules) | Strong coupled multiphysics (thermo-structural, electromagnetic, contact). |
| **Code_Aster** | [gitlab.com/codeaster/src](https://gitlab.com/codeaster/src) | **GPL-3.0** | Nuclear/aerospace-grade nonlinear contact, bolted flange assemblies, fatigue, and thermal FEA. |
| **pyNastran** | `SteveDoyle2/pyNastran` | **BSD-3-Clause** | Programmatic Nastran `.bdf`/`.op2` parsing & structural post-processing. |

---

### 4.3 Tier 3: Real-Time Physics-ML & Neural FEA Surrogates

For interactive CAD feedback (< 1 second per geometry edit) prior to launching full FEA:

- **GINO (Geometry-Informed Neural Operator):** Li et al. (NVIDIA Research, NeurIPS 2023), *"Geometry-Informed Neural Operator for Large-Scale 3D PDEs"*, [arXiv:2309.00583](https://arxiv.org/abs/2309.00583), integrated into **NVIDIA PhysicsNeMo** (`NVIDIA/physicsnemo`, **Apache-2.0**). Uses SDF/point clouds + Graph Neural Operators (GNO) mapped onto a latent grid for Fourier Neural Operators (FNO) — handles arbitrary changing CAD geometries without retraining per topology!
- **Transolver:** ([arXiv:2402.02366](https://arxiv.org/abs/2402.02366), [github.com/thuml/Transolver](https://github.com/thuml/Transolver), **MIT License**, ICML 2024 Spotlight). Introduces linear-complexity **Physics-Attention** slices over unstructured mesh vertices for fast PDE prediction on general 3D geometries.
- **MeshGraphNets:** Pfaff et al. (DeepMind, ICLR 2021; `deepmind/deepmind-research` / PyTorch ports like `echowve/meshGraphNets_pytorch`, **Apache-2.0**). Message-passing GNN on simulation meshes for structural dynamics and deformable mechanics.
- **DeepXDE:** (`lululxvi/deepxde`, **Apache-2.0** upstream; note some conda feedstocks tag LGPL-2.1). Supports PINNs and DeepONets with energy-norm loss formulations for sharper von Mises stress field recovery.
- **Training & Evaluation Benchmarks:**
  - **SimJEB:** Whalen et al. (SGP 2021, [arXiv:2105.03534](https://arxiv.org/abs/2105.03534), `simjeb/simjeb.github.io`, **MIT code / ODC-By dataset**): GrabCAD jet-engine bracket geometries with tetrahedral meshes, consistent loads/BCs, and linear FEA von Mises stress results.
  - **DeepJEB & DeepJEB++:** [arXiv:2406.09047](https://arxiv.org/abs/2406.09047) ([huggingface.co/datasets/KAIST-SmartDesignLab/DeepJEB](https://huggingface.co/datasets/KAIST-SmartDesignLab/DeepJEB)) and **DeepJEB++** (`arXiv:2606.12994`, June 2026 — 40× expansion to **15,360** simulation-labeled 3D brackets via 2D latent diffusion!).
  - **DrivAerNet / DrivAerNet++:** **CC BY-NC 4.0** (*non-commercial research/education only!*).

---

### 4.4 Running-State Audits: Differential Thermal Expansion, Deflection, Drives, Snap-Fits, & Cables

Static zero-clearance CAD checks fail once machines heat up, transmit torque, flex plastic clips, or cycle moving linkages:

1. **Differential Thermal Expansion & Fixed-Floating Bearing Audits:**
   - Compute axial mismatch $\Delta L = L (\alpha_{\text{part1}} - \alpha_{\text{part2}}) \Delta T$ across coupled shafts, housings, and linear rails (e.g., an aluminum housing $\alpha \approx 23.6\times 10^{-6}/\text{K}$ vs. a steel shaft $\alpha \approx 11.5\times 10^{-6}/\text{K}$ over $300\text{ mm}$ at $\Delta T = 80^\circ\text{C}$ yields $\Delta L \approx 0.29\text{ mm}$!).
   - **Locating / Non-Locating (Fixed-Floating) Bearing Arrangement Check:** Audit every two-bearing shaft assembly's axial constraints. If **both** bearings are axially trapped on both inner and outer rings ("cross-located" / overconstrained axially), flag **Thermal Axial Lockup Risk** (one bearing must locate axially while the second floats via an `NU`/`N` cylindrical roller bearing or slip-fit outer ring).
   - **Radial Fit Loss & Parallel Rail Binding:** Flag steel bearing outer rings press-fitted into aluminum housings at elevated $\Delta T$ (housing grows faster radially, loosening interference into fretting/creep), and flag dual parallel linear rails lacking floating master/slave mounting compliance.
2. **Shaft Slope Deflection & ISO 6336 Gear Edge-Loading Audit:**
   - Run a fast 1D Euler-Bernoulli / Timoshenko beam solver (`SymPy` / `SciPy` finite-element beam) along each shaft using gear tangential/radial/axial loads + belt tension loads at bearing reactions.
   - Extract angular slope $\theta = |dy/dx|$ (in **arcminutes**) at every bearing seat and gear mesh. Excessive shaft slope causes bearing edge stress spikes and severe gear tooth **mesh misalignment ($f_{sh}$)**, multiplying localized contact/root stress via the **ISO 6336 face load distribution factor ($K_{H\beta}$)** unless tooth crowning or lead modification is present.
3. **Belt & Chain Drive Audits:**
   - Extract coplanar pulley/sprocket pitch circles from B-Rep cylinders/teeth: compute open/crossed belt tangent path and check **wrap angle $\theta_{\text{wrap}}$** on the smaller pulley (flag insufficient arc of contact / $< 6$ teeth in mesh on timing belts or sprockets).
   - Check belt/chain span polygons for structural collisions with housing ribs or mounting bolts.
   - Flag **fixed center-distance drives missing an adjustable idler/tensioner or slotted motor mount** (impossible belt installation or guaranteed slack/over-tension), and feed tensioner radial load directly back into the shaft deflection audit above!
4. **Plastic Cantilever Snap-Fit Strain Limits (BASF / Covestro Methodology):**
   - Extract cantilever hook root thickness $h$, beam length $L$, width $b$, undercut deflection $y$, and entrance angle $\alpha$ from B-Rep ribs/hooks, and check against polymer permissible strain $\varepsilon_{\text{allow}}$ (using **60% of short-term allowable strain** for serviceable/re-openable snaps):
     - *Uniform cross-section:* $y_{\max} = \frac{0.67 \, \varepsilon \, L^2}{h}$ (i.e., $\varepsilon = \frac{1.5 \, y \, h}{L^2}$).
     - *Linearly tapered thickness (50% at tip):* $y_{\max} = \frac{1.09 \, \varepsilon \, L^2}{h}$; *width tapered:* $y_{\max} = \frac{0.86 \, \varepsilon \, L^2}{h}$.
     - *Short-beam guard:* When $L / h < 10$, flag wall flexibility and apply the BASF deflection magnification factor $Q$.
     - *Assembly Force Check:* Compute deflection force $P = \frac{b \, h^2 \, E_s \, \varepsilon}{6 L}$ (secant modulus $E_s$) and mating force $W = P \left(\frac{\mu + \tan\alpha}{1 - \mu \tan\alpha}\right)$, flagging $\mu \tan\alpha \to 1$ self-locking jams or excessive hand-assembly force!
5. **Cable / Harness / Hose Routing, Bend-Radius & Pinch-Point Audits:**
   - For modeled spline/swept cables and hydraulic/pneumatic hoses: compute discrete Frenet curvature $\kappa(s)$ along the centerline and flag minimum bend radius $R_{\min} = 1/\kappa_{\max}$ below **$6\text{–}10\times \text{OD}$** (static/standard control cables) or **$15\text{–}20\times \text{OD}$** (continuous-flex robotic umbilical cables).
   - **Dynamic Pinch-Point Sweep:** Sample the assembly's valid kinematic motion trajectory $\mathbf{q}(t)$ (from Section 1) and run `coal` (`BSD-2-Clause`) or `PyElastica` ([github.com/GazzolaLab/PyElastica](https://github.com/GazzolaLab/PyElastica), **MIT License** — Cosserat rod solver for large-deformation flexible cables/hoses) across joint travel to detect **guillotine shear / crushing pinch points** between moving linkages and housing walls!

---

## 5. Unexpected Cross-Domain Breadcrumbs & Architectural Traps

1. **Skin Model Shapes (SMS) & Statistical Tolerance Stack-up:** Passing a nominal CAD check at $0.000\text{ mm}$ clearance guarantees failure on the shop floor! **Skin Model Shapes** (ISO GPS paradigm modeling non-ideal form/orientation/location deviations) + **`Statistical-Tolerance-Analysis-and-Synthesis-with-Python`** (**MIT License**, Grohmann & Walter) enable Monte Carlo tolerance stack-up directly across assembly mates (catching tolerance-induced interference and Benign-Overconstraint lockups).
2. **Benign Overconstraint vs. Impossible Mate Distinction:** SolidWorks `MateXpert` and naive Jacobian rank checks both yell "overdefined" on a door with two coaxial hinges. Using SVD + residual norm $\|\boldsymbol{\Phi}(\mathbf{q})\| < \epsilon$ lets an AI distinguish **intentional symmetric support** (flagging only tighter geometric tolerance requirements) from **impossible conflicting dimensions**!
3. **Assembly-Order Tool Accessibility (Preventing False Positives):** Never run wrench/driver accessibility rays solely on the final assembled STEP! Always run them **step-by-step along the valid AND/OR / ASAP assembly sequence** so internal bolts placed before housing lids aren't falsely flagged, while permanently blocked bolts are caught immediately.
4. **Helix Hand + Axial Thrust Coupling in Gear Audits:** Checking pitch diameter and interference alone misses two classic student CAD killer bugs: (a) two identical RH helical gears on parallel shafts (jam on rotation), and (b) single-helical/bevel/worm gears supported by pure radial needle bearings with zero axial thrust path.
5. **Licensing Landmines for Productization:**
   - **Permissive Core Stack (Commercial-Safe):** `OpenCASCADE` (LGPL-2.1 w/ OCCT exception) / `build123d` (Apache-2.0) + `OndselSolver` (LGPL-2.1) + `Analysis Situs` (BSD-3) + `coal` (**BSD-2-Clause**) + `CoACD` (MIT) + `OMPL` (BSD-3) + `Pinocchio`/`PyChrono`/`Drake` (BSD-3) + `MuJoCo`/`NVIDIA Warp`/`Genesis` (Apache-2.0) + `cq_warehouse`/`bd_warehouse` (Apache-2.0) + `isofits` (MIT) + `py_gearworks` (Apache-2.0) + `python-gearbox` (MIT) + `PyElastica` (MIT) + `SfePy`/`scikit-fem` (BSD-3) + `PhysicsNeMo`/`Transolver` (Apache-2.0/MIT).
   - **Copyleft / Non-Commercial Traps to Isolate or Avoid:** `SolveSpace/libslvs` (**GPL-3.0**), `pyslvs` (**AGPL-3.0+**), `FCGear` / `cq_gears` (**GPL-3.0**), `CGAL 3D Minkowski/Nef` (**GPL-3.0+**), `CalculiX` / `PrePoMax` / `Code_Aster` / `Gmsh` (**GPL-2.0+ / GPL-3.0** — run via CLI subprocess boundary rather than in-process linking if building proprietary software!), `BRepNet` (**CC BY-NC-SA 4.0**), `DrivAerNet` (**CC BY-NC 4.0**), `JoinABLe` / `Fusion 360 Gallery` (**Non-commercial research**), and **McMaster-Carr CAD files** (**Strict prohibition on scraping, redistribution, and AI/ML use**).

---

## 6. Audit-to-Fix Write-Back (Materializing Repairs Without Breaking TNP)

Detecting *"Missing M6x20 SHCS + washer + DIN 509 undercut at Hole Cluster #4"* is only half the product—materializing the fix cleanly without triggering **Topological Naming Problem (TNP)** breakages requires distinct strategies for SolidWorks vs. neutral STEP/Code-CAD:

### 6.1 Live SolidWorks API Write-Back Strategy
1. **Persistent Entity Binding (Never Use Volatile Face Names):**
   - During the audit scan, capture target faces/edges/axes via `IModelDocExtension::GetPersistReference3` (serialize the byte array to Base64 in the audit report) and tag key mating entities using `IModelDocExtension::CreateAttributeDefinition` + `AttributeDef::CreateInstance3` (SolidWorks `Attribute` objects survive basic feature rebuilds better than raw pointers).
   - Before writing a fix back, resolve live pointers via `IModelDocExtension::GetObjectByPersistReference3`.
2. **Parametric Feature & Hardware Injection:**
   - **Hole Fixes (Missing Counterbores/Tap Drills/Lead-in Chamfers):** Modify or insert standardized features via `IFeatureManager::HoleWizard5` driven by `IWizardHoleFeatureData2` rather than raw blind extrude cuts.
   - **Missing Hardware Injection:** Generate standard parametric hardware via `cq_warehouse`/`bd_warehouse` (or select SolidWorks Toolbox part), insert into the assembly via `IAssemblyDoc::AddComponent5` at the audited axis origin, attach mates via `IAssemblyDoc::AddMate5` (preferring **datum planes/axes** and persistent cylindrical/planar face references per Whitney's *Datum Flow Chain* rather than fragile filleted edges!), and regenerate via `EditRebuild3`.
   - **Rollback Verification:** Re-run `MateStatus`, `IInterferenceDetectionMgr`, and `Section 2.4` tool-accessibility rays immediately post-rebuild; if a repair introduces a new mate error or clash, undo/rollback automatically.

### 6.2 Neutral STEP / OCCT / `build123d` Write-Back Strategy
- **Do NOT Boolean-Fuse Hardware Into Parts:** Merging an inserted M6 bolt into a bracket B-Rep destroys assembly hierarchy and BOM counts. Instead, open the assembly via `STEPCAFControl_Reader` and use **`XCAFDoc_ShapeTool`** (`TDocStd_Document`) to add the synthesized `bd_warehouse`/`cq_warehouse` fastener prototype shape as a distinct assembly component instance positioned via `TopLoc_Location` (`SetLocation`) and exported cleanly back to STEP AP242.
- **Preserving Parametric Intent:** When modifying part geometry itself (e.g., adding a missing lead-in chamfer, resizing an ISO 273 clearance hole, or shifting a PEM nut away from a bend), prefer editing the upstream parametric code (`build123d` algebraic references / SolidWorks sketch dimensions) over direct B-Rep face pushes; when only a dumb STEP exists, use **FreeCAD 1.0's `realthunder` element-mapping TNP tracking** or persistent geometric hashing (`BRep` face centroid + normal + surface signature matching) so downstream assembly mates re-bind automatically after part healing.

---

## 7. Wave-3 Addendum: Workholding Audits, B-Rep Duplicate/Diff Detection, ECAD-MCAD Checks & Safety Pinch Sweeps

### 7.1 B-Rep Geometric Diffing & Duplicate/Near-Duplicate Part Auditing

Large student and industrial assemblies routinely accumulate hidden BOM bloat (`Bracket_v1.SLDPRT`, `Bracket_copy.STEP`, mirrored vs. symmetric parts) and silent revision regressions. Because B-Rep face IDs, STEP entity numbers (`#124`), and NURBS parameterizations mutate across CAD kernel round-trips and re-exports, file hashes and raw topological indices fail catastrophically. A robust B-Rep diffing and deduplication auditor operates as a **3-stage invariant funnel**:

1. **Stage 1 — $SE(3)$-Invariant Global Coarse Filter (Sub-Millisecond):**
   - Extract physical invariants directly from `OCCT BRepGProp` / `trimesh`: volume, surface area, oriented bounding box (OBB) sorted dimensions, and principal inertia tensor eigenvalues $(\lambda_1, \lambda_2, \lambda_3)$ (invariant to rigid translations/rotations).
   - Compute a **D2 Shape Distribution** (probability histogram of Euclidean distances between pairs of random surface points, per *"A New Kind of Dual-Level Retrieval Approach for CAD Models"*, *CAD Journal*) or 3D **Zernike Moments** (orthogonal rotation/translation/scale-invariant descriptors) to shortlist candidate duplicates or near-duplicates in $O(1)$ vector lookup.
2. **Stage 2 — Topology-Invariant Feature & Graph Diffing (Milliseconds):**
   - **Deterministic Feature Fingerprinting (`pzfreo/quiddity` + `haecceity`):** [github.com/pzfreo/quiddity](https://github.com/pzfreo/quiddity) (**Apache-2.0 License**, written in Rust with Python bindings; powered by its internal `haecceity` geometry crate `quiddity::kernel`). Extracts deterministic machining features (holes, pockets, slots, fillets, chamfers) and semantic PMI from STEP files *without* OpenCASCADE, matching features across revisions by invariant geometric fingerprints rather than volatile face IDs.
   - **Analysis Situs / OCCT Comparison:** Compare two shapes via `TopoDS_Shape::IsSame()` / `IsEqual()` for shared subshapes, `BRepExtrema` for face-to-face Hausdorff deviations, and `asiAlgo_AAG` (**BSD-3-Clause**) subgraph isomorphism.
   - **Weisfeiler-Lehman (1-WL / $k$-WL) AAG Kernels:** Hash Attributed Adjacency Graphs iteratively over node labels (face type + area bucket) and edge attributes (convex/concave dihedral angle) (`anvaka/ngraph.weisfeiler-lehman`, **MIT License**) to detect exact and near-exact topological clones differing only by minor hole shifts or fillet omissions.
   - **Canonical Region Graphs & Multimodal Embeddings (Avoiding Export Fragility):** *"Learn the Solid, Not the File: Canonical Inputs for Neural Networks on CAD Boundary Representations"* ([arXiv:2609.11573](https://arxiv.org/abs/2609.11573), Jiang et al.) derives graph nodes and local frames intrinsically from the solid geometry itself, preserving invariance under face re-partitioning and NURBS re-expression. Pair with **`BRepCLIP`** ([arXiv:2606.05515](https://arxiv.org/abs/2606.05515), discrete face/edge primitive codebooks + Transformer) for semantic similarity retrieval across large part libraries.
3. **Stage 3 — Native SolidWorks Semantic Geometry Diffing:**
   - Inside live SolidWorks sessions, invoke the Utilities API via `swApp.GetAddInObject("Utilities.UtilitiesApp")` $\rightarrow$ `IUtilities::GetToolInterface(2)` to obtain **`gtcocswCompareGeometry`**, which compares a Reference vs. Modified part/assembly to isolate exact **Common Volume**, **Material Added**, **Material Removed**, and **Unchanged / Modified / Unique Faces** (outputting structured HTML diff reports).
4. **Audit Output:** Cluster parts with $> 98\%$ geometric overlap into **Consolidation Candidates** (flagging mirrorable symmetric parts, duplicate fasteners, or Rev A/Rev B accidental copies) and output a **Semantic Diff Summary** (e.g., *"Rev B shifted Hole #3 by +1.5 mm and removed M4 counterbore"*).

---

### 7.2 Algorithmic Workholding, 3-2-1 Datum Stability & CNC Setup Accessibility Audits

A single B-Rep part can satisfy thickness and tool-radius DFM rules yet be **unholdable** in a standard 3-axis CNC vise or require 5 expensive setups instead of 2:

1. **Parallel Vise Clamping Face Audit:**
   - Extract all planar faces from `asiAlgo_AAG` / `OCP`, filter for outward normals forming **anti-parallel pairs** ($\hat{\mathbf{n}}_1 \cdot \hat{\mathbf{n}}_2 < -\cos(0.5^\circ)$) aligned with principal stock bounding-box axes, and project both faces onto their shared clamping plane to verify **2D polygon overlap area** $A_{\text{clamp}}$ and continuous clamping height above parallel plates (architectural reference: `github.com/dillonhuff/gca` demonstrates automated 3-axis stock sizing, vise selection, and parallel-plate clearance calculation — *Note: `dillonhuff/gca` carries **no explicit open-source license** [all rights reserved by default], so treat purely as architectural reference, never copy code*).
   - **Flags:** (a) **Zero Parallel Clamping Faces** (organic/drafted outer surfaces requiring custom **soft jaws** or sacrificial dovetail/tab stock); (b) **Thin-Wall Clamp Crushing Risk** (clamping across unsupported walls or hollow pockets where wall thickness along jaw axis fails buckling/deflection under vise preload).
2. **Screw-Theoretic 3-2-1 Datum Determinacy & Force-Closure Check:**
   - Test candidate datum face triples $(P_{\text{primary}}, P_{\text{secondary}}, P_{\text{tertiary}})$ for **3-2-1 deterministic locating** (3 non-collinear contact points on primary plane, 2 points on orthogonal secondary datum, 1 point on tertiary datum).
   - Assemble the contact wrench matrix $\mathbf{W} \in \mathbb{R}^{6 \times k}$ in Screw Theory: verify $\operatorname{rank}(\mathbf{W}) = 6$ (no unconstrained rigid-body rocking) and verify **Force Closure** (positive span of friction-cone contact wrenches via `scipy.spatial.ConvexHull` or `RobotLocomotion/drake` `BSD-3-Clause` grasp/force-closure tools) against expected milling cutting wrenches $\mathbf{w}_{\text{cut}}$.
3. **Minimum Setup Count & Toolholder/Vise Interference via Gauss Maps:**
   - Map every machinable feature's **Local & Global Accessibility Cone (LAC/GAC)** onto the unit Gauss sphere $S^2$.
   - Cluster feature normals / accessibility cones using spherical clustering and solve a **Minimum Set-Cover** over candidate Tool Approach Directions ($\pm X, \pm Y, \pm Z$ for 3-axis; indexed tilts for 3+2 / 5-axis) — directly matching the GPU-accelerated hemispherical raycasting and orthogonal setup-minimization pipeline in **`arXiv:2609.05467`** (*"Hemispherical Ray-Casting Analysis for Milling Configuration Classification and Machinability Assessment"*).
   - **Clamp & Toolholder Envelope Subtraction:** For each setup orientation, insert simplified vise jaw, toe-clamp, parallel-plate, and spindle/toolholder tapered envelopes (`R_holder > R_endmill`) into the collision scene (`coal`, `BSD-2-Clause` / `NVIDIA Warp`, `Apache-2.0`) to flag **features shadowed behind vise jaws** or deep pockets where the toolholder shank collides with upper walls!

---

### 7.3 Algorithmic ECAD-MCAD (Creepage vs. Clearance) & Human Finger Pinch-Point Audits

#### A. 3D Geodesic Creepage vs. Euclidean Clearance Auditing (ECAD-MCAD)
When high-voltage PCBs sit inside compact mechanical enclosures, 2D PCB DRC checks miss 3D arcs/creepage jumps to grounded aluminum bosses, M3 mounting screws, or heatsink clips:

1. **ECAD-MCAD Ingestion & Surface Tagging:**
   - Synchronize PCB copper/keepout layers and 3D component bodies via **ProSTEP iViP IDX (EDMD XML)** (incremental bi-directional ECAD-MCAD ECOs), **IDF 2.0/3.0/4.0**, or **KiCad STEP** export registered into the enclosure STEP assembly.
   - Partition the combined assembly surface into **Conductive Regions** (exposed copper pads, traces, connector pins, uninsulated fasteners, conductive metal chassis/standoffs) vs. **Insulating Dielectric Surfaces** (FR-4 edges, plastic housing walls, creepage barrier ribs, slots — *noting safety standards like `IEC 60664-1` / `IPC-9592` restrict treating thin solder mask alone as solid insulation*).
2. **Euclidean Air Clearance ($d_{\text{clear}}$):**
   - Run exact B-Rep minimum distance `BRepExtrema_DistShapeShape` or `coal` BVH closest-point queries across air space between every high-voltage Conductive Net $A$ and Grounded Metal / Net $B$.
3. **3D Geodesic Surface Creepage ($d_{\text{creep}}$) via the Heat Method:**
   - Tessellate the connected **insulating + conductive surface manifold** $(V, F)$ finely enough around barrier ribs and milled creepage slots (air gaps across open air *cannot* conduct creepage, so cut open slots cleanly in the mesh!).
   - Run Keenan Crane's **Heat Method** via **`nmwsharp/potpourri3d`** ([github.com/nmwsharp/potpourri3d](https://github.com/nmwsharp/potpourri3d), **MIT License** — `pp3d.MeshHeatMethodDistanceSolver(V, F).compute_distance(source_indices)`), or continuous Fast Marching Method (FMM) — avoiding naive vertex-edge Dijkstra which suffers grid-bias path inflation.
   - Because the geodesic path is constrained strictly to the physical solid surface, it automatically climbs **over barrier ribs** and **down into milled creepage slots**, quantifying exact 3D creepage gain from housing ribs and flagging any pair $(A, B)$ falling below the working-voltage / Pollution-Degree threshold!

#### B. Kinematic Sweep Detection of 5–25 mm Human Finger Crush / Pinch Traps
Static assembly audits completely miss crushing hazards created when two links scissor or close toward a frame during machine motion:

1. **Regulatory Basis (`ISO 13854` & `OSHA 1910.212`):**
   - **`ISO 13854`** (which replaced EN 349, harmonized with **`OSHA 1910.212`** machine guarding / ANSI/RIA R15.06) defines the minimum safety gap to prevent **human finger crushing** as **$25\text{ mm}$** (other reference thresholds: $100\text{ mm}$ hand/wrist, $120\text{ mm}$ foot/arm, $180\text{ mm}$ leg, $300\text{ mm}$ head, $500\text{ mm}$ whole body; conversely, gaps **$< 4\text{ mm}$** exclude finger entry altogether).
2. **Automated Kinematic Pinch-Sweep Algorithm:**
   - Sample the valid kinematic motion space $\mathbf{q}(t_0), \dots, \mathbf{q}(t_M)$ generated by Section 1's constraint solver (`OndselSolver` / `Pinocchio` / `PyChrono`).
   - At every motion step $t_k$, compute exact pairwise surface distances $d_{ij}(t_k)$ between all **non-mated** moving parts and stationary frame components using `coal` (`BSD-2-Clause`) or `NVIDIA Warp` (`Apache-2.0`).
   - **Pinch-Trap Trigger Condition:** Flag any component pair $(i, j)$ whose gap transitions monotonically from **$d_{ij} > 25\text{ mm}$** (finger can enter freely) into the **$4\text{–}25\text{ mm}$ crush zone** (specifically highlighting **$5\text{–}25\text{ mm}$** closing gaps and scissoring edge pairs!).
   - **Actionable Remediation Output:** Highlight the exact colliding faces at $d_{ij} \in [5, 25]\text{ mm}$ and propose one of three clean engineering fixes: (1) increase worst-case minimum clearance to **$> 25\text{ mm}$**, (2) close/baffle the opening to **$< 4\text{ mm}$** across the entire stroke, or (3) install fixed barrier guarding / light curtains (`OSHA 1910.212`) or validate collaborative force/pressure limits (`ISO/TS 15066`).
