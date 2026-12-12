# Gait-driven topology study

The study starts with the closed Solo12 lower leg v3. It searches for
through-thickness openings in the thin web while preserving the mount,
foot ring, and edge ribs. The prior 8.5 mm bore provides the mass reference.

## Results

| Geometry | Mass saved per leg | Stiffness retained at 0.75 mm | Stiffness retained at 0.5 mm | Mean compliance increase on the held-out block |
| --- | ---: | ---: | ---: | ---: |
| Round bore | 0.1582 g | 99.108% | 99.289% | 0.466% |
| Two openings | 0.1109 g | 99.484% | 99.591% | 0.249% |
| Mass-matched opening | 0.1586 g | 99.400% | 99.525% | 0.298% |
| Trimmed two openings | 0.0971 g | **99.528%** | **99.626%** | 0.227% |

At the bore's mass saving, the new opening reduces the additional
held-out compliance by 36%. It crosses the 99.5% stiffness line on
the finer grid only. The trimmed design passes the static stiffness
screen on both grids after returning 2.25 mm at the knee-side end of
the cut to solid material.

Both findings depend on the nominal PA12 model and the specific contact
history. Across five starting heights, no layout changes positive joint
work per metre or peak vertical foot force measurably: every mean change
is below 0.13%, inside the replay's own height sensitivity (standard
deviation 0.17–0.39%). The curved-rib span, which saves 0.60 g per leg,
changes work by −0.11% ± 0.39%. No candidate shows a system-level
improvement sufficient to replace the source leg.

Replay figures published before 12 December 2026 (peak force 33–35 N,
trimmed layout +23–32% work) came from a bug in the mass edit and are
withdrawn. See [the gait study](README.md).

## Search

- Use the original simulated trot. Fit on 250–1,499 ms and assess the design
  again on 1,500–2,449 ms. The last block is held out from selection and
  belongs to the same trajectory. [Gait replay and 3D model](README.md)
- Sum elastic compliance `fᵀK⁻¹f` across the four legs and all included
  frames. The six wrench components let the optimizer compute the exact
  sample second moment `Q = mean(f fᵀ)`. Six unit-load solutions give
  displacement modes `U`. The first-order compliance cost of removing
  one element is `trace(Uₑᵀ Kₑ Uₑ Q)`. The program checks that the
  summed element energies recover the global compliance.
- Use a 0.75 mm grid and remove through-thickness columns. Eligible columns
  have all 3 mm of the web and no material out of the web plane. Apply a
  two-cell buffer from the rib transition, preserve the mount regions, and
  grow the cut through unions of two-cell-radius footprints. Overlapping
  updates can form irregular connected openings.
- Reassemble and solve after each growth stage. Use a conservative first-order
  estimate of the remaining pure-Z stiffness allowance during growth.
  After the sequence, export a separate extension targeting the old bore
  mass without that allowance, for a like-for-like comparison.
- Round cut boundaries by 0.35 mm and subtract each layout from the exact
  source solid with Manifold. The final STL must be one closed component
  with new through-openings. Revoxelize those final solids at both 0.75 mm
  and 0.5 mm and run fresh solves. Use the earlier 99.5% stiffness floor and
  test stress and compliance under matched loads.
- Feed each exported design's mass and inertia delta back into the
  published robot model. Replay the same policy and trajectory at three
  starting heights. This is a rigid-body sensitivity test.

