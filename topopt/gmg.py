"""Geometric multigrid on nested Q1 grids with cut-cell Galerkin operators."""

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import splu

from .voxel import CORNERS, Tiles

COARSE_DOFS = 5000
# Each octant embeds its eight child nodes in the parent trilinear basis.
_LOCAL = (CORNERS[:, None, :] + CORNERS[None, :, :]) * 0.5
_SHAPES = np.prod(np.where(CORNERS, _LOCAL[:, :, None, :], 1 - _LOCAL[:, :, None, :]), axis=-1)
_TRANSFER = np.stack([np.kron(p, np.eye(3)) for p in _SHAPES])


def interpolation(points, lookup):
    """Scalar interpolation; the same weights apply to each displacement axis."""
    rows, cols, data = [], [], []
    parity = (points & 1) @ np.array([4, 2, 1], np.int32)
    for code, weights in enumerate(_SHAPES[:, 0, :]):
        ids = np.flatnonzero(parity == code).astype(np.int32)
        corners = np.flatnonzero(weights)
        nodes = points[ids, None, :] // 2 + CORNERS[corners]
        rows.append(np.repeat(ids, len(corners)))
        cols.append(lookup[tuple(nodes.transpose(2, 0, 1))].ravel())
        data.append(np.full(cols[-1].shape, weights[0]))
    return sparse.csr_matrix((np.concatenate(data), (np.concatenate(rows), np.concatenate(cols))),
                             shape=(len(points), int(lookup.max()) + 1))


