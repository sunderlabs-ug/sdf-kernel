"""Matched three-dimensional bending tests for the bracket and bridge specimens."""
import argparse
from hashlib import sha256
import json
import re

import numpy as np
from skfem import Basis, ElementHex1, ElementVector, MeshHex

from elasticity import solve_loads
from geometry import ROOT, read_stl
from voxel_mesh import grid_to_hex, rasterize

ROOT = ROOT.parent / "structures"


def fixture(kind, points):
    x, _, z = points.T
    if kind == "bracket":
        clamp = np.flatnonzero(np.isclose(x, x.min()))
        prescribed = np.repeat(points[clamp], 3, axis=0)
        fixed = (3*clamp[:, None] + np.arange(3)).ravel()
        load_nodes = np.flatnonzero((x >= 74) & np.isclose(z, 4))
    else:
        left = np.flatnonzero((x <= 6) & np.isclose(z, -4))
        right = np.flatnonzero((x >= 106) & np.isclose(z, -4))
        supports = np.r_[left, right]
        # Vertical supports plus three in-plane constraints remove rigid motion.
        anchors = np.array([left[0], left[0], right[0]])
        fixed = np.r_[3*supports+2, 3*anchors+np.array([0,1,1])]
        prescribed = points[np.r_[supports, anchors]]
        load_nodes = np.flatnonzero((np.abs(x-56) <= 4) & np.isclose(z, 4))
    if not len(fixed) or not len(load_nodes):
        raise ValueError("Empty fixture or load region.")
    patches = np.concatenate([np.round(prescribed, 7).ravel(), np.round(points[load_nodes], 7).ravel()])
    return fixed, load_nodes, sha256(patches.tobytes()).hexdigest()


def solve(kind, label, pitch):
    path = ROOT / f"{kind}-{label}.stl"
    data = path.read_bytes()
    vertices, faces, volume = read_stl(data)
    edges = np.sort(np.concatenate((faces[:, :2], faces[:, 1:], faces[:, ::2])), axis=1)
    if not np.all(np.unique(edges, axis=0, return_counts=True)[1] == 2):
        raise ValueError(f"{path.name} must be watertight.")
    origin, raster = rasterize(vertices, faces, pitch)
    points, cells = grid_to_hex(origin, raster, pitch)
    error = len(cells) * pitch**3 / volume - 1
    if abs(error) > .045:
        raise ValueError(f"Voxel volume error {error:.2%} exceeds the study tolerance.")
    mesh = MeshHex(points.T.copy(), cells.T.copy())
    element = ElementVector(ElementHex1())
    basis = (Basis(mesh, element, intorder=2) if len(cells) <= 20_000 else
             Basis(mesh, element, quadrature=(np.full((3, 1), .5), np.ones(1))))
    if not np.array_equal(np.stack(basis.split_indices(), axis=1).ravel(), np.arange(basis.N)):
        raise ValueError("Expected degrees of freedom ordered by node and axis.")
    fixed, load_nodes, patch_hash = fixture(kind, basis.doflocs[:, ::3].T)
    load = np.zeros((basis.N, 1))
    load[load_nodes*3+2] = -10 / len(load_nodes)
    print(kind, label, pitch, len(cells), flush=True)
    displacement, reactions, residual = solve_loads(basis, fixed, load)
    balance = abs(reactions[2::3].sum() - 10)
    if balance > 1e-5:
        raise ValueError(f"Vertical reactions do not balance: {balance:.2e} N.")
    work = float((load.T@displacement).item())
    if work <= 0:
        raise ValueError("Expected positive work.")
    report = dict(
        specimen=kind, variant=label, pitch_mm=pitch, solid_volume_mm3=volume,
        stiffness_n_per_mm=100/work, mean_vertical_displacement_mm=work/10,
        residual=residual, reaction_balance_error_n=balance, hexahedra=len(cells),
        voxel_volume_relative_error=error, stl_sha256=sha256(data).hexdigest(), fixture_sha256=patch_hash,
    )
    (ROOT/f"{kind}-{label}-{pitch:g}mm.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=("bracket", "bridge"))
    parser.add_argument("label")
    parser.add_argument("pitch", type=float, choices=(1., .5, .4))
    args = parser.parse_args()
    if not re.fullmatch(r"(?:source|r?[0-9]{1,2})", args.label):
        parser.error("Specify source or the depth percentage used by the exporter.")
    solve(args.kind, args.label, args.pitch)
