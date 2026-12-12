# sdf-kernel

Structural design for robot hardware: voxel topology optimisation for
brackets, links and fixtures, a validated case study on a real robot leg, and
a signed-distance-field kernel whose GPU culling rule is proved in Lean.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/designs-dark.png">
  <img alt="The Solo12 lower leg and four edited designs" src="docs/images/designs-light.png">
</picture>

Three parts share one question: can a part get lighter without losing the
stiffness its task needs, and can every number on the way be checked?

- **[Topology optimisation](topopt/README.md).** Density-based SIMP on voxel
  grids with keep-in and keep-out regions, multiple load cases and a
  verification solve of the thresholded result. Demos: a motor mount, a
  gripper finger, a robot arm link and a chair.
- **[Solo12 lower-leg study](study/README.md).** Loads from a simulated
  trot of the Solo12 quadruped go into 3D finite elements; each design's mass
  and inertia go back into the simulator. A body-fitted reference, a fixture
  audit and a six-direction comparison decide whether a design is better.
- **[Certified SDF evaluation on Metal](metal/MARGIN.md).** A small
  constructive solid geometry language with a Lean proof that every shape is
  1-Lipschitz. A tile whose centre value clears a√3 + ε keeps one sign
  throughout, and an exact interval checker bounds ε for the float32 shader,
  so the GPU skips tiles that cannot contain the surface.

## Topology optimisation

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/gallery-dark.png">
  <img alt="Four optimised parts: motor mount bracket, gripper finger, robot arm link and chair" src="docs/images/gallery-light.png">
</picture>

You describe a part as signed distance functions: the design envelope, what
must stay solid (bolt pads, bearing seats, a seat panel), what must stay
empty (holes, screwdriver paths, leg room), the supports and the load cases.
The optimiser minimises compliance (the sum over load cases, so bending,
torsion and contact loads are all objectives) under a volume budget. An
optional extrusion constraint gives 2.5-D parts that can be cut from plate.
Each design is thresholded, solved again from scratch and meshed to one
closed STL. Teal faces are the specified solids; grey is placed by the
optimiser. Each demo solves in 5 to 13 minutes on one CPU core. Problem
definitions, method, checks and per-demo numbers are in
[topopt/README.md](topopt/README.md).

## Solo12 lower leg: what the validation found

The study took the published [ODRI](https://github.com/open-dynamic-robot-initiative)
lower leg, 18.2 g of PA12, and asked whether any edit saves at least 3% of its
mass inside the original envelope with at most 1% more compliance under
independent loads. [The validation record](study/VALIDATION.md) has every
number; the short version:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/tradeoff-dark.png">
  <img alt="Mass saved against compliance change for seven designs" src="docs/images/tradeoff-light.png" width="640">
</picture>

- **No design passes.** Removal-only edits that stay within 1% compliance
  save under 1% of the mass. The in-envelope open span saves 5.9% at +1.5%
  compliance under the planned gait loads and 88% of the torsional stiffness,
  stable across three grid pitches. The leg is already efficient for its loads.
- **A replay bug, found and fixed.** Earlier versions reported that the bore
  raised joint work by 27%. Editing inertial frames on a compiled MuJoCo model
  left collision bounding volumes stale, so two feet stopped touching the
  floor. The edit now recompiles through `MjSpec`, and
  [a regression check](study/check_gait_edit.py) requires a zero edit to
  reproduce the original replay exactly. No design changes the simulated gait
  measurably.
- **The peak loads were slip.** The replay's largest lateral foot forces come
  from feet sliding at the friction limit, up to 2.4× the trajectory's planned
  forces. Designs are now ranked on all six stiffness directions under both
  the replayed and the planned loads.
- **Voxels checked against a body-fitted mesh.** Quadratic tetrahedra pass
  NAFEMS LE10 to 0.29% and converge to 0.502 N/mm for the source. Voxel grids
  read −11% to +4% in absolute terms and overstate the bore's stiffness loss,
  so matched-grid comparisons carry the decision.

## Certified tiles on Metal

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/tiles-dark.png">
  <img alt="Tiles the Metal engine evaluates on the rib specimen" src="docs/images/tiles-light.png" width="420">
</picture>

On an Apple M4 Max, a certified sparse evaluation of the 97³ rib specimen
takes 0.91 ms p50 including buffer allocation, and CPU marching tetrahedra
take 10.2 ms, so meshing limits an edit. All 17 edits are certified and give
byte-identical STLs in sparse and dense mode.
[Recorded run](metal/results/live-benchmark.json) · [how it works](metal/LIVE.md).

## Setup

The study and the optimiser run on macOS and Linux; the Metal parts need an
Apple silicon Mac.

```sh
npm ci                                     # Node.js 22+, Manifold
uv venv --python 3.14 .venv-gait
uv pip install --python .venv-gait/bin/python -r study/requirements.txt
```

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv-gait/bin/python -m topopt.check            # beam, gradient and volume checks
.venv-gait/bin/python -m topopt.run gripper-finger
node topopt/export_stl.mjs gripper-finger          # out/topopt/gripper-finger.stl
```

```sh
npm test                                   # bore geometry and beam screen
PATH="$PWD/.venv-gait/bin:$PATH" sh study/run.sh   # gait, voxel FEA at three pitches
lake exe cache get && lake build SdfKernel # check the Lean proofs
sh metal/run_live.sh                       # certify and run the Metal edit loop
```

`study/run.sh` downloads the pinned Solo12 model and trajectory on first run
and writes everything under `out/`. The 0.375 mm voxel solve peaks at about
14 GB of memory. The other studies list their own commands:
[topology search](study/TOPOLOGY.md), [validation](study/VALIDATION.md),
[body-fitted reference](study/TET-REFERENCE.md). Figures are rebuilt with
`docs/figures/make_figures.py` and `docs/figures/gallery.py`.

## Repository layout

| Path | Contents |
| --- | --- |
| `topopt/` | SIMP topology optimiser, SDF domain builder, demo problems, STL export |
| `study/` | Solo12 gait replay, voxel and tetrahedral FEA, topology searches, validation |
| `study/lib/` | Manifold bore edit, STL encoder, beam screen and their tests |
| `study/results/` | Committed result bundles with STL and fixture hashes |
| `SdfKernel/`, `Main.lean` | Lean CSG language, Lipschitz and cell-classification proofs |
| `metal/` | Metal shader, Swift engine and harness, interval margin verifier |
| `parts/` | Source lower-leg STL (BSD 3-Clause) |
| `docs/` | Figures, figure scripts and a survey of structural design tools |

## Limits

- All structural results are linear, quasi-static and use nominal isotropic
  material data. Print anisotropy, strength, fatigue, contact and impact are
  outside the model.
- The Solo12 gait is one published, simulated trot replayed with a fixed
  controller. It says nothing about real-robot efficiency.
- The open-span and curved-rib STLs do not yet mesh in gmsh, so those designs
  have voxel results only.
- The Lean certificate covers tile signs for each emitted program, not mesh
  accuracy; a new program needs its own checker run.

## Related

sdf-kernel is maintained by [Sunderlabs](https://sunderlabs.com).
[Brazen](https://github.com/sunderlabs-ug/brazen) is our batched,
MuJoCo-compatible rigid-body simulator for Apple silicon.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). The source
part in `parts/` keeps its BSD 3-Clause license.
