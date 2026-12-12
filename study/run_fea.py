"""Validate the edited leg against fixed, shared simulated contact loads."""

import argparse
import json
import time

import numpy as np

from elasticity import FOOT, MOMENT_SCALE, setup, von_mises
from gait_constants import LEGS, WARMUP
from geometry import ROOT, study_variant
from voxel_mesh import STEPS


def peak_cases(loads):
    force, foot_moment = loads[:, :, :3], loads[:, :, 3:]
    knee_moment = foot_moment + np.cross(FOOT, force)
    measures = {
        "peak_resultant": np.linalg.norm(force, axis=2),
        "peak_in_plane_bending": np.abs(knee_moment[:, :, 2]),
        "peak_out_of_plane_bending": np.abs(knee_moment[:, :, 1]),
        "peak_torsion": np.abs(knee_moment[:, :, 0]),
    }
    return {key: np.unravel_index(values.argmax(), values.shape) for key, values in measures.items()}


def scale_wrench(wrench):
    result = wrench.copy()
    result[..., 3:] /= MOMENT_SCALE
    return result


def volume_quantile(values, volume, q):
    order = np.argsort(values)
    cumulative = np.cumsum(volume[order])
    return float(values[order[np.searchsorted(cumulative, q * cumulative[-1])]])


def solve_mesh(points, cells, step, source, clamp_z, station=44):
    basis, displacements, compliance, metadata = setup(points, cells, clamp_z)
    loads = scale_wrench(source)
    work = np.einsum("...i,ij,...j->...", loads, compliance, loads)
    cases = peak_cases(source)
    cases["peak_elastic_work"] = np.unravel_index(work.argmax(), work.shape)
    corners = basis.mesh.p.T[basis.mesh.t.T]
    volume = np.full(len(corners), step ** 3)
    x, y, _ = corners.mean(axis=1).T
    span = (x > 18) & (x < 140)
    bore = (np.abs(x - station) < 8) & (np.abs(y) < 8)
    report = {}
    for label, (frame, leg) in cases.items():
        wrench = loads[frame, leg]
        displacement = displacements @ wrench
        stress = von_mises(basis, displacement)
        response = compliance @ wrench
        report[label] = {
            "time_ms": int(frame + WARMUP),
            "leg": LEGS[leg],
            "force_cad_n": source[frame, leg, :3].tolist(),
            "moment_about_foot_cad_nmm": source[frame, leg, 3:].tolist(),
            "work_nmm": float(work[frame, leg]),
            "foot_displacement_mm": float(np.linalg.norm(response[:3])),
            "span_stress_p99_mpa": volume_quantile(stress[span], volume[span], 0.99),
            "bore_region_stress_p99_mpa": volume_quantile(stress[bore], volume[bore], 0.99),
            "bore_region_max_mpa": float(stress[bore].max()),
        }
    result = {
        **metadata,
        "clamp_z": clamp_z,
        "volume_mm3": float(volume.sum()),
        "pure_cad_Z_stiffness_n_per_mm": float(1 / compliance[2, 2]),
        "peak_gait_work_nmm": float(work.max()),
        "mean_gait_work_nmm": float(work.mean()),
        "cases": report,
    }
    return result, compliance


def solve(name, resolution, clamp_z):
    with np.load(ROOT / "gait-source.npz") as gait, np.load(ROOT / f"hex-{name}-{resolution}.npz") as mesh:
        result, compliance = solve_mesh(
            mesh["points"], mesh["cells"], float(mesh["step"]), gait["loads"][WARMUP:], clamp_z,
        )
    if resolution == "fine":
        np.save(ROOT / f"compliance-{name}-z{clamp_z:g}.npy", compliance)
    (ROOT / f"fea-{name}-{resolution}-z{clamp_z:g}.json").write_text(json.dumps(result, indent=2) + "\n")
    print(name, resolution, json.dumps({k: v for k, v in result.items() if k != "cases"}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name", type=study_variant)
    parser.add_argument("resolution", choices=STEPS)
    parser.add_argument("--clamp-z", default=9.0, type=float)
    args = parser.parse_args()
    start = time.perf_counter()
    solve(args.name, args.resolution, args.clamp_z)
    print(f"{time.perf_counter() - start:.2f} s")
