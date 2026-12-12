"""SIMP compliance topology optimisation on voxel grids.

Trilinear hexahedra (scikit-fem element matrix), linear cone density filter,
tanh Heaviside projection with beta continuation, and an optimality-criteria
update. Linear systems use a direct LU when small and otherwise CG with a
smoothed-aggregation AMG preconditioner and the six rigid-body modes.
"""

import time

import numpy as np
from pyamg import smoothed_aggregation_solver
from scipy import sparse
from scipy.ndimage import convolve
from scipy.sparse.linalg import cg, splu
from skfem import Basis, ElementHex1, ElementVector, MeshHex, asm
from skfem.models.elasticity import lame_parameters, linear_elasticity

CORNERS = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
E_MIN = 1e-9  # void stiffness relative to the solid
DIRECT_LIMIT = 60_000


def element_stiffness(h, modulus, poisson):
    """24x24 stiffness of one cube of side h, dofs ordered (corner in CORNERS, axis)."""
    mesh = MeshHex.init_tensor(*[np.array([0.0, h])] * 3)
    basis = Basis(mesh, ElementVector(ElementHex1()), intorder=2)
    matrix = asm(linear_elasticity(*lame_parameters(modulus, poisson)), basis).toarray()
    order = [np.flatnonzero(np.all(np.isclose(mesh.p.T, corner * h), axis=1))[0] for corner in CORNERS]
    dofs = np.array([[basis.nodal_dofs[axis, node] for axis in range(3)] for node in order]).ravel()
    return matrix[np.ix_(dofs, dofs)]


