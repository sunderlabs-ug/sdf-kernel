# Validation of the Solo12 lower-leg study

This page collects the checks run on 12 December 2026 before any design in
[the study](README.md) could be called an improvement. Each section names the
script that reproduces it. All solves ran on an Apple M4 Max.

## Gait replay and mass edits

The earlier replay figures (36 N peak foot force, 27% more joint work for the
bore) came from a bug and are withdrawn. Editing inertial frames on a compiled
MuJoCo model left the collision bounding volumes stale, and two feet stopped
touching the floor. An exactly zero edit moved work per metre from 14.122 to
15.727 J/m and the base by 0.247 m.

The edit now goes through `MjSpec`, adds the signed edited-minus-source
moments (so designs that add material are covered) and recompiles.
`study/check_gait_edit.py` requires a zero edit to reproduce the unedited run:
identical foot-contact masks, base drift 1.4e-15 m, work change 2.7e-15.

`study/replay.py` replays each design at five starting heights. A change counts
as measurable only if its mean exceeds three standard deviations across
heights. None does:

| Design | Mass change per leg | Work per metre | Peak foot force |
| --- | ---: | ---: | ---: |
| 8.5 mm bore | −0.158 g | −0.002% ± 0.244% | +0.097% ± 0.107% |
| Two openings | −0.111 g | −0.128% ± 0.180% | +0.107% ± 0.104% |
| Mass-matched opening | −0.159 g | −0.109% ± 0.232% | +0.009% ± 0.188% |
| Trimmed two openings | −0.097 g | +0.120% ± 0.288% | +0.081% ± 0.153% |
| Enclosed cavities | −0.073 g | −0.085% ± 0.171% | +0.053% ± 0.127% |
| Curved-rib span | −0.601 g | −0.112% ± 0.391% | −0.078% ± 0.146% |

## Reproducible grids

`study/voxel_mesh.py` and `study/run_fea.py` accept `coarse` (0.75 mm),
`fine` (0.5 mm) and `0p375` (0.375 mm). Regenerating the 0.375 mm source solve
from these commands matched the recorded CAD-Z stiffness (0.52079 N/mm) to
1.2e-11. That assembled solve had 374,340 hexahedra and peaked at 13.7 GB.
The matrix-free six-wrench rerun gave 0.520792585689 N/mm, a relative
difference of 2.30e-9. The full 0.375 mm command used 425,754,624 bytes
peak RSS and 17.49 s wall time on an Apple M4 Max.

## Fixture and loads

`study/fixture_audit.py` checks the knee restraint and the loads behind the
peak cases.

- **Restraint.** Moving the clamp boundary on the knee socket from 9 mm to
  6 mm or 12 mm changes lateral stiffness by +0.3% and −0.8%. The restraint
  does not explain the large deflections.
- **Loads.** The peak out-of-plane case (front right foot, 545 ms) predicts
  25.3 mm of foot deflection on the 160 mm leg. At that instant the foot slides
  at the friction limit (μ = 0.6, pyramidal cone): 9.3% of stance frames do.
  Replayed foot forces reach 22.5 N, while the trajectory's planned forces never
  exceed 9.5 N and ask for a tangential-to-normal ratio of at most 0.07. The
  largest lateral (CAD-Z) force is 11.2 N in the replay and 0.45 N in the plan.

The replay's peak loads therefore come from the fixed-gain controller slipping
its feet, not from the planned gait. Absolute peak deflections and stresses
from those cases are not service-load predictions. The study's earlier 99.5%
lateral-stiffness floor was set by those transients.

`study/plan_loads.py` rotates the planned foot forces into each leg's CAD
frame along the planned pose, as an independent load set. Designs are now
ranked on all six stiffness directions and on mean elastic work under both
load sets.

## Design comparison in six directions

[Recorded results](results/design-comparison/). `study/compare_designs.py` solves the six unit foot wrenches for each design on
matched voxel grids, with fixture cells checked identical to the source. It
reports stiffness retained per direction (force along the leg X, in-plane Y,
lateral Z; torsion about X; bending moments about Y and Z), mean elastic work
under the replayed and the planned loads, and voxels outside the source solid.
Exporters also record the exact volume outside the source.

