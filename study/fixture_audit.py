"""Audit the knee restraint and the gait loads behind the peak FEA cases.

Run after study/run.sh and `run_fea.py source coarse --clamp-z {6,12}`.
Writes out/gait-fea/fixture-audit.json.
"""

import json

import numpy as np

from gait import UPSTREAM, robot_model
from gait_constants import LEGS, WARMUP
from geometry import ROOT

CLAMPS = (6, 9, 12)


def friction_use(loads, vertical):
    """Tangential-to-normal ratio of the replayed foot forces in world axes."""
    magnitude = np.linalg.norm(loads[..., :3], axis=-1)
    stance = vertical > 0.5
    tangential = np.sqrt(np.maximum(magnitude**2 - vertical**2, 0))
    return np.where(stance, tangential / np.maximum(vertical, 1e-9), 0), stance, magnitude


def run():
    model = robot_model()
    floor = model.geom("floor").id
    with np.load(ROOT / "gait-source.npz") as gait:
        loads, vertical = gait["loads"][WARMUP:], gait["vertical"][WARMUP:]
    with np.load(UPSTREAM / "trot_traj.npz") as plan:
        planned = plan["f_plan"].reshape(-1, 4, 3)[WARMUP:]
    ratio, stance, magnitude = friction_use(loads, vertical)
    planned_stance = planned[..., 2] > 0.5
    planned_ratio = np.linalg.norm(planned[..., :2], axis=-1)[planned_stance] / planned[..., 2][planned_stance]
    floor_mu = float(model.geom_friction[floor, 0])

    fine = json.loads((ROOT / "fea-source-fine-z9.json").read_text())
    peak = fine["cases"]["peak_out_of_plane_bending"]
    frame, leg = peak["time_ms"] - WARMUP, LEGS.index(peak["leg"])
    clamps = {}
    for z in CLAMPS:
        report = json.loads((ROOT / f"fea-source-coarse-z{z}.json").read_text())
        clamps[z] = {"clamp_nodes": report["clamp_nodes"],
                     "cad_z_stiffness_n_per_mm": report["pure_cad_Z_stiffness_n_per_mm"],
                     "mean_gait_work_nmm": report["mean_gait_work_nmm"]}
    reference = clamps[9]["cad_z_stiffness_n_per_mm"]
    result = {
        "floor_friction": floor_mu,
        "friction_cone": "pyramidal" if model.opt.cone == 0 else "elliptic",
        "floor_condim": int(model.geom_condim[floor]),
        "replay_force_max_n": float(magnitude.max()),
        "planned_force_max_n": float(np.linalg.norm(planned, axis=-1).max()),
        "replay_friction_ratio_percentiles": {
            str(q): float(np.percentile(ratio[stance], q)) for q in (50, 95, 99, 100)},
        "planned_friction_ratio_max": float(planned_ratio.max()),
        "stance_frames_at_friction_limit": float(np.mean(ratio[stance] > 0.95 * floor_mu)),
        "cad_z_force_abs_percentiles_n": {
            str(q): float(np.percentile(np.abs(loads[..., 2]), q)) for q in (50, 99, 100)},
        "peak_out_of_plane_case": {
            "leg": peak["leg"], "time_ms": peak["time_ms"],
            "replay_force_n": float(magnitude[frame, leg]),
            "world_vertical_n": float(vertical[frame, leg]),
            "friction_ratio": float(ratio[frame, leg]),
            "planned_force_n": float(np.linalg.norm(planned[frame, leg])),
            "linear_foot_displacement_mm": peak["foot_displacement_mm"],
        },
        "clamp_sensitivity_coarse": clamps,
        "clamp_stiffness_change": {z: c["cad_z_stiffness_n_per_mm"] / reference - 1 for z, c in clamps.items()},
    }
    (ROOT / "fixture-audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    run()
