"""Reanalyse both candidates on a held-out time block and replay their dynamics."""

import json

import numpy as np

from gait import UPSTREAM, WARMUP, rollout
from geometry import ROOT, removed_material
from run_fea import scale_wrench
from topology import FIT_STOP, TARGET_STIFFNESS


def compliance_response(variant, fit, holdout):
    matrix = np.load(ROOT / f"compliance-{variant}-z9.npy")
    train = np.einsum("...i,ij,...j->...", fit, matrix, fit)
    test = np.einsum("...i,ij,...j->...", holdout, matrix, holdout)
    return {
        "fit_mean_nmm": float(train.mean()),
        "holdout_mean_nmm": float(test.mean()),
        "holdout_peak_nmm": float(test.max()),
    }


def compare(variant, fit, holdout):
    response = compliance_response(variant, fit, holdout)
    response["removed_g"] = 0 if variant == "source" else float(1000 * removed_material(variant)[0])
    geometry = json.loads((ROOT / f"{variant}.json").read_text())
    if "newHoles" in geometry:
        response["new_openings"] = geometry["newHoles"]
    if "cavityCount" in geometry:
        response["cavity_count"] = geometry["cavityCount"]
        response["minimum_nominal_skin_mm"] = geometry["minNominalSkinMm"]
    response["static"] = {}
    for resolution in ("coarse", "fine"):
        fea = json.loads((ROOT / f"fea-{variant}-{resolution}-z9.json").read_text())
        baseline = json.loads((ROOT / f"fea-source-{resolution}-z9.json").read_text())
        key = "pure_cad_Z_stiffness_n_per_mm"
        decision = fea[key] / baseline[key]
        fea_case = fea["cases"]["peak_out_of_plane_bending"]
        response["static"][resolution] = {
            "lateral_stiffness_n_per_mm": fea[key],
            "lateral_stiffness_retained": decision,
            "above_99_5_percent_floor": decision >= TARGET_STIFFNESS,
            "peak_bending_span_stress_p99_mpa": fea_case["span_stress_p99_mpa"],
            "peak_bending_displacement_mm": fea_case["foot_displacement_mm"],
        }
    return response


def replay(variants):
    with np.load(UPSTREAM / "trot_traj.npz") as plan:
        xs, fs = plan["xs_plan"], plan["f_plan"].reshape(-1, 4, 3)
    result = {}
    for offset_mm in (0.0, -0.5, 0.5):
        trials = {}
        for variant in variants:
            try:
                loads, vertical, pose, report = rollout(xs, fs, variant, offset_mm / 1000)
            except ValueError as error:
                if variant in ("source", "candidate"):
                    raise
                trials[variant] = {"failed": str(error)}
                continue
            if offset_mm == 0 and variant.startswith("topology"):
                np.savez_compressed(ROOT / f"gait-{variant}.npz", loads=loads, vertical=vertical, pose=pose)
            trials[variant] = report
        result[str(offset_mm)] = trials
    return result


def run():
    history = scale_wrench(np.load(ROOT / "gait-source.npz")["loads"])
    variants = ("source", "candidate", "topology", "topology-matched", "topology-trimmed")
    results = {
        "fit_start_ms": WARMUP, "held_out_block_start_ms": FIT_STOP,
        "models": {name: compare(name, history[WARMUP:FIT_STOP], history[FIT_STOP:]) for name in variants},
        "replays_by_initial_height_offset_mm": replay(variants),
    }
    (ROOT / "topology-comparison.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results["models"], indent=2))


if __name__ == "__main__":
    run()