The search uses an evolutionary material-removal heuristic. It treats the
whole web column as one variable and reviews a small design space. [Element
removal sensitivity](https://www.sciencedirect.com/science/article/pii/S0045794904004122)

## Reproduce

First reproduce the original and bore references with `study/run.sh` as
described in [the gait study](README.md). Then run:

```sh
PATH="$PWD/.venv-gait/bin:$PATH" sh study/run_topology.sh
```

The intersected meshes, masks, six-mode responses, replay histories, and
`topology-comparison.json` are in `out/gait-fea/`. The three STLs are
`solo12-gait-topology.stl`, `solo12-gait-topology-matched.stl`, and
`solo12-gait-topology-trimmed.stl`.
The source part is BSD 3-Clause. The notice is in
[studio/public/parts/LICENSE](../studio/public/parts/LICENSE).

The 3D analysis is linear and quasi-static. The earlier peak source-gait
case predicted displacements of about 16% of the leg span. This experiment
can screen designs and compare objectives under explicit assumptions.
A nonlinear model and measured fixture or gait loads are needed for
hardware validation.

## Three additional web layouts

Run `PATH="$PWD/.venv-gait/bin:$PATH" sh study/run_advanced_topology.sh`
after the reference and original topology studies. The search gives three
layouts the same nominal removal target of 0.32 g. It re-solves the web
at an intermediate removal step before selecting the remaining cuts.

- The gait layout minimizes mean compliance across the training part of
  the simulated trot.
- The torsion layout weights pure twist resistance at 95% and gait
  compliance at 5%, normalized to their respective source values.
- The rounded web follows the gait objective, keeps diagonal ribs,
  and uses a 0.65 mm rounding operation on the cutouts.

The exported solids are solved at both resolutions. The report records
actual mass removed, held-out work changes, and fine-grid twist
stiffness relative to the original. The 0.32 g target is a search
budget. Final fillets and connected-component checks affect the
exported mass. These layouts preserve the original outside envelope,
mount, and foot ring. They are cut-through structures in the existing
web. The advanced runs use fixed simulated loads and linear elasticity.

## Volumetric organic cavities

Run `PATH="$PWD/.venv-gait/bin:$PATH" sh study/run_volumetric_topology.sh`
after the reference study. It ranks smooth branched cavities using individual
3D element strain energies from the original leg. The search combines
CAD-Z compliance and the simulated gait objective within the protected web.
Each candidate varies with X, Y, and Z. The exporter blends and meshes
the implicit surfaces, subtracts them from the original, and checks that
the removed volume is fully enclosed. Both nominal outer faces remain
intact.

The exported part saves **0.0731 g**. It retained **99.924%** of source
lateral stiffness at 0.75 mm and **99.974%** at 0.50 mm. Both pass the
99.5% screen. The meshes reconstructed from the exported STL were
identical to the solved meshes. The minimum nominal face thickness
over the three voids was **0.736 mm**. This estimates the distance to
the nominal 3 mm web faces. Manufacturing feasibility and hardware
performance remain untested.

The exact part, visualization volume, and results are
`solo12-gait-topology-volumetric.stl`,
`solo12-gait-topology-volumetric-cavities.stl`, and
`topology-volumetric-report.json` in `out/gait-fea/`.

### Larger enclosed cavities

Run `PATH="$PWD/.venv-gait/bin:$PATH" sh study/run_cavity_search.sh`.
This search puts longer, wider and deeper branched voids inside the
protected web. One layout allows adjacent proposals to blend into
a connected cavity. The exporter checks enclosure and preserves
at least 0.5 mm nominal face stock. Every distinct layout needs the
coarse-grid comparison. Candidates that clear 99.5% are tested on the
fine grid in descending order of STL mass removed. The first design
that clears both grids is published alongside the earlier cavity design.

`topology-cavity-search.json` records the tested candidates, the selected
result and the SHA-256 of the selected STL. The search covers the stated
shape family and protected web. It does not establish a global
minimum mass or hardware performance.

### Bracket the 99.5% cutoff

Run `PATH="$PWD/.venv-gait/bin:$PATH" sh study/run_cavity_boundary.sh`.
The search widens a connected, tapered cavity along the web. It first
keeps the original rib setback, then searches closer to the rib transition
if the full-width cavity still passes. The exported solid must keep
at least 0.50 mm of nominal face stock and the cavity must remain enclosed.

The coarse-grid search bisects cavity width to adjacent one-percentage-point
settings. The publisher then checks the coarse bracket on the fine grid and
searches lower widths if the fine grid controls. It publishes the
lightest allowed candidate and its nearest lighter failure. Both endpoints use the exact
exported STL and matched source fixtures. `topology-cavity-boundary.json`
records the trial widths, mass removed, measured ratios, and the SHA-256
of each published STL. This bracket applies to the tested cavity family and
two mesh resolutions.

### Exposed curved-rib span

This layout opens six windows and reshapes the material between the knee
mount and the foot ring. Alternating curved openings leave diagonal ribs.
The longitudinal rails gain depth toward the knee to carry lateral
bending. The depth returns to the original profile before each joint.
The organic layout also varies the rail width along the span.

The geometry search varies rail depth on a prescribed rib layout. It
ranks exported solids by saved mass and screens lateral stiffness against
the original at each mesh pitch. The FEA uses the original nominal PA12
and fixed Solo12 gait loads. The span can extend beyond the original
envelope in depth. The clearance check and hardware validation are open.

Export the candidates and re-mesh each exact STL after generating the
source geometry, load history, and source FEA at the three matched pitches.

```sh
node study/export_open_span.mjs --organic 45 65 80 90
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
for depth in 45 65 80 90; do
  for pitch in 0.75 0.50 0.375; do
    .venv-gait/bin/python study/solve_open_span.py "$depth" "$pitch" --organic
  done
done
```

The output directory contains the solid STLs and per-pitch FEA JSON
with the exact STL hash. The solver checks watertightness, fixture
agreement, residuals, and reaction balance. Thin changes in rail depth
can cross a voxel layer boundary, so stiffness retention can vary with
pitch even when the passing verdict agrees.
