"""Compare designs on matched voxel grids in all six load directions.

Usage: python study/compare_designs.py PITCH VARIANT [VARIANT ...]

For each design this solves the six unit foot wrenches, then reports the six
diagonal stiffnesses relative to the source, mean elastic work under the
replayed contact loads and under the trajectory's planned foot forces
(study/plan_loads.py), and the envelope: material outside the source solid.
Results go to out/gait-fea/compare-<variant>-<pitch>.json, reused if present.
"""

import json
import sys
from hashlib import sha256

import numpy as np

from elasticity import setup
from gait_constants import WARMUP
from geometry import DENSITY, ROOT, read_geometry
from run_fea import scale_wrench
from solve_open_span import fixture_cells
from voxel_mesh import grid_to_hex, rasterize

DIRECTIONS = ("force_x", "force_y", "force_z", "moment_x", "moment_y", "moment_z")
LOAD_SETS = {"replay": "gait-source.npz", "plan": "plan-loads.npz"}


def mean_work(compliance, name):
    with np.load(ROOT / LOAD_SETS[name]) as data:
        loads = scale_wrench(data["loads"][WARMUP:])
    return float(np.einsum("...i,ij,...j->...", loads, compliance, loads).mean())


def solve(variant, pitch):
    path = ROOT / f"compare-{variant}-{pitch:g}.json"
    if path.exists():
        return json.loads(path.read_text())
    vertices, faces, volume = read_geometry(variant)
    origin, occupied = rasterize(vertices, faces, pitch)
    source_origin, source = rasterize(*read_geometry("source")[:2], pitch)
    if not np.array_equal(fixture_cells(origin, occupied, pitch), fixture_cells(source_origin, source, pitch)):
        raise ValueError(f"{variant} changes the clamp or foot cells at {pitch} mm.")
    shift = np.rint((origin - source_origin) / pitch).astype(int)
    cells = {tuple(c) for c in np.argwhere(source)}
    outside = sum(tuple(c) not in cells for c in np.argwhere(occupied) + shift)
    points, hexes = grid_to_hex(origin, occupied, pitch)
    _, _, compliance, metadata = setup(points, hexes, 9.0)
    record = json.loads((ROOT / f"{variant}.json").read_text())
    result = {
        "variant": variant, "pitch_mm": pitch, **metadata,
        "mass_g": DENSITY * volume * 1e-6,
        "added_volume_mm3": record.get("addedVolumeMm3"),
        "voxels_outside_source": int(outside),
        "voxel_volume_error": len(hexes) * pitch**3 / volume - 1,
        "compliance": compliance.tolist(),
        "mean_work_nmm": {name: mean_work(compliance, name) for name in LOAD_SETS},
    }
    if variant != "source":
        result["stl_sha256"] = sha256((ROOT / f"solo12-gait-{variant}.stl").read_bytes()).hexdigest() \
            if (ROOT / f"solo12-gait-{variant}.stl").exists() else None
    path.write_text(json.dumps(result, indent=2) + "\n")
    return result


def relative(design, source):
    c, c0 = np.array(design["compliance"]), np.array(source["compliance"])
    return {
        "mass_saved_g": source["mass_g"] - design["mass_g"],
        "mass_saved_fraction": 1 - design["mass_g"] / source["mass_g"],
        "stiffness_retained": dict(zip(DIRECTIONS, (np.diag(c0) / np.diag(c)).tolist())),
        "work_change": {k: design["mean_work_nmm"][k] / source["mean_work_nmm"][k] - 1
                        for k in LOAD_SETS},
        "voxels_outside_source": design["voxels_outside_source"],
        "added_volume_mm3": design["added_volume_mm3"],
    }


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    pitch = float(sys.argv[1])
    source = solve("source", pitch)
    for variant in sys.argv[2:]:
        r = relative(solve(variant, pitch), source)
        kept = " ".join(f"{100 * v:.2f}" for v in r["stiffness_retained"].values())
        print(f"{variant} @ {pitch} mm: saved {r['mass_saved_g']:.4f} g ({100 * r['mass_saved_fraction']:.2f}%), "
              f"retained [{kept}]%, work replay {100 * r['work_change']['replay']:+.2f}% "
              f"plan {100 * r['work_change']['plan']:+.2f}%, outside {r['voxels_outside_source']} voxels", flush=True)
