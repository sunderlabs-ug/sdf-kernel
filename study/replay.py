"""Replay edited lower legs against the source at several starting heights.

Usage: python study/replay.py VARIANT [VARIANT ...]

A design changes the simulated gait measurably only if its mean relative
change exceeds three standard deviations of the per-height changes.
"""

import json
import sys

import numpy as np

from gait import UPSTREAM, rollout
from geometry import ROOT, signed_delta

OFFSETS_MM = (-0.5, -0.25, 0.0, 0.25, 0.5)
METRICS = ("positive_joint_work_per_meter_j", "peak_foot_vertical_n")


def relative_changes(variant, sources, xs, fs):
    reports = {offset: rollout(xs, fs, variant, offset / 1000)[3] for offset in OFFSETS_MM}
    summary = {"mass_delta_g_per_leg": 1000 * float(signed_delta(variant)[0]), "by_offset_mm": reports}
    for metric in METRICS:
        change = np.array([reports[o][metric] / sources[o][metric] - 1 for o in OFFSETS_MM])
        summary[metric] = {
            "relative_change": change.tolist(),
            "mean": float(change.mean()),
            "std": float(change.std(ddof=1)),
            "measurable": bool(abs(change.mean()) > 3 * change.std(ddof=1)),
        }
    return summary


def run(variants):
    with np.load(UPSTREAM / "trot_traj.npz") as plan:
        xs, fs = plan["xs_plan"], plan["f_plan"].reshape(-1, 4, 3)
    sources = {offset: rollout(xs, fs, "source", offset / 1000)[3] for offset in OFFSETS_MM}
    result = {"offsets_mm": OFFSETS_MM, "source": sources}
    for variant in variants:
        result[variant] = relative_changes(variant, sources, xs, fs)
        line = ", ".join(
            f"{metric} {100 * result[variant][metric]['mean']:+.3f}% ± {100 * result[variant][metric]['std']:.3f}"
            for metric in METRICS
        )
        print(f"{variant} ({result[variant]['mass_delta_g_per_leg']:+.4f} g/leg): {line}")
    (ROOT / "replay.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    run(sys.argv[1:])
