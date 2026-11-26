"""Summarize advanced designs under the same fixed gait and fine-grid torsion load."""
import json

import numpy as np

from advanced_topology import OBJECTIVES
from gait_constants import WARMUP
from geometry import ROOT
from run_fea import scale_wrench
from topology import FIT_STOP
from topology_report import compare

def build_report(names):
    with np.load(ROOT / "gait-source.npz") as data:
        history = scale_wrench(data["loads"])
    source = np.load(ROOT / "compliance-source-z9.npy")[3, 3]
    models = {}
    for name in names:
        model = compare(name, history[WARMUP:FIT_STOP], history[FIT_STOP:])
        model["fine_torsion_retained"] = float(source / np.load(ROOT / f"compliance-{name}-z9.npy")[3, 3])
        models[name] = model
    return {"held_out_block_start_ms": FIT_STOP, "models": models}


def write_report(names, filename):
    report = build_report(names)
    output = ROOT / filename
    temporary = output.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2) + "\n")
    temporary.replace(output)
    print(json.dumps(report["models"], indent=2), flush=True)


if __name__ == "__main__":
    write_report(OBJECTIVES, "topology-advanced.json")
