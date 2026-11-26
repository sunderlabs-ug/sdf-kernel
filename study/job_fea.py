"""Solve the generated binary STL on the existing Solo12 reference gait loads."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import time

import numpy as np

from elasticity import E, FOOT, NU
from gait_constants import REV, WARMUP
from geometry import ROOT, read_geometry, read_stl
from run_fea import solve_mesh
from voxel_mesh import STEPS, mesh_geometry


def run(stl, output, station):
    start = time.perf_counter()
    data = stl.read_bytes()
    geometry = read_stl(data)
    load_data = (ROOT / "gait-source.npz").read_bytes()
    with np.load(BytesIO(load_data)) as gait:
        loads = gait["loads"][WARMUP:]
    reference = read_geometry("source")[:2]
    meshes = {}
    for resolution, step in STEPS.items():
        baseline_bytes = (ROOT / f"fea-source-{resolution}-z9.json").read_bytes()
        baseline = json.loads(baseline_bytes)
        mesh_points, cells, volume_error = mesh_geometry(*geometry, step, reference)
        result, _ = solve_mesh(mesh_points, cells, step, loads, 9.0, station)
        key = "pure_cad_Z_stiffness_n_per_mm"
        meshes[resolution] = {
            "voxelSizeMm": step,
            "voxelVolumeErrorPct": 100 * volume_error,
            "sourceReportSha256": sha256(baseline_bytes).hexdigest(),
            "sourceLateralStiffnessNPerMm": baseline[key],
            "lateralStiffnessRetainedPct": 100 * result[key] / baseline[key],
            "meanGaitWorkChangePct": 100 * (result["mean_gait_work_nmm"] / baseline["mean_gait_work_nmm"] - 1),
            "result": result,
        }
        print(f"{resolution}: {result['hexahedra']} hexahedra", flush=True)
    report = {
        "method": "3D linear elastic hexahedral FEA",
        "stlSha256": sha256(data).hexdigest(),
        "surfaceVolumeMm3": geometry[2],
        "material": {"modulusMPa": E, "poissonRatio": NU},
        "fixture": {"kneeClampMinZmm": 9.0, "footWrenchOriginCadMm": FOOT.tolist()},
        "loads": {"kind": "Fixed simulated Solo12 trot",
                  "trajectoryRevision": REV, "sha256": sha256(load_data).hexdigest(),
                  "startMs": WARMUP, "frameCount": len(loads)},
        "meshes": meshes,
        "durationSeconds": time.perf_counter() - start,
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stl", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--station", type=float, required=True)
    args = parser.parse_args()
    run(args.stl, args.output, args.station)