class Model:
    """Active elements of a problem, their dofs, supports and load cases."""

    def __init__(self, problem):
        self.problem = problem
        self.active, self.design, self.solid = problem.masks()
        elements = np.argwhere(self.active)
        node_shape = np.array(problem.shape) + 1
        corner_ids = np.ravel_multi_index((elements[:, None, :] + CORNERS).transpose(2, 0, 1), node_shape)
        used, local = np.unique(corner_ids, return_inverse=True)
        local = local.reshape(-1, 8)
        h = problem.voxel_mm
        self.xyz = np.asarray(problem.origin) + h * np.column_stack(np.unravel_index(used, node_shape))
        self.edof = (3 * local[:, :, None] + np.arange(3)).reshape(-1, 24).astype(np.int64)
        self.ndof = 3 * len(used)
        solid_nodes = np.zeros(len(used), bool)
        solid_nodes[local[self.solid[tuple(elements.T)]].ravel()] = True
        fixed = solid_nodes & (problem.fixed(self.xyz) <= 0)
        if not fixed.any():
            raise ValueError(f"{problem.name}: no passive-solid nodes in the fixed region.")
        self.free_nodes = ~fixed
        self.free = np.flatnonzero(np.repeat(self.free_nodes, 3))
        self.loads, self.case_names = self._loads(solid_nodes)
        self.ke = element_stiffness(h, problem.material.modulus_mpa, problem.material.poisson)
        self._pattern()

    def _loads(self, solid_nodes):
        names, columns = [], []
        for name, components in self.problem.load_cases.items():
            column = np.zeros((len(self.xyz), 3))
            for load in components:
                nodes = np.flatnonzero(solid_nodes & (load.region(self.xyz) <= 0))
                if not len(nodes):
                    raise ValueError(f"{self.problem.name}/{name}: load patch has no passive-solid nodes.")
                column[nodes] += load.nodal(self.xyz[nodes])
            names.append(name)
            columns.append(column.ravel())
        return np.column_stack(columns), names

    def _pattern(self):
        """Map each element's 8x8 node blocks to their slot in the free-node BSR matrix."""
        nodes = self.edof[:, ::3] // 3
        remap = np.full(len(self.xyz), -1, np.int64)
        remap[self.free_nodes] = np.arange(self.free_nodes.sum())
        local = remap[nodes]
        rows, cols = np.repeat(local, 8, axis=1).ravel(), np.tile(local, (1, 8)).ravel()
        self.keep = np.flatnonzero((rows >= 0) & (cols >= 0))
        n = int(self.free_nodes.sum())
        keys, slot = np.unique(rows[self.keep] * n + cols[self.keep], return_inverse=True)
        self.slot = slot.astype(np.int64)
        self.indices = (keys % n).astype(np.int32)
        self.indptr = np.searchsorted(keys // n, np.arange(n + 1)).astype(np.int32)
        self.blocks = self.ke.reshape(8, 3, 8, 3).transpose(0, 2, 1, 3).reshape(64, 9)
        modes = self.xyz - self.xyz.mean(axis=0)
        modes /= np.abs(modes).max()
        rigid = np.zeros((len(self.xyz), 3, 6))
        rigid[:, :, :3] = np.eye(3)
        rigid[:, :, 3:] = np.cross(np.eye(3)[None, :, :], modes[:, None, :]).transpose(0, 2, 1)
        self.rigid = rigid.reshape(-1, 6)[self.free]

    def stiffness(self, scale):
        data = np.empty((len(self.indices), 9))
        for component in range(9):
            weights = (scale[:, None] * self.blocks[None, :, component]).ravel()[self.keep]
            data[:, component] = np.bincount(self.slot, weights=weights, minlength=len(self.indices))
        n = 3 * len(self.indptr) - 3
        return sparse.bsr_matrix((data.reshape(-1, 3, 3), self.indices, self.indptr), shape=(n, n))

    def solve(self, scale, guess=None, rtol=1e-8):
        """Displacements (ndof x cases) for element stiffness scales; returns (U, residual, cg its)."""
        matrix = self.stiffness(scale)
        rhs = self.loads[self.free]
        u = np.zeros((self.ndof, rhs.shape[1]))
        iterations = 0
        if len(self.free) <= DIRECT_LIMIT:
            u[self.free] = splu(matrix.tocsc()).solve(rhs)
        else:
            d = 1 / np.sqrt(matrix.diagonal())
            scaled = sparse.diags(d) @ matrix @ sparse.diags(d)
            amg = smoothed_aggregation_solver(scaled.tobsr(blocksize=(3, 3)), B=self.rigid / d[:, None],
                                              max_coarse=500)
            preconditioner = amg.aspreconditioner()
            for j in range(rhs.shape[1]):
                count = [0]
                x0 = None if guess is None else guess[self.free, j] / d
                y, info = cg(scaled, d * rhs[:, j], x0=x0, M=preconditioner, rtol=rtol, maxiter=2000,
                             callback=lambda _: count.__setitem__(0, count[0] + 1))
                if info != 0:
                    raise ValueError(f"CG did not converge for load case {j} (info {info}).")
                u[self.free, j] = d * y
                iterations += count[0]
        residual = np.linalg.norm(matrix @ u[self.free] - rhs, axis=0) / np.linalg.norm(rhs, axis=0)
        return u, float(residual.max()), iterations

    def energies(self, u):
        """Per-element u_e^T K_e u_e summed over load cases, at full stiffness."""
        ue = u[self.edof]
        return np.einsum("eal,ab,ebl->e", ue, self.ke, ue)


class Filter:
    """Linear cone filter over the active elements, and its adjoint."""

    def __init__(self, active, radius):
        r = int(np.floor(radius))
        offsets = np.arange(-r, r + 1)
        d = np.sqrt(sum(np.meshgrid(offsets, offsets, offsets, indexing="ij")[i] ** 2 for i in range(3)))
        self.kernel = np.maximum(0.0, radius - d)
        self.active = active.astype(float)
        self.norm = convolve(self.active, self.kernel, mode="constant")
        self.norm[~active] = 1.0

    def forward(self, x):
        return convolve(x * self.active, self.kernel, mode="constant") / self.norm

    def backward(self, g):
        return self.active * convolve(g / self.norm, self.kernel, mode="constant")


def project(x, beta, eta=0.5):
    a, b = np.tanh(beta * eta), np.tanh(beta * (1 - eta))
    value = (a + np.tanh(beta * (x - eta))) / (a + b)
    slope = beta * (1 - np.tanh(beta * (x - eta)) ** 2) / (a + b)
    return value, slope


def physical(x, filt, beta, solid):
    rho, slope = project(filt.forward(x), beta)
    rho[solid] = 1.0
    slope[solid] = 0.0
    return rho, slope


def evaluate(model, filt, x, beta, penal=3.0, guess=None, rtol=1e-8):
    """Compliance and its gradient with respect to the design variables."""
    rho, slope = physical(x, filt, beta, model.solid)
    r = rho[model.active]
    u, residual, its = model.solve(E_MIN + r**penal * (1 - E_MIN), guess, rtol)
    energy = model.energies(u)
    compliance = float(np.sum((E_MIN + r**penal * (1 - E_MIN)) * energy))
    g = np.zeros(x.shape)
    g[model.active] = -penal * r ** (penal - 1) * (1 - E_MIN) * energy
    gradient = filt.backward(g * slope) * model.design
    return compliance, gradient, rho, u, residual, its


def columns(problem, design):
    """Group id per design voxel: voxels sharing a line along `extrude_axis` share one id."""
    idx = np.argwhere(design)
    if problem.extrude_axis is None:
        return np.arange(len(idx))
    keep = [a for a in range(3) if a != problem.extrude_axis]
    flat = np.ravel_multi_index(idx[:, keep].T, [problem.shape[a] for a in keep])
    return np.unique(flat, return_inverse=True)[1]


MOVES = {8: 0.06, 16: 0.025}  # smaller OC steps once the projection is sharp, against oscillation


def optimize(problem, max_iter=100, beta_every=20, beta_max=16, move=0.2, penal=3.0, rtol=1e-6, log=print):
    model = Model(problem)
    group = columns(problem, model.design)
    filt = Filter(model.active, problem.filter_voxels)
    vf = problem.volume_fraction
    x = np.where(model.design, vf, 0.0) + model.solid
    beta, u, history = 1.0, None, []
    start = time.perf_counter()
    for iteration in range(1, max_iter + 1):
        c, dc, rho, u, residual, its = evaluate(model, filt, x, beta, penal, u, rtol)
        _, slope = physical(x, filt, beta, model.solid)
        dv = filt.backward(slope * model.design) * model.design
        dc, dv = np.minimum(dc, 0)[model.design], np.maximum(dv, 1e-12)[model.design]
        dc, dv = np.bincount(group, dc)[group], np.bincount(group, dv)[group]
        step = MOVES.get(beta, move)
        dc /= -dc.mean() if dc.mean() < 0 else 1.0
        dv /= dv.mean()
        xd = x[model.design]
        lo, hi = 1e-12, 1e12
        while hi / lo > 1 + 1e-6:
            lam = np.sqrt(lo * hi)
            trial = np.clip(xd * np.sqrt(-dc / (lam * dv)), np.maximum(0, xd - step), np.minimum(1, xd + step))
            candidate = x.copy()
            candidate[model.design] = trial
            volume = physical(candidate, filt, beta, model.solid)[0][model.design].mean()
            lo, hi = (lam, hi) if volume > vf else (lo, lam)
        change = float(np.abs(trial - xd).max())
        x[model.design] = trial
        grey = float(np.mean(4 * rho[model.design] * (1 - rho[model.design])))
        history.append({"iteration": iteration, "beta": beta, "compliance_nmm": c, "change": change,
                        "volume_fraction": float(rho[model.design].mean()), "grey": grey,
                        "residual": residual, "cg_iterations": its,
                        "seconds": time.perf_counter() - start})
        log(f"{problem.name} it {iteration:3d} beta {beta:4.0f} c {c:.5g} vol {history[-1]['volume_fraction']:.3f} "
            f"change {change:.3f} grey {grey:.3f} cg {its} t {history[-1]['seconds']:.0f}s")
        if beta >= beta_max and change < 1e-3:
            break
        if iteration % beta_every == 0 and beta < beta_max:
            beta *= 2
    return model, filt, x, beta, history
