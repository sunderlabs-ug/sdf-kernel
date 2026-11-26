"""Verify the lightest coarse-grid qualifier and publish its exact STL."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

from advanced_report import build_report
from expand_cavities import BUDGETS
from geometry import ROOT
from topology import TARGET_STIFFNESS

HERE = Path(__file__).parent
NAME = "topology-volumetric-optimized"
STIFFNESS = "pure_cad_Z_stiffness_n_per_mm"


def read(name):
    return json.loads((ROOT / (name + ".json")).read_text())


def stl(name, suffix=""):
    return ROOT / f"solo12-gait-{name}{suffix}.stl"


def retained(name, mesh):
    return read(f"fea-{name}-{mesh}-z9")[STIFFNESS] / read(f"fea-source-{mesh}-z9")[STIFFNESS]


def run():
    trials = []
    for label, *_ in BUDGETS:
        name = "topology-volumetric-" + label
        geometry = read(name)
        trials.append({
            "id": name,
            "removedVolumeMm3": geometry["removedVolumeMm3"],
            "nominalFaceThicknessMm": geometry["minNominalSkinMm"],
            "coarseRetained": retained(name, "coarse"),
        })
    trials.sort(key=lambda item: item["removedVolumeMm3"], reverse=True)
    winner = None
    for trial in trials:
        if trial["coarseRetained"] < TARGET_STIFFNESS:
            continue
        name = trial["id"]
        for script, label in (("voxel_mesh.py", "fine"), ("run_fea.py", "fine")):
            subprocess.run([sys.executable, HERE / script, name, label], check=True)
        trial["fineRetained"] = retained(name, "fine")
        if trial["fineRetained"] >= TARGET_STIFFNESS:
            winner = name
            break
    if winner is None:
        raise ValueError("No larger cavity layout met the stiffness rule on both grids.")
    report = build_report((winner,))
    report["models"][NAME] = report["models"].pop(winner)
    report["selection"] = {
        "cutStlSha256": sha256(stl(winner).read_bytes()).hexdigest(),
        "winner": winner,
        "trials": trials,
    }
    for suffix in ("", "-cavities"):
        shutil.copyfile(stl(winner, suffix), stl(NAME, suffix))
    path = ROOT / "topology-cavity-search.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    run()
