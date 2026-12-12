# Solo12 gait-to-FEA validation

This study compares the published lower leg v3 with the [beam screen's](BEAM-SCREEN.md) 8.5 mm bore
at CAD X = 44 mm. It uses a published **simulated** Solo12 trot and compares
the two solids under identical contact wrenches before rerunning the gait
with the edited mass, center of mass, and inertia.

## Decision

Keep the source design for this load case. The bore removes **0.158 g**
per leg (0.87%). It falls short of the screen's **99.5%** stiffness
target on both 3D grids.

| Grid | Source stiffness in CAD Z | Bore stiffness in CAD Z | Retained |
| --- | ---: | ---: | ---: |
| 0.75 mm | 0.44670 N/mm | 0.44272 N/mm | 99.11% |
| 0.50 mm | 0.49882 N/mm | 0.49527 N/mm | 99.29% |

The source stiffness increases 11.7% between the two grids, so the
absolute result is still resolution-sensitive. The relative result
shifts 0.18 percentage points and stays below the target. The finer
grid preserves the surface volume within 0.04% for both legs.

With the same source-gait loads, the 0.50 mm grid puts the strongest
out-of-plane case at the right-front foot at 545 ms. The 99th percentile
stress around the cut rises from 17.29 to 17.98 MPa (+4.0%), and the
predicted foot displacement increases from 25.28 to 25.46 mm. A
displacement of roughly 16% of the 160 mm span makes those peak
linear predictions unsuitable as absolute strength or deflection limits.
The uniform-bar benchmark differed from its closed-form bending solution
by 0.514%. The leg solves passed residual, balance and reciprocity checks.

In the matched default replays, peak vertical foot force was 22.07 N
with the source and 22.12 N with the candidate. Positive joint work per
metre was 14.122 and 14.160 J/m. Across five starting heights
(−0.5 to +0.5 mm) the candidate changes work per metre by −0.002% ± 0.244%,
which is within the replay's own height sensitivity. The bore has no
measurable effect on this simulated gait. The data do not address
real-robot efficiency.

Before 12 December 2026 this section reported 36.39 N and 26.8–26.9% more
work for the candidate. That was a bug: editing inertial frames on the
compiled MuJoCo model left the collision bounding volumes stale, and the
left feet stopped generating floor contacts. `study/check_gait_edit.py`
now requires an exactly zero edit to reproduce the source replay.

## Reproduce

Run from the repository root with Node.js and Python 3.14.

```sh
npm ci
uv venv --python 3.14 .venv-gait
uv pip install --python .venv-gait/bin/python -r study/requirements.txt
PATH="$PWD/.venv-gait/bin:$PATH" sh study/run.sh
```

The script downloads a pinned upstream trajectory and MuJoCo model on the
first run. All downloaded and generated data go under `out/gait-fea/`.
The main output is `comparison.json`. The compressed gait files retain
per-leg wrenches, world vertical loads, and base position at 1 kHz.
The per-condition FEA JSONs retain exact timestamps, leg IDs, applied
wrenches, displacement, stress statistics, and solver diagnostics.

## Gait and load transfer

- Use the [published Solo12 MuJoCo example](https://github.com/machines-in-motion/mujoco_utils/tree/c7340c59a8d0083a5762241e694cf1912a719f1d/examples)
  and its 2.45 s trot plan as joint targets and feedforward. Replay it with a
  free base, joint-space PD, bias compensation and `−JᵀFplan` feedforward.
  The load input to FEA is extracted from MuJoCo's solved contacts via
  `mj_contactForce`. The planned forces guide the controller.
- Clip commands at 1.8 N·m based on the upstream example of an 8 A current
  limit, 0.025 N·m/A and a 9:1 transmission. This implements an ideal torque
  cap. [ODRI control configuration](https://github.com/open-dynamic-robot-initiative/odri_control_interface/blob/main/documentation/configuration_file.md)
- Discard the first 250 ms. Check the robot remains upright, travels forward,
  and routes ground load through the feet. Check that time-average vertical
  contact load agrees with simulated weight to within 10%.
- Transform force and moment into manufacturing CAD coordinates, with
  X along the knee-to-foot span, and shift the moment to the tire center.
  The [upstream drawing](https://github.com/open-dynamic-robot-initiative/open_robot_actuator_hardware/blob/66af1522b4fba0ec4a1d7790e66f5e4652208d30/mechanics/general/lower_legs.md)
  identifies the foot ring and the 160 mm center spacing. The simulated
  foot center sets the lateral registration of the bare CAD part. Mirrored
  right legs use the corresponding axial-vector transformation for moments.
- Add the signed difference between edited and source PA12 (mass, first
  moment and inertia about the CAD origin) to all four simulated link
  assemblies. This also covers designs that add material. Retain the
  upstream contact geometry and all other assembly mass. The closed-surface
  integrals determine the moments. Edit the model specification and
  recompile, so collision bounding volumes follow the new inertial frame.
  Replay the same controller and plan at the default initial height and at
  ±0.5 mm. `python study/replay.py VARIANT ...` repeats this at five
  heights and flags a change as measurable only if its mean exceeds three
  standard deviations across heights.
  Positive joint mechanical work per metre measures this simulated replay,
  with no electrical loss model.

## 3D finite elements

- Rasterize the exact source STL and edited Manifold surface on matched
  0.75 mm and 0.5 mm Cartesian grids. Each active voxel is a trilinear 3D
  brick with three translational DOFs per node and full Gauss integration.
  The checker requires a single face-connected solid on each grid and checks
  that the bore only removes cells.
- Model small-strain isotropic PA12, with E = 1,650 MPa and ν = 0.39.
  The modulus and density are nominal EOS PA 2200 values. Poisson ratio
  is an assumed input. [EOS data](https://store.eos.info/collections/eos-polymer-powders/products/pa-2200-polyamide-12)
- Rigidly restrain the raised knee socket. Distribute force and torque over
  the outer foot ring, preserving the six-component resultant. This models
  the two attachment interfaces as a fixture. Tire compliance, moving
  joint contact, and distributed inertial loads are outside the fixture.
- Solve six unit force and moment cases and superpose each of the 8,800
  post-warmup foot wrenches. Compare both shapes on the *same* source-gait
  history before evaluating the updated run. The reported force–deflection
  product is twice linear elastic strain energy. It is separate from the
  positive actuator work reported by MuJoCo.
- Verify a uniform bar with closed-form axial and bending checks. Verify
  each assembled model's load transfer, solve residual, reaction balance,
  and compliance reciprocity. Compare grid resolutions for the design
  decision. Stress values use element-centre samples and volume percentiles
  in the same region around the cut on both legs.

The initial conforming tetrahedral experiment gave mesh-dependent stiffness
and poor solve conditioning at sliver elements. The reported run uses
hexahedral elements. Geometry and fixture discretization remain important
limits. The FE solve is quasi-static, and the gait replay is rigid-body.
Hardware force measurements, material or fixture testing, and nonlinear or
transient structural response are separate validation steps.
