"""SIMP compliance topology optimisation on voxel grids.

Trilinear hexahedra (scikit-fem element matrix), linear cone density filter,
tanh Heaviside projection with beta continuation, and an optimality-criteria
update. Matrix-free block PCG uses a geometric multigrid V-cycle.
"""

import time

import numpy as np
from scipy import sparse
from scipy.spatial import cKDTree

from .gmg import Solver
from .domain import Resolved
from .voxel import element_stiffness

E_MIN = 1e-9  # void stiffness relative to the solid


class Model:
    """Active elements of a problem, their dofs, supports and load cases."""

    def __init__(self, problem):
        self.problem = problem
        self.grid = Resolved(problem)
        grid = self.grid
        self.active, self.design, self.solid = grid.active, grid.design, grid.solid
        self.xyz, self.ndof, self.free = grid.xyz, grid.ndof, grid.free
        self.loads, self.case_names = grid.loads, grid.case_names
        self.edof = (3 * grid.cells[:, :, None] + np.arange(3, dtype=np.int32)).reshape(-1, 24)
        self.ke = element_stiffness(problem.voxel_mm, problem.material.modulus_mpa, problem.material.poisson)
        self.solver = Solver(grid.indices, grid.cells, np.flatnonzero(np.repeat(~grid.free_nodes, 3)), self.ke)

    def solve(self, scale, guess=None, rtol=1e-8):
        self.solver.update(scale)
        return self.solver.solve(self.loads, guess, rtol)

    def energies(self, u):
        """Per-element u_e^T K_e u_e summed over load cases, at full stiffness."""
        ue = u[self.edof]
        return np.einsum("eal,eal->e", ue, self.ke @ ue)


class Filter:
    """Linear cone filter over the active elements, and its adjoint."""

    def __init__(self, active, radius):
        self.active = active
        tree = cKDTree(np.argwhere(active))
        matrix = tree.sparse_distance_matrix(tree, radius, output_type="coo_matrix").tocsr()
        matrix.data = radius - matrix.data
        matrix.eliminate_zeros()
        self.weights = sparse.diags(1 / np.asarray(matrix.sum(axis=1)).ravel()) @ matrix

    def forward(self, x):
        result = np.zeros(self.active.shape)
        result[self.active] = self.weights @ x[self.active]
        return result

    def backward(self, g):
        result = np.zeros(self.active.shape)
        result[self.active] = self.weights.T @ g[self.active]
        return result


def project(x, beta, eta=0.5):
    a, b = np.tanh(beta * eta), np.tanh(beta * (1 - eta))
    t = np.tanh(beta * (x - eta))
    value = (a + t) / (a + b)
    slope = beta * (1 - t ** 2) / (a + b)
    return value, slope


def physical(x, filt, beta, solid):
    rho, slope = project(filt.forward(x), beta)
    rho[solid] = 1.0
    slope[solid] = 0.0
    return rho, slope


def evaluate(model, filt, x, beta, penal=3.0, guess=None, rtol=1e-8):
    """Compliance and its gradient with respect to the design variables."""
    rho, slope = physical(x, filt, beta, model.solid)
    return _evaluate(model, filt, rho, slope, penal, guess, rtol)


def _evaluate(model, filt, rho, slope, penal, guess, rtol):
    r = rho[model.active]
    u, residual, its = model.solve(E_MIN + r**penal * (1 - E_MIN), guess, rtol)
    energy = model.energies(u)
    compliance = float(np.sum((E_MIN + r**penal * (1 - E_MIN)) * energy))
    g = np.zeros(rho.shape)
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


def optimize(problem, max_iter=100, beta_every=20, beta_max=16, move=0.2, penal=3.0, rtol=1e-8, log=print):
    model = Model(problem)
    group = columns(problem, model.design)
    filt = Filter(model.active, problem.filter_voxels)
    vf = problem.volume_fraction
    x = np.where(model.design, vf, 0.0) + model.solid
    active_design = model.design[model.active]
    design_filter = filt.weights[active_design][:, active_design]
    solid_weight = (filt.weights @ model.solid[model.active])[active_design]
    beta, u, history = 1.0, None, []
    start = time.perf_counter()
    for iteration in range(1, max_iter + 1):
        rho, slope = physical(x, filt, beta, model.solid)
        c, dc, rho, u, residual, its = _evaluate(model, filt, rho, slope, penal, u, rtol)
        dv = filt.backward(slope * model.design) * model.design
        dc, dv = np.minimum(dc, 0)[model.design], np.maximum(dv, 1e-12)[model.design]
        dc, dv = np.bincount(group, dc)[group], np.bincount(group, dv)[group]
        step = MOVES.get(beta, move)
        dc /= -dc.mean() if dc.mean() < 0 else 1.0
        dv /= dv.mean()
        xd = x[model.design]
        lo, hi = 1e-12, 1e12
        lower, upper = np.maximum(0, xd - step), np.minimum(1, xd + step)
        tanh_half = np.tanh(beta / 2)
        while hi / lo > 1 + 1e-6:
            lam = np.sqrt(lo * hi)
            trial = np.clip(xd * np.sqrt(-dc / (lam * dv)), lower, upper)
            filtered = design_filter @ trial + solid_weight
            volume = 0.5 + np.tanh(beta * (filtered - 0.5)).mean() / (2 * tanh_half)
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
