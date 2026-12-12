"""Rasterize the closed STL to a matched, axis-aligned hexahedral FE grid."""

import argparse

import numpy as np
from scipy.ndimage import label

from geometry import ROOT, is_volumetric_layout, read_geometry, read_stl, study_variant

STEPS = {"coarse": 0.75, "fine": 0.5, "0p375": 0.375}
CORNERS = np.array([
    [0, 0, 0], [0, 1, 0], [1, 0, 0], [0, 0, 1],
    [1, 1, 0], [0, 1, 1], [1, 0, 1], [1, 1, 1],
])


def rasterize(vertices, faces, step):
    # Offset rays from coincident STL edges. Anchor Z so the 3 mm web uses
    # an integer number of cells at both resolutions.
    phase = np.array([0.013243, 0.017178, 0.0])
    start = np.floor((vertices.min(axis=0) - phase) / step)
    end = np.ceil((vertices.max(axis=0) - phase) / step)
    origin = start * step + phase
    axes = [a + step * (np.arange(int(b - c)) + 0.5) for a, b, c in zip(origin, end, start)]
    xs, ys, zs = axes
    flips = np.zeros((len(xs), len(ys), len(zs) + 1), dtype=np.uint8)
    counts = np.zeros((len(xs), len(ys)), dtype=np.int32)
    for triangle in vertices[faces]:
        a, b, c = triangle
        u, v = b - a, c - a
        determinant = u[0] * v[1] - u[1] * v[0]
        if abs(determinant) < 1e-14:
            continue
        low, high = triangle.min(axis=0), triangle.max(axis=0)
        ix0, ix1 = np.searchsorted(xs, [low[0], high[0]])
        iy0, iy1 = np.searchsorted(ys, [low[1], high[1]])
        if ix0 == ix1 or iy0 == iy1:
            continue
        dx = xs[ix0:ix1, None] - a[0]
        dy = ys[None, iy0:iy1] - a[1]
        s = (dx * v[1] - dy * v[0]) / determinant
        t = (dy * u[0] - dx * u[1]) / determinant
        ix, iy = np.where((s >= 0) & (t >= 0) & (s + t < 1))
        roots = a[2] + s[ix, iy] * u[2] + t[ix, iy] * v[2]
        iz = np.searchsorted(zs, roots)
        np.bitwise_xor.at(flips, (ix + ix0, iy + iy0, iz), 1)
        np.add.at(counts, (ix + ix0, iy + iy0), 1)
    if np.any(counts % 2):
        raise ValueError("Closed-surface fill found an odd number of crossings.")
    occupied = np.bitwise_xor.accumulate(flips, axis=2)[:, :, :-1].astype(bool)
    return origin, occupied


def grid_to_hex(origin, occupied, step):
    if label(occupied)[1] != 1:
        raise ValueError("The voxelized leg has multiple face-connected components.")
    elements = np.argwhere(occupied)[:, None, :] + CORNERS
    ids = np.ravel_multi_index(elements.transpose(2, 0, 1), np.array(occupied.shape) + 1)
    used, connectivity = np.unique(ids, return_inverse=True)
    points = origin + step * np.column_stack(np.unravel_index(used, np.array(occupied.shape) + 1))
    return points, connectivity.reshape(-1, 8).astype(np.int32)


def mesh_geometry(vertices, faces, surface_volume, step, reference=None):
    origin, occupied = rasterize(vertices, faces, step)
    if reference is not None:
        source_origin, source_occupied = rasterize(*reference, step)
        if not np.array_equal(origin, source_origin) or occupied.shape != source_occupied.shape:
            raise ValueError("Source and candidate must share the analysis grid.")
        if np.any(occupied & ~source_occupied):
            raise ValueError("The candidate adds material to the source voxel grid.")
    points, cells = grid_to_hex(origin, occupied, step)
    volume = len(cells) * step**3
    error = volume / surface_volume - 1
    if abs(error) > 0.03:
        raise ValueError(f"Voxel volume error exceeds 3%: {error:.2%}")
    return points, cells, error


def build(name, resolution):
    step = STEPS[resolution]
    reference = read_geometry("source")[:2] if name != "source" else None
    geometry = (read_stl((ROOT / f"solo12-gait-{name}.stl").read_bytes())
                if is_volumetric_layout(name) else read_geometry(name))
    points, cells, error = mesh_geometry(*geometry, step, reference)
    np.savez_compressed(ROOT / f"hex-{name}-{resolution}.npz", points=points, cells=cells, step=step)
    print(name, resolution, len(points), len(cells), f"volume error {error:+.3%}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name", type=study_variant)
    parser.add_argument("resolution", choices=STEPS)
    args = parser.parse_args()
    build(args.name, args.resolution)
