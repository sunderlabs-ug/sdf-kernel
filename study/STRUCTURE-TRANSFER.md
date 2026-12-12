# Curved ribs on a wall bracket and bridge beam

These are purpose-built PA12 benchmark specimens. Each starts as a solid
8 mm plate. The exporter opens curved windows and varies plate depth
along the span. Material and test conditions are shared between each
source and candidate.

- **Wall bracket.** Clamp the root face and apply a 10 N vertical load
  over the top pad at the free end. Three openings leave curved ribs.
  The span thickens near the root, where the bending moment is highest.
- **Bridge beam.** Support the underside at both ends and apply a 10 N
  vertical load over the top center pad. The supports constrain vertical
  displacement. Three in-plane constraints remove free rigid motion.
  Four openings leave curved ribs. The reinforced profile deepens the
  underside beneath the pad while preserving the pad's top surface.

The screen compares vertical stiffness, computed as total force divided
by average displacement of the loaded nodes. The target is 99.5% of the
corresponding solid part on each mesh. The fixed and loaded node patches
match within each pair. All results use linear elasticity, the nominal
PA12 properties in `elasticity.py`, and a single load direction per
specimen. The studies do not assess physical strength, clearance,
local contact, or fatigue.

## Reproduce the published pair

Run from the repository root with the study Python dependencies and
the Node dependencies installed (`npm ci` at the root).

```sh
node study/export_structures.mjs bracket source 40
node study/export_structures.mjs bridge source r44
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
for pitch in 1 0.5 0.4; do
  for label in source 40; do
    .venv-gait/bin/python study/solve_structures.py bracket "$label" "$pitch"
  done
  for label in source r44; do
    .venv-gait/bin/python study/solve_structures.py bridge "$label" "$pitch"
  done
done
.venv-gait/bin/python study/report_structures.py 40 r44
```

The numeric design label is the peak percentage increase in depth.
The `r` prefix selects the bridge reinforcement under the load pad.
[Results and exact STL files](results/structure-transfer/) contain the
matched runs, fixture hashes, and geometry hashes.