def coarsen(points, origins, fixed):
    shape = origins.max(axis=0) // 2 + 2
    codes = np.ravel_multi_index((origins // 2).T, shape)
    used, parent = np.unique(codes, return_inverse=True)
    coarse = np.column_stack(np.unravel_index(used, shape)).astype(np.int32)
    corners = coarse[:, None, :] + CORNERS
    used, cells = np.unique(np.ravel_multi_index(corners.transpose(2, 0, 1), shape), return_inverse=True)
    xyz = np.column_stack(np.unravel_index(used, shape)).astype(np.int32)
    lookup = np.full(shape, -1, np.int32)
    lookup.flat[used] = np.arange(len(used))
    p = interpolation(points, lookup)
    # Suppress each basis function touching a prescribed fine component. This
    # makes restriction the exact transpose even with roller supports.
    constrained = np.flatnonzero((p.T @ fixed.reshape(-1, 3)) > 0)
    return xyz, cells.reshape(-1, 8).astype(np.int32), constrained, p, parent.ravel().astype(np.int32)


def galerkin(matrices, ids, scale, octants, parent, count):
    """Sum TᵀK_eT locally, including the real material in each octant."""
    if len(matrices) == 1:
        basis = (_TRANSFER.transpose(0, 2, 1) @ matrices[0] @ _TRANSFER).reshape(8, -1)
        weights = np.zeros((count, 8))
        weights[parent, octants] = scale
        if np.all(scale == scale[0]):
            # Only 255 distinct occupancy patterns on an unweighted study grid.
            weights, inverse = np.unique(weights, axis=0, return_inverse=True)
            return (weights @ basis).reshape(-1, 24, 24), inverse.ravel().astype(np.int32)
        result = (weights @ basis).reshape(-1, 24, 24)
        return result, np.arange(count, dtype=np.int32)
    # Repeated cut-cell patterns remain common on coarser homogeneous grids.
    children = np.full((count, 8), -1, np.int32)
    children[parent, octants] = ids
    patterns, inverse = np.unique(children, axis=0, return_inverse=True)
    result = np.zeros((len(patterns), 24, 24))
    for octant, transfer in enumerate(_TRANSFER):
        selected = np.flatnonzero(patterns[:, octant] >= 0)
        for start in range(0, len(selected), 256):
            chunk = selected[start:start+256]
            result[chunk] += transfer.T @ matrices[patterns[chunk, octant]] @ transfer
    return result, inverse.ravel().astype(np.int32)


class Level:
    def __init__(self, points, cells, fixed):
        origins = points[cells[:, 0]]
        self.size = 3 * len(points)
        self.cells = cells
        self.fixed = fixed
        self.free = np.ones(self.size, bool)
        self.free[fixed] = False
        self.tiles = Tiles(cells, origins)
        self.child = None
        if self.free.sum() > COARSE_DOFS:
            xyz, coarse, constrained, self.p, self.parent = coarsen(points, origins, ~self.free)
            self.octants = (origins & 1) @ np.array([4, 2, 1], np.int32)
            self.child = Level(xyz, coarse, constrained)
        else:
            self.dofs = (3 * cells[:, :, None] + np.arange(3, dtype=np.int32)).reshape(-1, 24)
            self.rows = np.repeat(self.dofs, 24, axis=1).ravel()
            self.cols = np.tile(self.dofs, (1, 24)).ravel()

    def update(self, matrices, ids, scale):
        self.tiles.bind(matrices, ids, scale)
        if self.child is None:
            values = (matrices[ids] * scale[:, None, None]).ravel()
            a = sparse.csc_matrix((values, (self.rows, self.cols)), shape=(self.size, self.size))
            # Symmetric ordering and no pivoting give a sparse LDLᵀ factorization.
            self.factor = splu(a[self.free][:, self.free], permc_spec="MMD_AT_PLUS_A",
                               diag_pivot_thresh=0, options={"SymmetricMode": True})
            if np.any(self.factor.U.diagonal() <= 0):
                raise ValueError("Coarse stiffness is not positive definite. Check supports and connectivity.")
            return
        diag = np.diagonal(matrices, axis1=1, axis2=2)
        diagonal = np.zeros(self.size)
        for j in range(8):
            for d in range(3):
                diagonal[d::3] += np.bincount(self.cells[:, j], scale * diag[ids, 3*j+d],
                                              minlength=self.size // 3)
        self.inv = (1 / diagonal)[:, None]
        self.inv[self.fixed] = 0
        # Estimate the upper end of the Jacobi-scaled spectrum deterministically.
        probe = np.sin(np.arange(self.size)[:, None] * 1.618)
        probe[self.fixed] = 0
        for _ in range(8):
            next_probe = self.inv * self.tiles(probe)
            radius = np.linalg.norm(next_probe) / np.linalg.norm(probe)
            probe = next_probe / np.linalg.norm(next_probe)
        self.inv *= 1.25 / radius
        del probe, next_probe, diagonal
        coarse, labels = galerkin(matrices, ids, scale, self.octants, self.parent, len(self.child.cells))
        self.child.update(coarse, labels, np.ones(len(labels)))

    def action(self, x):
        y = self.tiles(x)
        y[self.fixed] = 0
        return y

    def cycle(self, r):
        if self.child is None:
            z = np.zeros_like(r)
            z[self.free] = self.factor.solve(r[self.free])
            return z
        z = self.inv * r
        defect = r - self.action(z)
        rhs = (self.p.T @ defect.reshape(self.size // 3, -1)).reshape(self.child.size, -1)
        del defect
        correction = self.child.cycle(rhs)
        z += (self.p @ correction.reshape(self.child.size // 3, -1)).reshape(z.shape)
        defect = self.action(z)
        defect -= r
        defect *= self.inv
        z -= defect
        return z


class Solver:
    def __init__(self, points, cells, fixed, ke):
        self.level = Level(points, cells, fixed)
        self.ke = ke[None]
        self.ids = np.zeros(len(cells), np.int32)

    def update(self, scale):
        if scale.shape != self.ids.shape or not np.isfinite(scale).all() or scale.min() <= 0:
            raise ValueError("Expected one positive, finite stiffness scale per active element.")
        self.level.update(self.ke, self.ids, scale)

    def solve(self, loads, guess=None, rtol=1e-8):
        """Block PCG. Recompute the true residual before accepting any load."""
        level = self.level
        b = np.array(loads, dtype=float, order="C", copy=True)
        if b.ndim != 2 or b.shape[0] != level.size or not b.shape[1]:
            raise ValueError("Expected a force matrix with one row per DOF and one column per load.")
        if not 0 < rtol < 1:
            raise ValueError("Relative residual tolerance must be between zero and one.")
        b[level.fixed] = 0
        norm = np.linalg.norm(b, axis=0)
        if not np.isfinite(norm).all() or np.any(norm == 0):
            raise ValueError("Each load case must have a finite, nonzero free force.")
        x = np.zeros_like(b) if guess is None else np.array(guess, dtype=float, order="C", copy=True)
        if x.shape != b.shape or not np.isfinite(x).all():
            raise ValueError("The initial displacement must be finite and match the force matrix.")
        x[level.fixed] = 0
        if level.child is None:
            x = level.cycle(b)
        r = b - level.action(x)
        direction = None
        for iteration in range(2001):
            error = np.linalg.norm(r, axis=0) / norm
            if error.max() <= rtol:
                r = b - level.action(x)
                error = np.linalg.norm(r, axis=0) / norm
                if error.max() <= rtol:
                    return x, float(error.max()), iteration
                direction = None
            if iteration == 2000:
                break
            z = level.cycle(r)
            gram = r.T @ z
            if direction is None:
                direction = z
            else:
                direction = z + direction @ np.linalg.lstsq(previous, gram, rcond=None)[0]
            del z
            product = level.action(direction)
            step = np.linalg.lstsq(direction.T @ product, gram, rcond=None)[0]
            x += direction @ step
            r -= product @ step
            del product
            previous = gram
        raise ValueError(f"Block PCG failed to converge after 2000 iterations (relative residual {error}).")
