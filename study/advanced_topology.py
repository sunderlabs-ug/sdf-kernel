"""Compare two design objectives under the same web-material budget."""
import argparse
import json

import numpy as np

from gait_constants import WARMUP
from geometry import DENSITY, ROOT, read_geometry
from run_fea import scale_wrench
from topology import FIT_STOP, cut_round, sensitivities, stiffness_unit, web_domain
from voxel_mesh import STEPS, rasterize

TARGET_REMOVAL_G = 0.32
OBJECTIVES = ("topology-gait", "topology-torsion", "topology-organic")


def run(names):
    step = STEPS["coarse"]
    origin, source = rasterize(*read_geometry("source")[:2], step)
    eligible, web = web_domain(origin, source, step)
    thickness = web.sum() * step
    goal = round(TARGET_REMOVAL_G / (DENSITY * 1e-6 * thickness * step**2))
    with np.load(ROOT / "gait-source.npz") as data:
        loads = scale_wrench(data["loads"][WARMUP:FIT_STOP]).reshape(-1, 6)
    gait = loads.T @ loads / len(loads)
    # Keep a small gait term so equal torsional costs favor better general
    # behavior. Normalize by the source response before combining objectives.
    torsion = np.zeros_like(gait)
    torsion[3, 3] = 1
    unit = stiffness_unit(step)
    _, _, baseline = sensitivities(origin, source, eligible, step, gait, unit, verify=True)
    covariances = (
        gait,
        0.95 * torsion / baseline[3, 3] + 0.05 * gait / np.sum(gait * baseline),
        gait,
    )
    x, y = [origin[i] + step * (np.arange(n) + 0.5) for i, n in enumerate(eligible.shape)]
    braces = ((np.abs(x[:, None] - (31 + 0.8 * y)) < 1.5)
              | (np.abs(x[:, None] - (44 - 0.8 * y)) < 1.5))
    for name in names:
        objective = covariances[OBJECTIVES.index(name)]
        domain = eligible & ~braces if name == "topology-organic" else eligible
        active = source
        removed = np.zeros(eligible.shape, dtype=bool)
        rounds = []
        for fraction in (0.5, 1.0):
            score, lateral, response = sensitivities(
                origin, active, domain & ~removed, step, objective, unit, verify=False,
            )
            removed = cut_round(domain, removed, score, lateral, np.inf, round(fraction * goal))
            active = source & ~(removed[:, :, None] & web[None, None, :])
            rounds.append({"columns": int(removed.sum()), "input_objective": float(np.sum(objective * response))})
        if not 0.95 * goal <= removed.sum() <= goal + 1:
            raise ValueError(f"{name} did not reach the common removal budget.")
        record = {
            "step_mm": step, "origin_xy_mm": origin[:2].tolist(), "target_columns": goal,
            "target_mass_g": TARGET_REMOVAL_G, "rounds": rounds, "columns": np.argwhere(removed).tolist(),
        }
        (ROOT / f"{name}-mask.json").write_text(json.dumps(record, indent=2) + "\n")
        print(name, rounds, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    if any(name not in OBJECTIVES for name in args.names):
        parser.error("unknown design objective")
    run(args.names or OBJECTIVES)