Results at 0.5 mm:

| Design | Mass saved | X | Y | Z | Torsion | My | Mz | Work, replay | Work, plan | Outside source |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8.5 mm bore | 0.87% | 98.2% | 99.8% | 99.3% | 99.3% | 99.7% | 99.9% | +0.47% | +0.22% | 0 |
| Mass-matched opening | 0.87% | 98.7% | 99.9% | 99.5% | 98.4% | 99.7% | 99.7% | +0.30% | +0.07% | 0 |
| Trimmed two openings | 0.53% | 98.9% | 100.0% | 99.6% | 99.0% | 99.7% | 99.9% | +0.23% | +0.05% | 0 |
| Enclosed cavities | 0.40% | 99.6% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | +0.02% | +0.02% | 0 |
| Open span | 5.88% | 91.6% | 98.5% | 96.7% | 88.3% | 98.0% | 97.3% | +2.63% | +1.56% | 0.2 mm³ |
| Organic open span | 4.71% | 93.2% | 98.7% | 97.5% | 90.0% | 98.4% | 97.9% | +2.11% | +1.36% | 154 mm³ |
| Curved-rib span | 3.31% | 93.8% | 99.8% | 100.5% | 92.0% | 100.9% | 98.7% | −0.04% | +0.19% | 394 mm³ |
| Depth-only control | −1.03% | 100.5% | 101.1% | 102.2% | 101.6% | 102.1% | 101.6% | −1.63% | −1.07% | 218 mm³ |

The coarse 0.75 mm grid gave the curved rib 120.1% lateral stiffness and
−3.05% planned-load work; both collapse at 0.5 mm. The open span is stable
across all three grids: planned-load work +1.67%, +1.56% and +1.54%, torsion
87.9%, 88.3% and 88.2% at 0.75, 0.5 and 0.375 mm.

![Mass saved against compliance change](../docs/images/tradeoff-light.png)

## Body-fitted reference

[TET-REFERENCE.md](TET-REFERENCE.md) re-solves the source and the bore on
gmsh quadratic tetrahedra with the same fixture. The code passes NAFEMS LE10
(σyy at D within 0.29% of −5.38 MPa), and source CAD-Z stiffness converges to
0.502 N/mm, with the two finest meshes 0.66% apart.

- The voxel grids read −11.0%, −0.6% and +3.8% against that value at 0.75,
  0.5 and 0.375 mm. They do not converge from one side, likely because the
  stair-stepped foot patch (748 mm² of voxel faces against 434 mm² on the
  exact surface) changes with pitch. Relative comparisons on matched grids are
  more reliable than absolute values.
- The voxel grids overstate the bore's loss: it keeps 99.7–99.9% of CAD-Z
  stiffness on tetrahedra against 99.1–99.3% on voxels.
- The revised [span exports](TET-REFERENCE.md#span-meshes) pass the gmsh
  volume and Jacobian checks at 1.414 mm. Curved-rib torsional stiffness
  retention changed by 1.990 percentage points between 2 and 1.414 mm,
  above the 0.25-point limit. The plain solver reached its iteration cap
  at 1.414 mm. The earlier voxel results refer to the original exports.

## Decision

The gate was at least 3% mass saved inside the original envelope with at most
1% more compliance under independent loads. No design passes.

- Every removal-only design that keeps compliance within 1% saves under 1% of
  the part's mass. The leg is already efficient for these loads.
- The open span saves 1.07 g (5.9%) inside the envelope at +1.6% compliance
  under planned loads and +2.6% under replay loads, but gives up 12% of
  torsional and 8% of axial stiffness. That is a trade an engineer could
  choose, not an improvement. Because voxels overstated the bore's loss,
  the open span's verdict stays provisional until a matched body-fitted
  convergence study measures stiffness retention.
- The curved-rib span only matches the source by adding material outside the
  envelope; the depth-only control shows thickening alone buys 1–2% stiffness.

The study's honest result is a quantified trade-off curve, not a lighter leg.
