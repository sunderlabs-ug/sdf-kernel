"""Small-strain isotropic elasticity on active cubic voxels, in N, mm and MPa."""

from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np

if not __package__:  # study/*.py entry points run directly from the study directory
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from topopt.gmg import Solver
from topopt.voxel import CORNERS, element_stiffness

E, NU = 1650.0, 0.39
FOOT = np.array([160.0, 0.0, 0.0])
MOMENT_SCALE = 100.0  # load basis uses 100 N mm per unit moment
# MeshHex connectivity to lexicographic xyz.
ORDER = [0, 3, 1, 5, 2, 6, 4, 7]


def rigid_modes(points, origin):
    offset = (points - origin) / MOMENT_SCALE
    translations = np.broadcast_to(np.eye(3), (len(points), 3, 3))
    rotations = np.cross(np.eye(3)[None, :, :], offset[:, None, :]).transpose(0, 2, 1)
    return np.concatenate((translations, rotations), axis=2).reshape(-1, 6)


class Voxels:
    """Keep the original element order for stress and topology postprocessing."""

    def __init__(self, points, cells):
        self.mesh = SimpleNamespace(p=points.T, t=cells.T)
        self.h = h = float(points[cells[0, 2], 0] - points[cells[0, 0], 0])
        if not h > 0:
            raise ValueError("Expected a positive voxel pitch.")
        origin = points.min(axis=0)
        self.indices = np.rint((points - origin) / h).astype(np.int32)
        if not np.allclose(points, origin + h * self.indices, rtol=0, atol=1e-8):
            raise ValueError("Expected an axis-aligned cubic grid.")
        self.cells = np.ascontiguousarray(cells[:, ORDER], np.int32)
        base = self.indices[self.cells[:, 0]]
        for corner, nodes in zip(CORNERS, self.cells.T):
            if not np.array_equal(self.indices[nodes], base + corner):
                raise ValueError("Invalid MeshHex voxel connectivity.")

    @property
    def element_dofs(self):
        return (self.mesh.t.T[:, :, None] * 3 + np.arange(3, dtype=np.int32)).reshape(-1, 24).T

    def solver(self, fixed, e, nu):
        solver = Solver(self.indices, self.cells, fixed, element_stiffness(self.h, e, nu))
        solver.update(np.ones(len(self.cells)))
        return solver


def fixtures(basis, clamp_z=9.0):
    """Find exposed faces from the occupancy mask, without a global facet table."""
    points, cells = basis.mesh.p.T, basis.cells
    coords = basis.indices[cells[:, 0]] + 1
    occupied = np.zeros(basis.indices.max(axis=0) + 2, bool)
    occupied[tuple(coords.T)] = True
    weights = np.zeros(len(points))
    clamp = np.zeros(len(points), bool)
    for axis in range(3):
        for side in range(2):
            neighbor = coords.copy()
            neighbor[:, axis] += 2 * side - 1
            exposed = ~occupied[tuple(neighbor.T)]
            faces = cells[exposed][:, CORNERS[:, axis] == side]
            x, y, z = points[faces].mean(axis=1).T
            clamp[faces[(x*x + y*y < 81) & (z >= clamp_z)]] = True
            if axis != 2:
                radius = np.hypot(x - FOOT[0], y - FOOT[1])
                ring = faces[(radius > 12.5) & (radius < 14.0)]
                np.add.at(weights, ring.ravel(), basis.h**2 / 4)
    if not clamp.any() or np.count_nonzero(weights) < 6 or np.any(weights[clamp] > 0):
        raise ValueError("The knee and foot surface patches must be nonempty and disjoint.")
    return np.flatnonzero(np.repeat(clamp, 3)), weights


def solve_loads(basis, fixed_dofs, loads, e=E, nu=NU):
    """Solve the existing MeshHex bar, structure and live-editor fixtures."""
    voxels = Voxels(basis.mesh.p.T, basis.mesh.t.T)
    solver = voxels.solver(fixed_dofs, e, nu)
    u, residual, _ = solver.solve(loads)
    return u, solver.level.tiles(u) - loads, residual


def load_basis(points, weights):
    modes = rigid_modes(points, FOOT)
    weighted = modes * np.repeat(weights, 3)[:, None]
    loads = np.linalg.solve(modes.T @ weighted, weighted.T).T
    if not np.allclose(modes.T @ loads, np.eye(6), atol=1e-10):
        raise ValueError("Foot traction does not recover the six prescribed wrench components.")
    return loads, modes


def setup(points, cells, clamp_z=9.0):
    basis = Voxels(points, cells)
    fixed, weights = fixtures(basis, clamp_z)
    ring = np.flatnonzero(weights)
    ring_dofs = (3 * ring[:, None] + np.arange(3)).ravel()
    patch, _ = load_basis(points[ring], weights[ring])
    solver = basis.solver(fixed, E, NU)
    # Stream the six wrenches through one hierarchy. Only the displacement
    # basis must remain resident; reactions and tractions are patch-local.
    u = np.empty((3 * len(points), 6), order="F")
    force = np.zeros((len(u), 1))
    reactions = np.empty((len(fixed), 6))
    residual = 0.0
    iterations = []
    for j in range(6):
        force[ring_dofs, 0] = patch[:, j]
        solution, error, count = solver.solve(force)
        u[:, j] = solution[:, 0]
        reactions[:, j] = solver.level.tiles(solution)[fixed, 0]
        residual = max(residual, error)
        iterations.append(count)
        del solution
    modes = rigid_modes(points[fixed[::3] // 3], FOOT)
    equilibrium = np.max(np.abs(modes.T @ reactions + np.eye(6)))
    if equilibrium > 1e-5:
        raise ValueError(f"Foot load and knee reactions do not equilibrate: {equilibrium:.2e}")
    compliance = patch.T @ u[ring_dofs]
    reciprocity = np.linalg.norm(compliance - compliance.T) / np.linalg.norm(compliance)
    compliance = (compliance + compliance.T) / 2
    if reciprocity > 1e-6 or np.linalg.eigvalsh(compliance).min() <= 0:
        raise ValueError(f"Invalid generalized compliance: reciprocity error {reciprocity:.2e}.")
    return basis, u, compliance, {
        "nodes": len(points), "hexahedra": len(cells), "clamp_nodes": len(fixed) // 3,
        "foot_nodes": len(ring), "foot_area_mm2": float(weights.sum()),
        "residual": residual, "cg_iterations": iterations,
        "reaction_balance_error": float(equilibrium), "reciprocity_error": float(reciprocity),
    }


def von_mises(basis, displacement):
    """Q1 gradient at cell centres, in bounded batches."""
    derivative = (2 * CORNERS - 1) / (4 * basis.h)
    u = displacement.reshape(-1, 3)
    result = np.empty(len(basis.cells))
    for start in range(0, len(result), 8192):
        batch = slice(start, start + 8192)
        grad = derivative.T @ u[basis.cells[batch]]
        strain = 0.5 * (grad + grad.swapaxes(1, 2))
        dev = strain - np.eye(3) * np.trace(strain, axis1=1, axis2=2)[:, None, None] / 3
        result[batch] = E / (2 * (1 + NU)) * np.sqrt(6 * np.einsum("ijk,ijk->i", dev, dev))
    return result
