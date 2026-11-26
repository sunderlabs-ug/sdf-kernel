# Structural design tools and approaches

Reviewed 26 November 2026. Vendor capabilities below come from public product
documentation. No vendor was run on the Solo leg, so speed, accuracy, and
commercial comparisons would require a matched benchmark.

## Products

| Product | Documented workflow | Relevance to Sunderlabs |
| --- | --- | --- |
| Ansys Discovery | Direct modeling with live GPU simulation during exploration, body-fitted refinement, topology optimization, and design variations. [Discovery documentation](https://ansyshelp.ansys.com/public/Views/Secured/corp/v252/en/discovery/UDA/user_manual/general/topics/c_introduction.html) | Closest benchmark for changing a shape and seeing the structural response across two levels of fidelity. |
| nTop | Implicit and field-based geometry, reusable workflows, integrated static, modal and thermal FEA, topology optimization, and CAD export. Partners can analyze the implicit geometry directly. [Simulation](https://www.ntop.com/software/capabilities/simulation/) · [Platform](https://www.ntop.com/platform/) | Closest match to the proposed implicit geometry engine. Procedural fields, lattice design, and headless workflows already exist commercially. |
| Autodesk Fusion | Minimize mass or maximize stiffness against a target mass. Preserve and obstacle regions, manufacturing constraints, outcome exploration, and design-to-manufacture workflows. [Objectives](https://help.autodesk.com/cloudhelp/ENU/Fusion-GenerativeDesign/files/GD-OBJECTIVES.htm) · [Manufacturing constraints](https://www.autodesk.com/products/fusion-360/blog/generative-design-introduction/) | Reference for defining what may change, comparing variants, and returning a part to an existing manufacturing workflow. |
| Altair Inspire and SimSolid | Multiple structural load cases, minimum thickness, symmetry, draw direction, and shape exploration. SimSolid offers adaptive solution passes for structural and modal analysis. [Inspire topology tutorial](https://www.2024.help.altair.com/2024/inspire/en_us/topics/inspire/tutorials/tut_maxstiff_overview_c.htm) · [SimSolid settings](https://help.altair.com/2026/inspire/en_us/topics/inspire/structure/solution_settings_t.htm) | Reference for load-case and manufacturing constraints, along with checking resolution on larger assemblies. |
| Intact.Simulation and LevelOpt | Immersed finite elements directly on CAD, implicit geometry or meshes. Level-set optimization evolves a smooth boundary on a separate design grid. [Immersed Method of Moments](https://www.intact-solutions.com/intact_docs/about/core_technology.html) · [LevelOpt](https://www.intact-solutions.com/intact_docs/about/levelopt_capabilities.html) | Closest technical comparator to an implicit geometry and analysis grid sharing a fast workflow. |
| SimScale with Onshape | Programmatic updates of parametric CAD, cloud multiphysics, and parallel evaluation of designs via an API. [Design exploration](https://www.simscale.com/use-cases/design-exploration/) · [Onshape case study](https://www.simscale.com/blog/design-space-exploration-and-performance-optimization-in-the-cloud/) | A design study can orchestrate mature solvers without owning the entire CAD and FEA stack. |

## Methods

- **Section-based mechanics and a discrete parametric sweep.** The prototype
  preserves the source envelope except for the bore and ranks a finite set of
  editable geometries. The beam model gives fast global bending estimates. A
  controlled fixture and a 3D reference are needed before the rankings can
  guide robot hardware decisions.
- **3D finite elements and parametric optimization.** Use a body-fitted
  tetrahedral mesh or an immersed grid to resolve the eye, ribs, and cutout.
  With only 61 candidates, a sweep is transparent. With many dimensions or
  costly evaluations, a surrogate or adaptive sampler can prioritize the next
  batch, with a full solve used to confirm selected designs.
  [Discovery refinement](https://ansyshelp.ansys.com/public/Views/Secured/corp/v252/en/discovery/UDA/user_manual/general/topics/c_introduction.html) · [SimScale design exploration](https://www.simscale.com/use-cases/design-exploration/)
- **Density topology optimization.** Optimize material distribution over
  cells in a permitted region, commonly against compliance and a mass or
  volume target. Filtering controls the feature scale. The open DTU
  implementations provide a benchmark for a small reference problem.
  [DTU top88](https://www.topopt.mek.dtu.dk/apps-and-software/efficient-topology-optimization-in-matlab) · [DTU top99neo](https://arxiv.org/abs/2005.05436)
- **Level-set topology optimization.** Move the boundary of the solid
  directly. A future design domain could preserve the two mounts and evolve
  the web and ribs. This fits the existing signed-distance-field research,
  but would need physics sensitivities and geometric constraints beyond the
  current classifier. [Intact LevelOpt](https://www.intact-solutions.com/intact_docs/about/levelopt_capabilities.html)
- **Robot morphology and control co-design.** Rank a part in the context of
  robot tasks such as actuator load or locomotion energy across
  tasks. Prior work already jointly optimizes morphology and control.
  [MIT differentiable robot hand](https://diffhand.csail.mit.edu/) · [Morphological pretraining research](https://arxiv.org/abs/2502.10862)

## Product implication

Live simulation, implicit geometry, optimization, and manufacturing controls
are established features. A Sunderlabs hypothesis worth testing is a bounded
robot design study that links CAD edits to load cases from robot simulation,
carries mass and inertia back into the simulator, and reports whether the
hardware change improves the task metric. The first evidence would be whether
a Pareto choice from the fast solver still ranks well under a shared 3D fixture,
then under representative loads from the robot. No vendor gap or uniqueness
claim follows from this scan.
