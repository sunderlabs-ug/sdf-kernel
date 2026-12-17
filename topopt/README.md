# topopt

Minimum-compliance topology optimisation on voxel grids, with the problem
written as signed distance functions: the design envelope, the parts that
must stay solid (bolt pads, bearing seats, contact faces), the parts that must
stay empty (holes, clearances), the supports and the loads. The SDF
primitives in [domain.py](domain.py) mirror the CSG language of the Lean
kernel (sphere, plane, union, intersection, difference, offset) plus box and
finite cylinder helpers.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/images/gallery-dark.png">
  <img alt="Four optimised parts: motor mount bracket, gripper finger, robot arm link and chair" src="../docs/images/gallery-light.png">
</picture>

Teal faces are the passive solids each problem specifies; grey material is
placed by the optimiser.

## Method

- **Discretisation.** Trilinear hexahedra on a regular grid, one element per
  voxel. A native kernel applies the 24×24 element matrix from scikit-fem
  (2×2×2 Gauss) directly to active elements in 8³ tiles. Eight tile colours
  keep concurrent scatters disjoint.
- **Material model.** SIMP, E(ρ) = E·(E_min + (1 − E_min)·ρ³) with
  E_min = 1e-9, isotropic linear elasticity.
- **Regularisation.** Linear cone density filter (radius 1.5 voxels unless a
  problem sets more), then a tanh Heaviside projection with η = 0.5 and β
  doubling every 20 iterations from 1 to 16.
- **Update.** Optimality criteria. The move limit is 0.2, then 0.06 at β = 8
  and 0.025 at β = 16 to damp oscillation once the projection is sharp. The
  volume constraint is applied to the projected density, with a bisection on
  the Lagrange multiplier. Runs stop at 100 iterations.
- **Extrusion constraint.** A problem can set `extrude_axis`. Every design
  voxel on a line along that axis then shares one variable: the sensitivities
  are summed per line before the update. The result is a 2.5-D profile that
  can be laser-cut, water-jet cut, milled or printed flat.
- **Load cases.** The objective is the sum of compliances over all cases.
  Forces are shared equally between the nodes of a load region; torques are
  tangential nodal forces whose moments sum to the torque.
- **Linear solve.** Block PCG advances all load cases together. A geometric
  multigrid V-cycle uses damped Jacobi, trilinear transfer, local Galerkin
  operators and a symmetric direct solve at 5,000 free DOFs or fewer.
  Every solve requires a recomputed relative residual of at most 1e-8 per
  case. The density filter and its adjoint use a sparse active-voxel matrix.
- **Verification.** After the last iteration, the design is thresholded at
  ρ = 0.5. The 0/1 design is solved again, and its compliance and
  mass are reported next to the optimised values. Each report also counts
  enclosed void voxels: cavities with no path to the outside would trap
  powder or resin.
- **Meshing.** The exporter inverts the projection, masks the filtered density
  to the design domain and applies the passive solid and void SDFs. Each grid
  cube splits into six tetrahedra with shared edge crossings. At a threshold
  tie the sample belongs to the solid. Crossings stay at least 0.1% of the
  edge length from each endpoint to prevent float32 welding at the corner.
  Manifold simplifies within 0.001 voxel. The exporter reports dropped shells
  below half a voxel, requires one solid body and checks the welded float32
  mesh for closure, winding, vertex connectivity and self-intersection.

## Running

From the repository root with the study environment and `npm ci` installed,
use Apple Clang on macOS or a C++17 compiler with OpenMP on Linux. The first
solve compiles the native kernel under `out/voxel`.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python -m topopt.check                      # beam, gradient and volume checks
python -m unittest topopt.test_gmg topopt.test_evidence
node --test study/lib/contour.test.js study/lib/stl.test.js
python -m topopt.run motor-bracket          # writes out/topopt/motor-bracket.{npy,npz,json}
node topopt/export_stl.mjs motor-bracket    # writes out/topopt/motor-bracket.stl
uv run --no-project --with matplotlib==3.10.3 --with numpy==2.4.3 \
    python docs/figures/gallery.py          # docs/images/gallery-{light,dark}.png
