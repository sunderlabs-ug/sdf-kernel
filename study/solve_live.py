"""Linear elasticity screen for the exact live-engine STL, against rib step zero."""
import json
from hashlib import sha256
from pathlib import Path
import sys
from time import perf_counter

import numpy as np
from skfem import Basis, ElementHex1, ElementVector, MeshHex

from elasticity import solve_loads
from geometry import read_stl
from voxel_mesh import grid_to_hex, rasterize


def screen(path, pitch):
    data = Path(path).read_bytes()
    vertices, faces, volume = read_stl(data)
    origin, occupied = rasterize(vertices, faces, pitch)
    points, cells = grid_to_hex(origin, occupied, pitch)
    mesh = MeshHex(points.T.copy(), cells.T.copy())
    element = ElementVector(ElementHex1())
    center = (np.full((3, 1), .5), np.ones(1))
    basis = (Basis(mesh, element, intorder=2) if len(cells) <= 20_000 else
             Basis(mesh, element, quadrature=center))
    if not np.array_equal(np.stack(basis.split_indices(), axis=1).ravel(), np.arange(basis.N)):
        raise ValueError("Expected DOFs ordered by node and axis.")
    nodes = basis.doflocs[:, ::3].T
    x, _, z = nodes.T
    left = np.flatnonzero(x < -54)
    right = np.flatnonzero((x > 54) & np.isclose(z, z.max()))
    if not len(left) or not len(right):
        raise ValueError("Empty clamp or load pad.")
    fixed = (3 * left[:, None] + np.arange(3)).ravel()
    loads = np.zeros((basis.N, 1))
    loads[3 * right + 2] = -10 / len(right)
    displacement, reactions, residual = solve_loads(basis, fixed, loads)
    imbalance = abs(reactions[2::3].sum() - 10)
    work = float((loads.T @ displacement).item())
    if imbalance > 1e-5 or work <= 0:
        raise ValueError("Invalid reactions or elastic work.")
    return {
        "stiffness_n_per_mm": 100 / work, "hexahedra": len(cells),
        "residual": residual, "reaction_error_n": imbalance,
        "stl_sha256": sha256(data).hexdigest(),
        "fixture_sha256": sha256(np.round(nodes[np.r_[left, right]], 8).tobytes()).hexdigest(),
        "voxel_volume_error": len(cells) * pitch**3 / volume - 1,
    }


def check(source, candidate):
    start = perf_counter()
    meshes = []
    for pitch in (1.25, 1.0):
        original = screen(source, pitch)
        edited = original if source == candidate else screen(candidate, pitch)
        if original["fixture_sha256"] != edited["fixture_sha256"]:
            raise ValueError("The compared meshes have different fixture patches.")
        retention = edited["stiffness_n_per_mm"] / original["stiffness_n_per_mm"]
        meshes.append({"pitch_mm": pitch, "retained": retention, "original": original, "edited": edited})
    return {"meshes": meshes, "solve_ms": 1000 * (perf_counter() - start), "target": .995}


if __name__ == "__main__":
    print(json.dumps(check(*sys.argv[1:]), allow_nan=False))
