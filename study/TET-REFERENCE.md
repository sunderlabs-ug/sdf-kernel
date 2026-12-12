# Body-fitted tetrahedral reference

The voxel FEA in this study changes with grid pitch, so it needs an
independent reference. This one meshes the exact exported STL with quadratic
(10-node) tetrahedra and repeats the voxel study's fixture and load basis.

## Method

- gmsh 4.15.2 classifies the STL triangles into smooth patches (40° feature
  angle), reparametrizes them and remeshes surface and volume at a uniform
  target edge length. New surface vertices lie on the STL. The meshed volume
  must match the STL volume within 0.1%.
- scikit-fem assembles small-strain isotropic elasticity on P2 vector
  elements, with E = 1,650 MPa and ν = 0.39 as in `elasticity.py`.
- **Fixture.** Rigid clamp on boundary facets whose centroid has
  x² + y² < 81 mm² and z ≥ 9 mm (the raised knee socket). The six unit
  wrenches about the foot centre (160, 0, 0) act on the outer foot ring:
  facets 12.5–14 mm from the foot axis with |n_z| < 0.5. The traction is a
  rigid-mode field, integrated with fourth-order facet quadrature, so each
  load reproduces its unit wrench exactly. This matches `load_basis` in
  `elasticity.py`.
- **Checks.** Positive element Jacobians, free-DOF residual below 1e-5,
  reaction balance below 1e-5 and compliance reciprocity below 1e-6.
  Systems above 150,000 free DOFs use CG with a smoothed-aggregation AMG
  preconditioner on the rigid modes, the rest a sparse LU.
- **Code check.** `study/check_le10.py` solves NAFEMS LE10 (thick elliptic
  plate under pressure) with the same element and solver.

## Results

### NAFEMS LE10

| Mesh | DOFs | σyy at D | Error vs −5.38 MPa |
| --- | ---: | ---: | ---: |
| 0.2 m, 0.04 m at D | 14,466 | −5.442 MPa | +1.15% |
| 0.1 m, 0.02 m at D | 92,694 | −5.396 MPa | +0.29% |

Passes the 5% acceptance band.

### Source leg, CAD-Z (lateral) stiffness

| Target size | Tetrahedra | DOFs | Volume error | CAD-Z stiffness | Wall time | Peak RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2.0 mm | 19,454 | 107,835 | −0.041% | 0.4764 N/mm | 8 s | 2.4 GB |
| 1.414 mm | 45,071 | 233,760 | −0.039% | 0.4882 N/mm | 81 s | 2.5 GB |
| 1.0 mm | 108,567 | 529,410 | −0.030% | 0.4936 N/mm | 205 s | 5.1 GB |
| 0.707 mm | 282,290 | 1,308,123 | −0.014% | 0.4968 N/mm | 523 s | 6.1 GB |

The two finest meshes differ by 0.66%, inside the 1% criterion. Richardson
extrapolation over the last three levels gives an observed order of 1.45 and
**0.502 N/mm**.

The voxel grids give 0.4467, 0.4988 and 0.5208 N/mm at 0.75, 0.5 and
0.375 mm. Against the extrapolated tetrahedral value they are −11.0%, −0.6%
and **+3.8%**. The voxel sequence overshoots the body-fitted answer instead
of converging to it from below, so finer voxels alone do not fix its bias.
The two methods also load different patches: the exact foot ring has
434 mm² of surface in the tetrahedral meshes and 748 mm² as voxel faces at
0.5 mm. The stair-stepped fixture is a likely cause and belongs to the
fixture audit.

### Bore (8.5 mm at CAD X = 44 mm), stiffness retained

| Target size | Tetrahedra | Fx | Fy | Fz (CAD-Z) | Mx | My | Mz |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.414 mm | 46,042 | 98.52% | 100.49% | 99.93% | 99.31% | 100.22% | 100.39% |
| 1 mm | 111,264 | 98.35% | 100.27% | 99.70% | 99.16% | 100.00% | 100.17% |

Largest change between the two levels: 0.227 percentage points (criterion 0.25). The 0.707 mm bore solve was stopped: other jobs on the shared machine pushed it into swap.

Each mesh is generated independently, so retention carries remeshing noise:
removing material cannot stiffen a part, yet several directions read
slightly above 100%. That noise is a few tenths of a percentage point at
these sizes. Bore retention in CAD-Z is about 99.7–99.9% here, against
99.11–99.29% on the voxel grids.

### Curved-rib span

Not solved. gmsh rejects the exported STL
(`solo12-gait-topology-open-span-organic-45.stl`): reparametrization fails
with the default patch size, and with smaller patches or the STL surface
kept as-is the mesher reports intersecting facets. The thin rails are
narrower than the element sizes used here. The STL needs a
self-intersection check and repair before a body-fitted solve.

## Reproduce

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv-gait/bin/python study/check_le10.py
for size in 2.0 1.414 1.0 0.707; do
  .venv-gait/bin/python study/tet_reference.py solve source "$size"
done
for size in 1.414 1.0; do
  .venv-gait/bin/python study/tet_reference.py solve candidate "$size"
done
.venv-gait/bin/python study/tet_reference.py report
```

Run the solves one at a time. The 0.707 mm level peaks at about 6 GB.
Results are in `out/gait-fea/tet-reference.json` and the committed bundle
[results/tet-reference/results.json](results/tet-reference/results.json).

## Limits

The reference shares the voxel study's idealised fixture: a rigid socket
clamp and a rigid-mode traction on the foot ring. It checks discretisation,
not whether that fixture represents the robot. Elements are straight-sided
P2 on the faceted STL, which is the analysed geometry in both methods.