```

The demos are `motor-bracket`, `gripper-finger`, `arm-link` and `chair`.
`--max-iter N` caps the iterations (default 100). `--field-only` rewrites the
mesh field of a finished run without optimising again. Each JSON report holds
the full iteration history (compliance, volume, greyness, CG iterations,
residual, time), peak RSS and the verification block.

The run prints a full-envelope memory estimate before allocation. The JSON
report hashes the resolved problem, settings, code and dependency versions.
`--field-only` validates the revision and saved density before writing.
The STL exporter rejects code changes since the solve. The STL header and
`-stl.json` carry the revision. To verify the saved
artifacts and inspect the results without solving, use

```python
from topopt.evidence import inspect_run
report = inspect_run("out/topopt/motor-bracket.json")
print(report["revision"], report["verification"])
```

## Demos

These are the original assembled-solver results. The matrix-free implementation
uses the same geometry and load definitions. The previous level-set exporter
left a four-face edge on the motor bracket after STL welding. The STL volume
figures below describe those historical exports. Surface connectivity and
volume can change when marching the native grid.

| Demo | Material | Voxel | Design voxels | Load cases | Volume | Compliance, 0/1 design | Gap to optimised | Mass | STL vs voxels | Time |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| Motor mount bracket | Al 6061-T6 | 1.5 mm | 25,662 | 50 N motor weight at 30 mm overhang; 1 N·m torque reaction | 24.0% | 0.1380 N·mm | −0.3% | 73.5 g | −3.5% | 302 s |
| Gripper finger | PA12 (SLS) | 1.0 mm | 34,608 | 40 N grip; 10 N slip; 25 N fingertip pinch | 20.2% | 34.54 N·mm | −1.3% | 11.0 g | −3.0% | 742 s |
| Robot arm link | Al 6061-T6 | 2.0 mm | 19,920 | 400 N in-plane and 250 N out-of-plane bending; 15 N·m torsion | 30.4% | 107.1 N·mm | −3.8% | 290 g | −0.8% | 347 s |
| Chair | plywood, isotropic model | 10 mm | 20,556 | 1000 N seated; 650 N on the front edge; 150 N leaning back | 26.0% | 59.39 N·mm | −1.7% | 7.7 kg | +2.2% | 513 s |

Compliance is the sum over load cases. "Gap to optimised" compares the
thresholded 0/1 design with the last grey iterate; a negative gap means the
crisp part is stiffer.

The 100-iteration motor bracket rerun reproduced the previous matrix-free
binary design and density field byte for byte. Its binary compliance was
0.1380004 N·mm with a relative residual of 7.08e-9. The checked export has
46,384 triangles and volume 26,424.96 mm³, up 0.62% from the prior STL.
Its genus is 19 versus 11 reported by the previous level-set mesher.
The compliance applies to the voxel design. The STL needs a separate
structural check before use.

- **Motor mount bracket.** A NEMA 17 motor on the front face, four M5 pads on
  the base. The design space is two side gussets under a 45° chamfer, with
  screwdriver paths kept open to all eight screws.
- **Gripper finger.** A 12 mm parallel-jaw finger on two M4 heat-set inserts
  with a projecting contact pad. It uses the extrusion constraint, so the
  web is a cut-out profile.
- **Robot arm link.** Two 6204 bearing housings 150 mm apart, the first one
  fixed. The link is extruded through its 24 mm thickness like a milled
  plate.
- **Chair.** A seat dished across its width at 450 mm and a backrest that
  wraps on a 640 mm radius, reclined to 102°. The optimiser only places the
  two side frames, the back posts and the under-seat rail. One closed box
  section (66 voxels) forms under the front of the seat.

## Checks

`python -m topopt.check` runs in under a minute:

| Check | Result |
|---|---|
| Solid cantilever, 80 × 8 × 8 mm, against Timoshenko beam theory | tip deflection −1.65% |
| Adjoint sensitivities against central differences | worst relative error 5.9e-6 |
| Small cantilever optimisation, 30% volume | volume 0.3000; compliance 31.26 → 2.31 N·mm |

## Limits

- Linear elasticity, small displacements and stiffness only. There is no
  stress or buckling constraint, so thin members may yield or buckle before
  the compliance optimum is reached. Check final parts with a stress analysis.
- Voxel geometry: the analysis sees stair-stepped surfaces at the grid size.
  The STL follows the filtered density field, so its volume differs from the
  verified voxel volume by the amounts in the table.
- Loads are shared equally across the nodes of a region, not pressure
  distributions from contact. Supports are fully clamped.
- The chair uses an isotropic plywood-like material (E = 9 GPa). Real plywood
  is orthotropic and the chair would be built from panels, not voxels.
- Manufacturing constraints are limited to the filter radius (minimum
  feature size), the optional extrusion constraint and keep-out regions
  written as void SDFs (screwdriver paths, leg room). Overhang angles and
  draft are not modelled.
- Runs stop at the iteration cap, not on a convergence test: the last
  iterations still move a few voxels by the final move limit. Compliance
  has flattened out by then; the history in each JSON report shows it.
- The original timings used one CPU core for the linear algebra.
  Wall times are on an Apple M4 Max, with four runs at once on a machine
  shared with other jobs.
