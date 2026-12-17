"""Shared element matrix and coloured, matrix-free 8³ tile kernels."""

import ctypes
from functools import cache
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from skfem import Basis, ElementHex1, ElementVector, MeshHex, asm
from skfem.models.elasticity import lame_parameters, linear_elasticity

CORNERS = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)], np.int32)


def element_stiffness(h, modulus, poisson):
    mesh = MeshHex.init_tensor(*[np.array([0.0, h])] * 3)
    basis = Basis(mesh, ElementVector(ElementHex1()), intorder=2)
    matrix = asm(linear_elasticity(*lame_parameters(modulus, poisson)), basis).toarray()
    order = [np.flatnonzero(np.all(np.isclose(mesh.p.T, corner * h), axis=1))[0] for corner in CORNERS]
    dofs = basis.nodal_dofs[:, order].T.ravel()
    return matrix[np.ix_(dofs, dofs)]


@cache
def kernel():
    source = Path(__file__).with_suffix(".cpp")
    out = source.parents[1] / "out" / "voxel"
    out.mkdir(parents=True, exist_ok=True)
    flags = ["-O3", "-ffp-contract=fast", "-std=c++17", "-fPIC", "-shared"]
    flags.append("-fblocks" if sys.platform == "darwin" else "-fopenmp")
    key = sha256(source.read_bytes() + repr(flags).encode()).hexdigest()[:16]
    library = out / f"{key}.so"
    if not library.exists():
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            target = Path(tmp) / library.name
            subprocess.run(["c++", *flags, str(source), "-o", str(target)], check=True)
            target.replace(library)
    fn = ctypes.CDLL(str(library)).multiply
    fn.restype = None
    fn.argtypes = [ctypes.c_int] + [ctypes.c_void_p] * 8
    return fn


class Tiles:
    def __init__(self, cells, positions):
        tile = positions // 8
        color = (tile & 1) @ np.array([4, 2, 1], np.int32)
        key = np.ravel_multi_index((color, *tile.T), (8, *(tile.max(axis=0) + 1)))
        self.order = np.argsort(key, kind="stable").astype(np.int32)
        sorted_keys = key[self.order]
        starts = np.r_[0, np.flatnonzero(np.diff(sorted_keys)) + 1]
        self.tiles = np.r_[starts, len(cells)].astype(np.int32)
        self.colors = np.searchsorted(color[self.order[starts]], np.arange(9)).astype(np.int32)
        self.nodes = np.ascontiguousarray(cells[self.order], np.int32)
        self.size = 3 * (int(cells.max()) + 1)
        self.multiply = kernel()

    def bind(self, matrices, ids, scale):
        self.matrices = np.ascontiguousarray(matrices, np.float64)
        self.ids = np.ascontiguousarray(ids[self.order], np.int32)
        self.scale = np.ascontiguousarray(scale[self.order], np.float64)
        self.args = [a.ctypes.data for a in (self.tiles, self.colors, self.nodes,
                                             self.matrices, self.ids, self.scale)]

    def __call__(self, x):
        if (x.ndim != 2 or x.shape[0] != self.size or not x.shape[1]
                or x.dtype != np.float64 or not x.flags.c_contiguous):
            raise ValueError("Expected a contiguous double block with at least one column.")
        y = np.zeros_like(x)
        self.multiply(x.shape[1], *self.args, x.ctypes.data, y.ctypes.data)
        return y
