# sdf-kernel

Structural design studies for robot parts, with loads taken from a simulated
gait, and a small signed-distance-field kernel whose GPU culling rule is proved
in Lean.

The repository has two parts that share one question: can a robot part get
lighter without losing the stiffness its task needs, and can we trust every
number on the way there?

- **[Solo12 lower-leg study](study/README.md).** A MuJoCo trot of the Solo12
  quadruped supplies 8,800 foot wrenches (2,200 steps on each leg). Voxel finite elements turn
  them into stiffness, compliance and stress for the original
  [ODRI lower leg](parts/) and for edited designs: a bore, topology-driven
  openings, enclosed cavities and a curved-rib span. Each design's signed
  mass and inertia go back into the simulator for a replay of the same gait.
- **[Certified SDF evaluation on Metal](metal/MARGIN.md).** A constructive
  solid geometry language (spheres, planes, union, intersection, difference,
  offset) with a Lean proof that every shape is 1-Lipschitz. From that, a
  tile whose centre value clears a√3 + ε has the same sign everywhere inside
  it. An exact interval checker bounds ε for the float32 Metal shader, so the
  GPU can skip tiles that cannot contain the surface.

## Results so far

All structural numbers use linear elasticity, nominal PA12 (E = 1,650 MPa)
and one simulated trot. They are screening results, not hardware validation.

| Design | Mass saved per leg | Lateral stiffness retained (0.75 / 0.5 mm grid) |
| --- | ---: | ---: |
| Round bore, 8.5 mm | 0.158 g (0.87%) | 99.11% / 99.29% |
| Trimmed two openings | 0.097 g | 99.53% / 99.63% |
| Enclosed volumetric cavities | 0.073 g | 99.92% / 99.97% |
| Curved-rib span, grows 0.18 mm beyond the envelope | 0.601 g (3.3%) | 120.1% / 100.5% (101.6% at 0.375 mm) |

- **Gait replay.** No design changes positive joint work or peak foot force
  measurably. Across five starting heights every mean change is below 0.13%,
  inside the replay's own height sensitivity. See
  [study/replay.py](study/replay.py).
- **Grid convergence is open.** Source stiffness rises from 0.4467 to 0.4988
  to 0.5208 N/mm as the voxel pitch drops from 0.75 to 0.5 to 0.375 mm. The
  margins above are smaller than that spread, so no design is yet claimed to
  pass a 99.5% stiffness floor.
- **Metal edit loop.** On an Apple M4 Max, a certified sparse evaluation of a
  97³ grid takes 0.91 ms p50 including buffer allocation. CPU marching
  tetrahedra then take 10.2 ms, so meshing, not the field, limits an edit.
  [Recorded run](metal/results/live-benchmark.json) ·
  [how it works](metal/LIVE.md).

### Correction, 12 December 2026

Earlier versions reported that the bore raised joint work by 27% and peak
foot force from 22 N to 36 N. That was a bug: the mass edit changed inertial
frames on a compiled MuJoCo model, which left collision bounding volumes
stale, and two feet stopped touching the floor. The edit now goes through
`MjSpec` and recompiles. [`study/check_gait_edit.py`](study/check_gait_edit.py)
requires an exactly zero edit to reproduce the unedited replay to 1e-8 m.

## Validation in progress

Before any design is called an improvement it has to pass these checks:

1. **Reference solution.** A body-fitted quadratic tetrahedral mesh, with the
   two finest levels within 1% in stiffness and 0.25 percentage points in
   retention, plus NAFEMS LE10 within 5% of −5.38 MPa.
2. **Fixture audit.** The peak load case predicts 25 mm of foot deflection on
   a 160 mm leg, too large for a linear model. The restraint and load path
   need a written justification or a corrected fixture.
3. **Envelope.** Designs compared inside the original envelope, against a
   depth-only control.
4. **Decision.** At least 3% mass saved inside the envelope with at least
   99.5% lateral stiffness after subtracting numerical uncertainty, reported
   for all six load directions. Otherwise the study reports a null result.

## Repository layout

| Path | Contents |
| --- | --- |
| `SdfKernel/`, `Main.lean` | Lean CSG language, Lipschitz and cell-classification proofs, reference evaluator |
| `metal/` | Metal shader, Swift engine and harness, interval margin verifier |
| `study/` | Gait replay, voxel FEA, topology searches, geometry exporters |
| `study/lib/` | Manifold bore edit, STL encoder, beam screen and their tests |
| `study/results/` | Committed result bundles with STL and fixture hashes |
| `parts/` | Source lower-leg STL (BSD 3-Clause) |
| `docs/LANDSCAPE.md` | Survey of structural design tools and methods |

## Setup

The study runs on macOS and Linux; the Metal parts need an Apple silicon Mac.

```sh
npm ci                                     # Node.js 22+, Manifold
uv venv --python 3.14 .venv-gait
uv pip install --python .venv-gait/bin/python -r study/requirements.txt
```

Then:

```sh
npm test                                   # bore geometry and beam screen
PATH="$PWD/.venv-gait/bin:$PATH" sh study/run.sh   # gait, FEA, bore comparison
lake exe cache get && lake build SdfKernel # check the Lean proofs
sh metal/run_live.sh                       # certify and run the Metal edit loop
```

`study/run.sh` downloads the pinned Solo12 model and trajectory on first run
and writes everything under `out/`. The topology, cavity and curved-rib
studies have their own scripts, listed in [study/TOPOLOGY.md](study/TOPOLOGY.md).
The scripts pin BLAS to one thread so solves stay reproducible.

## Limits

- Structural results are linear, quasi-static and use nominal material data.
  Print anisotropy, strength, fatigue, joint contact and impact are outside
  the model.
- The gait is one published, simulated trot replayed with a fixed
  controller. It says nothing about real-robot efficiency.
- The certificate covers tile signs for the emitted programs. It does not
  cover mesh accuracy, and each new program needs its own checker run.

## Related

[Brazen](https://github.com/sunderlabs-ug/brazen) is our batched,
MuJoCo-compatible rigid-body simulator for Apple silicon.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). The source
part in `parts/` keeps its BSD 3-Clause license.
