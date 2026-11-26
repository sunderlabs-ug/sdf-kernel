"""Re-mesh an exposed span STL and solve it against the existing gait reference."""
import argparse
from hashlib import sha256
import json

import numpy as np

from gait_constants import WARMUP
from geometry import DENSITY, ROOT, read_geometry, read_stl
from run_fea import solve_mesh
from voxel_mesh import grid_to_hex, rasterize

REFERENCE = {0.75: "coarse", 0.50: "fine", 0.375: "0p375"}
TARGET = 0.995


def fixture_cells(origin, occupied, pitch):
    cells = np.argwhere(occupied) + np.rint(origin / pitch).astype(int)
    x, y, z = (pitch * (cells + 0.5)).T
    # Check the whole foot ring and the raised knee surface supporting the clamp.
    # Below the clamp, tessellation can change cells with centers on the surface.
    knee = (x * x + y * y < 10 * 10) & (z >= 8.5)
    return cells[knee | (x >= 146)]


def solve(depth, pitch, organic):
    name = f"topology-open-span-{'organic-' if organic else ''}{depth}"
    path = ROOT / f"solo12-gait-{name}.stl"
    data = path.read_bytes()
    vertices, faces, volume = read_stl(data)
    edges = np.sort(np.concatenate((faces[:, :2], faces[:, 1:], faces[:, ::2])), axis=1)
    if not np.all(np.unique(edges, axis=0, return_counts=True)[1] == 2):
        raise ValueError(f"{name} STL is not watertight.")
    original_vertices, original_faces, original_volume = read_geometry("source")
    source_origin, source = rasterize(original_vertices, original_faces, pitch)
    origin, occupied = rasterize(vertices, faces, pitch)
    if not np.array_equal(fixture_cells(origin, occupied, pitch), fixture_cells(source_origin, source, pitch)):
        raise ValueError(f"{name} changed material near the knee or foot fixture.")
    points, cells = grid_to_hex(origin, occupied, pitch)
    error = len(cells) * pitch**3 / volume - 1
    if abs(error) > 0.03:
        raise ValueError(f"{name} voxel volume error exceeds 3%: {error:.2%}.")
    print(f"{name}, {pitch} mm: {len(cells):,} elements", flush=True)
    with np.load(ROOT / "gait-source.npz") as gait:
        result, _ = solve_mesh(points, cells, pitch, gait["loads"][WARMUP:], 9.0)
    resolution = REFERENCE[pitch]
    reference = json.loads((ROOT / f"fea-source-{resolution}-z9.json").read_text())
    for key in ("foot_area_mm2", "foot_nodes", "clamp_nodes"):
        if not np.isclose(result[key], reference[key], rtol=0, atol=1e-8):
            raise ValueError(f"{name} changed fixture {key}.")
    key = "pure_cad_Z_stiffness_n_per_mm"
    retention = result[key] / reference[key]
    result.update(
        pitch_mm=pitch, stl_sha256=sha256(data).hexdigest(), removed_g=(original_volume - volume) * DENSITY * 1e-6,
        lateral_stiffness_retained=retention, meets_target=retention >= TARGET,
        gait_mean_work_change=result["mean_gait_work_nmm"] / reference["mean_gait_work_nmm"] - 1,
        gait_peak_work_change=result["peak_gait_work_nmm"] / reference["peak_gait_work_nmm"] - 1,
    )
    (ROOT / f"fea-{name}-{resolution}-z9.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(f"{name}, {pitch} mm: {retention:.6%} retained, {result['removed_g']:.4f} g saved", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("depth", type=int)
    parser.add_argument("pitch", type=float, choices=REFERENCE)
    parser.add_argument("--organic", action="store_true")
    args = parser.parse_args()
    solve(args.depth, args.pitch, args.organic)
