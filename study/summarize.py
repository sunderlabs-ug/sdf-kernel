"""Compare both solids on both measured-in-simulation load histories."""

import json

import numpy as np

from gait import WARMUP
from geometry import ROOT, removed_material
from run_fea import scale_wrench


def read(name, resolution):
    return json.loads((ROOT / f"fea-{name}-{resolution}-z9.json").read_text())


def work_metrics(displacement_map, loads):
    work = np.einsum("...i,ij,...j->...", loads, displacement_map, loads)
    return {"peak_nmm": float(work.max()), "mean_nmm": float(work.mean())}


def run():
    report = {"removed_per_leg_g": 1000 * removed_material()[0]}
    models = "source", "candidate"
    wrenches = {
        name: scale_wrench(np.load(ROOT / f"gait-{name}.npz")["loads"][WARMUP:])
        for name in models
    }
    report["response_by_geometry_and_gait"] = {
        geometry: {
            gait: work_metrics(np.load(ROOT / f"compliance-{geometry}-z9.npy"), wrenches[gait])
            for gait in models
        }
        for geometry in models
    }

    stiffness_key = "pure_cad_Z_stiffness_n_per_mm"
    report["mesh_checks"] = {}
    report["matched_gait_cases"] = {}
    for resolution in ("coarse", "fine"):
        a, b = (read(model, resolution) for model in models)
        report["mesh_checks"][resolution] = {
            "baseline_Z_stiffness_n_per_mm": a[stiffness_key],
            "candidate_Z_stiffness_n_per_mm": b[stiffness_key],
            "stiffness_retained": b[stiffness_key] / a[stiffness_key],
            "peak_work_change": b["peak_gait_work_nmm"] / a["peak_gait_work_nmm"] - 1,
        }
        pairs = {}
        for key, baseline in a["cases"].items():
            candidate = b["cases"][key]
            if baseline["time_ms"] == candidate["time_ms"] and baseline["leg"] == candidate["leg"]:
                pairs[key] = {
                    "leg": baseline["leg"],
                    "time_ms": baseline["time_ms"],
                    "source_foot_displacement_mm": baseline["foot_displacement_mm"],
                    "candidate_foot_displacement_mm": candidate["foot_displacement_mm"],
                    "source_bore_region_p99_mpa": baseline["bore_region_stress_p99_mpa"],
                    "candidate_bore_region_p99_mpa": candidate["bore_region_stress_p99_mpa"],
                }
        report["matched_gait_cases"][resolution] = pairs

    gait = json.loads((ROOT / "gait-summary.json").read_text())
    key = "positive_joint_work_per_meter_j"
    report["simulation_work_change_by_start_height"] = {
        label: pair["candidate"][key] / pair["source"][key] - 1
        for label, pair in {"0": gait, **gait["height_sensitivity"]}.items()
    }
    (ROOT / "comparison.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run()
