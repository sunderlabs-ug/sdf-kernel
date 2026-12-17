"""Quadratic tetrahedral linear elasticity: gmsh meshing, assembly and solve.

Shared by the NAFEMS LE10 check and the body-fitted reference for the leg.
"""

import tempfile
from pathlib import Path

import gmsh
import numpy as np
from pyamg import smoothed_aggregation_solver
from scipy.sparse import diags
from scipy.sparse.linalg import cg, splu
from skfem import Basis, BilinearForm, ElementTetP2, ElementVector, MeshTet, asm
from skfem.helpers import ddot, sym_grad, trace

from elasticity import rigid_modes


def lame(e, nu):
    return e * nu / ((1 + nu) * (1 - 2 * nu)), e / (2 * (1 + nu))


def write_stl(path, vertices, faces):
    tri = vertices[faces].astype("<f4")
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    record = np.zeros(len(faces), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    record["n"], record["v"] = normal, tri
    with open(path, "wb") as handle:
        handle.write(b"\0" * 80 + np.uint32(len(faces)).tobytes() + record.tobytes())


def gmsh_tets():
    """Return the current gmsh model's linear tetrahedra as a MeshTet."""
    tags, coords, _ = gmsh.model.mesh.getNodes()
    points = coords.reshape(-1, 3)
    index = np.zeros(int(tags.max()) + 1, dtype=np.int64)
    index[tags.astype(np.int64)] = np.arange(len(tags))
    _, nodes = gmsh.model.mesh.getElementsByType(4)
    tets = index[nodes.astype(np.int64)].reshape(-1, 4)
    used, tets = np.unique(tets, return_inverse=True)
    tets = tets.reshape(-1, 4)
    points = points[used]
    a, b, c, d = (points[tets[:, i]] for i in range(4))
    det = np.einsum("ij,ij->i", b - a, np.cross(c - a, d - a))
    tets[det < 0] = tets[det < 0][:, [0, 2, 1, 3]]
    if np.any(np.abs(det) < 1e-12 * np.abs(det).max()):
        raise ValueError("Degenerate tetrahedra in the gmsh mesh.")
    return MeshTet(points.T.copy(), tets.T.copy())


def tet_volumes(mesh):
    p = mesh.p.T[mesh.t.T]
    det = np.einsum("ij,ij->i", p[:, 1] - p[:, 0], np.cross(p[:, 2] - p[:, 0], p[:, 3] - p[:, 0]))
    if det.min() <= 0:
        raise ValueError("Non-positive tetrahedron Jacobian.")
    return det / 6


def mesh_stl(vertices, faces, size, stl_volume, *, open_span=False):
    """Remesh a closed STL into tetrahedra of target edge length `size` (mm).

    The STL triangles are classified into smooth patches (40 degree feature
    angle) and reparametrized, so the new surface vertices lie on the STL.
    """
    with tempfile.TemporaryDirectory() as directory:
        path = str(Path(directory) / "part.stl")
        write_stl(path, vertices, faces)
        gmsh.initialize()
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            if open_span:
                # Keep thin window walls in small, reproducible surface patches.
                # A chart spanning the full rib can fold during reparametrization.
                gmsh.option.setNumber("General.NumThreads", 1)
                gmsh.option.setNumber("Mesh.ReparamMaxTriangles", 5000)
            gmsh.merge(path)
            gmsh.model.mesh.classifySurfaces(40 * np.pi / 180, True, True, np.pi)
            gmsh.model.mesh.createGeometry()
            surfaces = [tag for _, tag in gmsh.model.getEntities(2)]
            gmsh.model.geo.addVolume([gmsh.model.geo.addSurfaceLoop(surfaces)])
            gmsh.model.geo.synchronize()
            gmsh.option.setNumber("Mesh.MeshSizeMin", size)
            gmsh.option.setNumber("Mesh.MeshSizeMax", size)
            gmsh.option.setNumber("Mesh.Algorithm", 6)
            gmsh.option.setNumber("Mesh.Algorithm3D", 1)
            gmsh.option.setNumber("Mesh.Optimize", 1)
            gmsh.model.mesh.generate(3)
            mesh = gmsh_tets()
        finally:
            gmsh.finalize()
    volume = tet_volumes(mesh).sum()
    error = volume / stl_volume - 1
    if abs(error) > 1e-3:
        raise ValueError(f"Tet volume differs from the STL by {error:.3%} at size {size} mm.")
    return mesh, float(error)


def vector_basis(mesh):
    basis = Basis(mesh, ElementVector(ElementTetP2()), intorder=2)
    if not np.array_equal(np.stack(basis.split_indices(), axis=1).ravel(), np.arange(basis.N)):
        raise ValueError("Expected DOFs ordered by location and axis.")
    return basis


def stiffness(basis, e, nu, chunk=20_000):
    lam, mu = lame(e, nu)

    @BilinearForm
    def form(u, v, w):
        strain_u, strain_v = sym_grad(u), sym_grad(v)
        return 2 * mu * ddot(strain_u, strain_v) + lam * trace(strain_u) * trace(strain_v)

    matrix = None
    for start in range(0, basis.mesh.nelements, chunk):
        part = Basis(basis.mesh, basis.elem, intorder=2,
                     elements=np.arange(start, min(start + chunk, basis.mesh.nelements)))
        piece = asm(form, part).tocsr()
        matrix = piece if matrix is None else matrix + piece
    return matrix


def solve(matrix, fixed, loads, near_null):
    """Solve K u = f with u = 0 on `fixed`; returns u, reactions, residual."""
    free = np.setdiff1d(np.arange(matrix.shape[0]), fixed)
    k = matrix[free][:, free].tocsr()
    scale = 1 / np.sqrt(k.diagonal())
    scaled = (diags(scale) @ k @ diags(scale)).tocsr()
    del k
    u = np.zeros_like(loads)
    rhs = scale[:, None] * loads[free]
    iterations = []
    if len(free) < 150_000:
        factor = splu(scaled.tocsc(), permc_spec="MMD_AT_PLUS_A",
                      diag_pivot_thresh=0, options={"SymmetricMode": True})
        u[free] = scale[:, None] * factor.solve(rhs)
    else:
        whole_nodes = np.all(np.isin(np.bincount(fixed // 3, minlength=matrix.shape[0] // 3), (0, 3)))
        if whole_nodes:
            scaled = scaled.tobsr(blocksize=(3, 3))
        amg = smoothed_aggregation_solver(scaled, B=near_null[free] / scale[:, None], max_coarse=300)
        preconditioner = amg.aspreconditioner()
        for j in range(rhs.shape[1]):
            count = [0]
            solution, info = cg(scaled, rhs[:, j], M=preconditioner, rtol=1e-10, maxiter=3000,
                                callback=lambda _: count.__setitem__(0, count[0] + 1))
            if info != 0:
                raise ValueError(f"CG failed for load {j}: {info}")
            iterations.append(count[0])
            u[free, j] = scale * solution
    reactions = matrix @ u - loads
    residual = np.linalg.norm(reactions[free], axis=0) / np.linalg.norm(loads, axis=0)
    if residual.max() > 1e-5:
        raise ValueError(f"Free-DOF residual check failed: {residual.max():.2e}")
    return u, reactions, float(residual.max()), iterations


def dof_rigid_modes(basis, origin):
    return rigid_modes(basis.doflocs[:, ::3].T, origin)


def facet_geometry(mesh, facets):
    p = mesh.p.T[mesh.facets[:, facets].T]
    normal = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    area = np.linalg.norm(normal, axis=1) / 2
    return p.mean(axis=1), normal / (2 * area[:, None]), area
