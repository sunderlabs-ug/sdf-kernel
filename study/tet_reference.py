"""Body-fitted quadratic tetrahedral reference for the lower-leg compliance.

Same fixture as elasticity.py: the raised knee socket (boundary facets with
centroid x^2 + y^2 < 81 mm^2 and z >= 9 mm) is rigidly clamped, and each unit
wrench about the foot centre is applied over the outer foot ring (12.5 to
14 mm from (160, 0) in XY, |n_z| < 0.5) as a traction that is a rigid-mode
field, integrated exactly on the quadratic facets.

Usage:
  python study/tet_reference.py solve VARIANT SIZE_MM   # one mesh level
  python study/tet_reference.py report                  # tables and checks
"""

import json
import resource
import sys
import time
from hashlib import sha256

import numpy as np
from skfem import FacetBasis, Functional, LinearForm

from elasticity import E, FOOT, MOMENT_SCALE, NU
from geometry import ROOT, read_geometry
from tet_fem import dof_rigid_modes, facet_geometry, mesh_stl, solve, stiffness, tet_volumes, vector_basis

SIZES = (2.0, 1.414, 1.0, 0.707)
VARIANTS = {"source": "source.json", "candidate": "candidate.json",
            "topology-open-span-0": "solo12-gait-topology-open-span-0.stl",
            "topology-open-span-organic-45": "solo12-gait-topology-open-span-organic-45.stl"}
CLAMP_Z = 9.0
DIRECTIONS = ("Fx", "Fy", "Fz", "Mx", "My", "Mz")


def mode_field(x, k):
    """Rigid mode k at points x (3, ...), matching elasticity.rigid_modes."""
    x = np.array(x)  # quadrature coordinates arrive as a DiscreteField
    if k < 3:
        value = np.zeros_like(x)
        value[k] = 1.0
        return value
    offset = (x - FOOT.reshape(3, *([1] * (x.ndim - 1)))) / MOMENT_SCALE
    axis = np.zeros(3)
    axis[k - 3] = 1.0
    return np.cross(axis, offset, axisb=0, axisc=0)


def foot_loads(basis, ring):
    facet = FacetBasis(basis.mesh, basis.elem, facets=ring, intorder=4)
    columns = [LinearForm(lambda v, w, k=k: sum(mode_field(w.x, k)[i] * v[i] for i in range(3))).assemble(facet)
               for k in range(6)]
    gram = np.array([[Functional(lambda w, a=a, b=b: np.einsum("i...,i...->...", mode_field(w.x, a),
                                                              mode_field(w.x, b))).assemble(facet)
                      for b in range(6)] for a in range(6)])
    loads = np.column_stack(columns) @ np.linalg.inv(gram)
    modes = dof_rigid_modes(basis, FOOT)
    if not np.allclose(modes.T @ loads, np.eye(6), atol=1e-10):
        raise ValueError("Foot traction does not recover the six prescribed wrench components.")
    return loads, modes, float(Functional(lambda w: 1.0 + 0 * w.x[0]).assemble(facet))


def geometry_hash(variant):
    actual = sha256((ROOT / VARIANTS[variant]).read_bytes()).hexdigest()
    if variant.startswith("topology-open-span-"):
        record = json.loads((ROOT / f"{variant}.json").read_text())
        if (record.get("checkedStlSha256") != actual or record.get("newOpenings") != 6
                or not record.get("minimumRailMm", 0) >= 1.0):
            raise ValueError("Unverified open span. Regenerate it with study/export_open_span.mjs.")
    return actual


