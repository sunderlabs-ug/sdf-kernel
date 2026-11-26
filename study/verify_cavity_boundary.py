"""Re-solve both ends of a measured threshold bracket and publish the solids."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import shutil

from advanced_report import build_report
from cavity_boundary import checked, evaluate
from geometry import read_geometry
from topology import web_domain
from voxel_mesh import STEPS, rasterize
from geometry import ROOT
from topology import TARGET_STIFFNESS

PASS = "topology-volumetric-boundary-pass"
FAIL = "topology-volumetric-boundary-fail"


def width_of(trial):
    return round(trial["widthScale"] * 100)


def passes(trial):
    return min(trial["coarseRetained"], trial.get("fineRetained", 1)) >= TARGET_STIFFNESS


def run():
    trials = json.loads((ROOT / "topology-boundary-coarse.json").read_text())
    broad = any(trial["wideWebDomain"] for trial in trials)
    records = {width_of(trial): trial for trial in trials if trial["wideWebDomain"] == broad}
    step = STEPS["coarse"]
    origin, source = rasterize(*read_geometry("source")[:2], step)
    domain, _ = web_domain(origin, source, step, rib_buffer_cells=0 if broad else 2)

    def measure(width):
        if width not in records:
            records[width] = evaluate(width, broad, origin, domain, step)
        trial = records[width]
        if trial["coarseRetained"] >= TARGET_STIFFNESS and "fineRetained" not in trial:
            trial["fineRetained"] = checked(trial["id"], "fine")
        return trial

    if not any("fineRetained" in trial for trial in records.values()):
        initial_widths = [min(records), max(w for w, trial in records.items() if passes(trial))]
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(measure, sorted(set(initial_widths))))

    qualified = [w for w, trial in records.items() if "fineRetained" in trial and passes(trial)]
    rejected = [w for w, trial in records.items() if not passes(trial)]
    if not rejected:
        raise ValueError("No failing cavity was measured in the width sweep.")
    high = min(rejected)
    while not qualified and high > 1:
        width = high // 2
        if passes(measure(width)):
            qualified.append(width)
        else:
            high = width
    if not qualified or max(qualified) >= high:
        raise ValueError("The tested width range does not provide an ordered pass/fail bracket.")
    low = max(qualified)
    while high - low > 5:
        middle = (low + high) // 2
        if passes(measure(middle)):
            low = middle
        else:
            high = middle

    widths = list(range(low + 1, high))
    if widths:
        with ThreadPoolExecutor(max_workers=len(widths)) as pool:
            list(pool.map(measure, widths))
        low = max(width for width in range(low, high) if passes(records[width]))
        if any(not passes(records[width]) for width in range(widths[0], low)):
            raise ValueError("The measured stiffness did not decrease consistently as the cavity widened.")
        high = low + 1

    passing, failing = records[low], records[high]
    if failing["removedVolumeMm3"] <= passing["removedVolumeMm3"]:
        raise ValueError("Expected a heavier passing leg and lighter failing leg.")
    if "fineRetained" not in failing:
        failing["fineRetained"] = checked(failing["id"], "fine")
    trials = [trial for trial in trials if trial["wideWebDomain"] != broad] + list(records.values())

    names = {PASS: passing["id"], FAIL: failing["id"]}
    report = build_report(tuple(names.values()))
    report["models"] = {name: report["models"][candidate] for name, candidate in names.items()}
    report["bracket"] = {"passing": passing, "failing": failing, "trials": trials}
    for name, candidate in names.items():
        for suffix in (".stl", "-cavities.stl"):
            source = ROOT / f"solo12-gait-{candidate}{suffix}"
            target = ROOT / f"solo12-gait-{name}{suffix}"
            shutil.copyfile(source, target)
            if suffix == ".stl":
                report["models"][name]["stl_sha256"] = sha256(target.read_bytes()).hexdigest()
    path = ROOT / "topology-cavity-boundary.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    run()
