"""NAFEMS LE10 thick plate under pressure, solved with the quadratic tet path.

Benchmark: NAFEMS, "The Standard NAFEMS Benchmarks", rev. 3 (1990), test LE10;
reproduced in ESRD's "Standard NAFEMS Benchmarks: Linear Elastic Tests", p. 30.
A quarter of an elliptic plate with an elliptic hole, 0.6 m thick
(z from -0.3 to 0.3). Inner ellipse (x/2)^2 + y^2 = 1, outer ellipse
(x/3.25)^2 + (y/2.75)^2 = 1. E = 210 GPa, nu = 0.3. Uniform 1 MPa normal
pressure on the upper face. Face y = 0: u_y = 0. Face x = 0: u_x = 0.
Outer curved face: u_x = u_y = 0. Outer edge on the mid-plane z = 0: u_z = 0.
Target: sigma_yy at D = (2, 0, 0.3) is -5.38 MPa.

Usage: python study/check_le10.py [global size] [size at D]   (metres)
"""

import sys
import time

import gmsh
import numpy as np
from skfem import Basis, FacetBasis, LinearForm

from tet_fem import facet_geometry, gmsh_tets, lame, solve, stiffness, tet_volumes, vector_basis

E, NU, PRESSURE, TARGET = 210e3, 0.3, 1.0, -5.38
D = np.array([2.0, 0.0, 0.3])


def build(size, size_d):
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        occ = gmsh.model.occ
        outer, inner = occ.addDisk(0, 0, -0.3, 3.25, 2.75), occ.addDisk(0, 0, -0.3, 2.0, 1.0)
        ring, _ = occ.cut([(2, outer)], [(2, inner)])
        quarter, _ = occ.intersect(ring, [(2, occ.addRectangle(0, 0, -0.3, 4, 4))])
        lower = occ.extrude(quarter, 0, 0, 0.3)
        middle = [entity for entity in lower if entity[0] == 2][0]
        occ.extrude([middle], 0, 0, 0.3)
        occ.removeAllDuplicates()
        occ.synchronize()
        point = gmsh.model.mesh.field.add("Distance")
        gmsh.model.mesh.field.setNumbers(point, "PointsList", [
            tag for _, tag in gmsh.model.getEntitiesInBoundingBox(1.99, -0.01, 0.29, 2.01, 0.01, 0.31, 0)])
        ramp = gmsh.model.mesh.field.add("Threshold")
        for name, value in (("InField", point), ("SizeMin", size_d), ("SizeMax", size),
                            ("DistMin", 0.02), ("DistMax", 0.6)):
            gmsh.model.mesh.field.setNumber(ramp, name, value)
        gmsh.model.mesh.field.setAsBackgroundMesh(ramp)
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
        gmsh.option.setNumber("Mesh.Optimize", 1)
        gmsh.model.mesh.generate(3)
        return gmsh_tets()
    finally:
        gmsh.finalize()


def components(basis):
    component = np.empty(basis.N, dtype=int)
    for axis, index in enumerate(basis.split_indices()):
        component[index] = axis
    return component


def run(size=0.1, size_d=0.01):
    start = time.perf_counter()
    mesh = build(size, size_d)
    tet_volumes(mesh)
    basis = vector_basis(mesh)
    component, locations = components(basis), basis.doflocs
    boundary = mesh.boundary_facets()
    centers, normals, _ = facet_geometry(mesh, boundary)
    corners = mesh.p.T[mesh.facets[:, boundary].T]
    on_outer = np.all(np.abs((corners[..., 0] / 3.25) ** 2 + (corners[..., 1] / 2.75) ** 2 - 1) < 1e-6, axis=1)
    fixed = []
    for facets, axes in ((boundary[np.abs(centers[:, 1]) < 1e-9], [1]),
                         (boundary[np.abs(centers[:, 0]) < 1e-9], [0]),
                         (boundary[on_outer], [0, 1])):
        dofs = basis.get_dofs(facets=facets).all()
        fixed.append(dofs[np.isin(component[dofs], axes)])
    x, y, z = locations
    midline = (np.abs(z) < 1e-9) & ((x / 3.25) ** 2 + (y / 2.75) ** 2 > 1 - 1e-3) & (component == 2)
    if not midline.any():
        raise ValueError("No mid-plane nodes on the outer edge.")
    fixed = np.unique(np.concatenate(fixed + [np.flatnonzero(midline)]))
    top = FacetBasis(mesh, basis.elem, facets=boundary[np.abs(centers[:, 2] - 0.3) < 1e-9], intorder=4)
    loads = LinearForm(lambda v, w: -PRESSURE * v[2]).assemble(top)[:, None]
    area = np.pi / 4 * (3.25 * 2.75 - 2.0 * 1.0)
    if abs(-loads.sum() / (PRESSURE * area) - 1) > 5e-3:
        raise ValueError(f"Pressure resultant {-loads.sum():.5f} N does not match the area {area:.5f}.")
    matrix = stiffness(basis, E, NU)
    u, _, residual, _ = solve(matrix, fixed, loads, np.zeros((basis.N, 6)))
    # Evaluate stress at every element corner, then average at D.
    vertices = np.array([[0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=float)
    corner_basis = Basis(mesh, basis.elem, quadrature=(vertices, np.ones(4)))
    grad = corner_basis.interpolate(u[:, 0]).grad
    lam, mu = lame(E, NU)
    sigma_yy = lam * (grad[0, 0] + grad[1, 1] + grad[2, 2]) + 2 * mu * grad[1, 1]
    node = int(np.argmin(np.linalg.norm(mesh.p.T - D, axis=1)))
    if np.linalg.norm(mesh.p[:, node] - D) > 1e-9:
        raise ValueError("Point D is not a mesh vertex.")
    element, corner = np.nonzero(mesh.t.T == node)
    value = float(sigma_yy[element, corner].mean())
    error = value / TARGET - 1
    print(f"LE10: {mesh.nelements:,} P2 tets, {basis.N:,} DOFs, residual {residual:.1e}, "
          f"sigma_yy(D) = {value:.4f} MPa vs {TARGET} ({error:+.2%}), {time.perf_counter() - start:.1f} s")
    if abs(error) > 0.05:
        raise ValueError("LE10 stress at D misses the 5% acceptance band.")
    return {"elements": int(mesh.nelements), "dofs": int(basis.N), "sigma_yy_d_mpa": value,
            "target_mpa": TARGET, "relative_error": float(error), "residual": residual}


if __name__ == "__main__":
    run(*map(float, sys.argv[1:3]))
