# Solo lower leg bending study

The design sweep evaluates the published solid, then bores at CAD stations
X = 28, 36, and 44 mm. Each station covers diameters from 0.5 to 10 mm in
0.5 mm steps. The other attachment geometry stays as published.

## Screening model

- Clamp displacement and rotation at CAD X = 0 mm. Apply a 1 N transverse
  force along CAD Z at X = 160 mm. This is a defined cantilever fixture,
  independent of the installed robot's joint constraints and gait loads.
- Assume homogeneous isotropic PA12 using EOS PA 2200 nominal parameters.
  Young's modulus is 1,650 MPa and density is 0.93 g/cm³. These are study
  inputs. The original part's printed material, orientation and properties
  are separate measurements. [EOS material data](https://store.eos.info/collections/eos-polymer-powders/products/pa-2200-polyamide-12)
- Use the actual edited triangle surface to compute cross-sectional areas and
  centroidal second moments. Orient section boundary segments by triangle
  winding so inner loops subtract. Compute the effective bending inertia
  about Y as `Iyy − Iyz²/Izz`.
- Integrate tip flexibility using the Euler–Bernoulli beam energy formula
  `C = ∫ (160 − x)² / (E I_eff(x)) dx`, with two Gauss points in intervals
  up to 0.5 mm. Stiffness is `1/C` and deflection is `F C`.
- Rank by lower mass and higher bending stiffness. The frontier excludes
  designs dominated in both objectives, with a 1 μg mass tie tolerance.
  The studio picks the lightest frontier design meeting the stiffness floor.

## Local results

| Candidate | Estimated mass | Modeled stiffness | Retained stiffness |
| --- | ---: | ---: | ---: |
| Source STL | 18.175 g | 0.52525 N/mm | 100% |
| Lightest at a 99.5% floor, 8.5 mm at X = 44 | 18.017 g | 0.52291 N/mm | 99.55% |
| Lightest sampled, 10 mm at X = 44 | 17.956 g | 0.52199 N/mm | 99.38% |

There are 21 nondominated options out of 61 tested. The 99.5% choice saves
0.158 g (0.87%). Refining integration intervals from 0.5 mm to 0.125 mm
changed all results by at most 0.00154% in relative stiffness and preserved
that choice. The translated rectangular cantilever agrees with the analytic
solution. Use `npm run verify` to reproduce both checks.

The model estimates global bending in one load direction. Local stress,
joint contact, shear, print anisotropy, strength, fatigue and impact require
additional modeling and measurements. Numerical refinement measures
integration sensitivity within this beam model.

The [gait and 3D FEA follow-up](../study/README.md) retested the 8.5 mm
candidate. It retained 99.11–99.29% of source bending stiffness on the
two 3D grids, below the 99.5% screening target.