def solve_level(variant, size):
    digest = geometry_hash(variant)
    vertices, faces, volume = read_geometry(variant)
    start = time.perf_counter()
    open_span = variant.startswith("topology-open-span-")
    mesh, volume_error = mesh_stl(vertices, faces, size, volume, open_span=open_span)
    min_jacobian = float(6 * tet_volumes(mesh).min())
    basis = vector_basis(mesh)
    boundary = mesh.boundary_facets()
    centers, normals, _ = facet_geometry(mesh, boundary)
    x, y, z = centers.T
    clamp = boundary[(x**2 + y**2 < 81) & (z >= CLAMP_Z)]
    radius = np.hypot(x - FOOT[0], y - FOOT[1])
    ring = boundary[(radius > 12.5) & (radius < 14.0) & (np.abs(normals[:, 2]) < 0.5)]
    fixed = basis.get_dofs(facets=clamp).all()
    if len(ring) < 6 or len(clamp) < 6 or np.intersect1d(fixed, basis.get_dofs(facets=ring).all()).size:
        raise ValueError("The knee and foot surface patches must be nonempty and disjoint.")
    loads, modes, ring_area = foot_loads(basis, ring)
    matrix = stiffness(basis, E, NU)
    u, reactions, residual, iterations = solve(matrix, fixed, loads, modes)
    equilibrium = float(np.max(np.abs(modes.T @ reactions + np.eye(6))))
    compliance = loads.T @ u
    reciprocity = float(np.linalg.norm(compliance - compliance.T) / np.linalg.norm(compliance))
    compliance = (compliance + compliance.T) / 2
    if equilibrium > 1e-5 or reciprocity > 1e-6 or np.linalg.eigvalsh(compliance).min() <= 0:
        raise ValueError(f"Checks failed: balance {equilibrium:.1e}, reciprocity {reciprocity:.1e}.")
    if geometry_hash(variant) != digest:
        raise ValueError(f"Geometry changed during the {variant} solve.")
    result = {
        "variant": variant, "size_mm": size, "tetrahedra": int(mesh.nelements),
        "minimum_jacobian_mm3": min_jacobian,
        "vertices": int(mesh.nvertices), "dofs": int(basis.N), "volume_error": volume_error,
        "clamp_facets": int(len(clamp)), "foot_facets": int(len(ring)), "foot_area_mm2": ring_area,
        "residual": residual, "reaction_balance_error": equilibrium, "reciprocity_error": reciprocity,
        "cg_iterations": iterations, "compliance": compliance.tolist(),
        "diagonal_stiffness": (1 / np.diag(compliance)).tolist(),
        "pure_cad_Z_stiffness_n_per_mm": float(1 / compliance[2, 2]),
        "geometry_sha256": digest,
        "wall_s": time.perf_counter() - start,
        "peak_rss_gb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**30,
    }
    (ROOT / f"tet-{variant}-{size:g}.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "compliance"}), flush=True)


def richardson(sizes, values):
    (h1, f1), (h2, f2), (h3, f3) = zip(sizes[-3:], values[-3:])
    ratio = h1 / h2
    if (not np.isclose(h2 / h3, ratio, rtol=1e-2) or (f2 - f1) * (f3 - f2) <= 0
            or abs(f3 - f2) >= abs(f2 - f1)):
        return None, None
    order = np.log((f2 - f1) / (f3 - f2)) / np.log(ratio)
    return float(order), float(f3 + (f3 - f2) / (ratio**order - 1))


def checked_levels(variant):
    paths = list(ROOT.glob(f"tet-{variant}-*.json"))
    if not paths:
        return []
    digest = geometry_hash(variant)
    levels = []
    for path in paths:
        row = json.loads(path.read_text())
        if row["variant"] != variant or row["geometry_sha256"] != digest:
            raise ValueError(f"Stale geometry in {path.name}. Rerun the affected mesh level.")
        if path.name != f"tet-{variant}-{row['size_mm']:g}.json":
            raise ValueError(f"Mesh size mismatch in {path.name}.")
        levels.append(row)
    return sorted(levels, key=lambda r: -r["size_mm"])


def report():
    levels = {name: checked_levels(name) for name in VARIANTS}
    source = levels["source"]
    if len(source) < 3:
        raise ValueError("Richardson analysis requires at least three source mesh levels.")
    sizes = [r["size_mm"] for r in source]
    stiff = [r["pure_cad_Z_stiffness_n_per_mm"] for r in source]
    order, extrapolated = richardson(sizes, stiff)
    finest_change = abs(stiff[-1] / stiff[-2] - 1)
    out = {"material": {"E_mpa": E, "nu": NU}, "clamp_z_mm": CLAMP_Z,
           "source_levels": [{k: v for k, v in r.items() if k != "compliance"} for r in source],
           "source_cad_z": {"observed_order": order, "richardson_n_per_mm": extrapolated,
                            "finest_pair_change": finest_change, "passes_1_percent": finest_change < 0.01},
           "retention": {}}
    by_size = {r["size_mm"]: r for r in source}
    for name in VARIANTS:
        if name == "source" or not levels[name]:
            continue
        rows = []
        for r in levels[name]:
            if r["size_mm"] not in by_size:
                raise ValueError(f"Missing source solve at {r['size_mm']:g} mm for {name}.")
            base = by_size[r["size_mm"]]
            rows.append({"size_mm": r["size_mm"], "tetrahedra": r["tetrahedra"], "dofs": r["dofs"],
                         "geometry_sha256": r["geometry_sha256"],
                         "retained": dict(zip(DIRECTIONS, np.divide(r["diagonal_stiffness"],
                                                                    base["diagonal_stiffness"]).tolist()))})
        change = (max(abs(rows[-1]["retained"][d] - rows[-2]["retained"][d]) for d in DIRECTIONS)
                  if len(rows) > 1 else None)
        out["retention"][name] = {"levels": rows, "finest_pair_max_change_pp": None if change is None else 100 * change,
                                  "passes_0_25_pp": change is not None and change < 0.0025}
    (ROOT / "tet-reference.json").write_text(json.dumps(out, indent=2) + "\n")
    bundle = ROOT.parents[1] / "study/results/tet-reference"
    bundle.mkdir(parents=True, exist_ok=True)
    (bundle / "results.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out["source_cad_z"], indent=2))
    for name, block in out["retention"].items():
        print(name, block["finest_pair_max_change_pp"],
              [{d: round(100 * v, 3) for d, v in row["retained"].items()} for row in block["levels"]])


if __name__ == "__main__":
    if sys.argv[1:2] == ["solve"] and len(sys.argv) == 4 and sys.argv[2] in VARIANTS:
        solve_level(sys.argv[2], float(sys.argv[3]))
    elif sys.argv[1:] == ["report"]:
        report()
    else:
        raise SystemExit(__doc__)
