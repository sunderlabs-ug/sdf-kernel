"""Bracket the stiffness limit of a connected, enclosed web cavity."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from geometry import ROOT, read_geometry
from topology import TARGET_STIFFNESS, web_domain
from voxel_mesh import STEPS, rasterize

HERE = Path(__file__).parent
PREFIX = "topology-volumetric-boundary-"
KEY = "pure_cad_Z_stiffness_n_per_mm"


def plan(scale, origin, domain, step, broad=False):
    points = []
    x = origin[0] + step * (np.arange(len(domain)) + 0.5)
    y = origin[1] + step * (np.arange(domain.shape[1]) + 0.5)
    for index, cx in enumerate(np.arange(28.7 if broad else 29.5, 104 if broad else 98, 7.5)):
        span = domain[(x >= cx - 6.2) & (x <= cx + 6.2)]
        available = np.all(span, axis=0)
        if not available.any():
            continue
        bounds = y[available]
        limit = min(-bounds[0], bounds[-1]) + step / 2 - (0.38 if broad else 0.18)
        if limit <= 0:
            continue
        cy = .08 * (-1)**index
        ry = (limit - abs(cy)) * scale
        points.append(([cx, cy, .025 * (-1)**index], [5.9, ry, .94 if broad else .90], 0, .06 * (-1)**index))
    return {"blendMm": .18, "primitives": points, "cavities": len(points)}


def read(name):
    return json.loads((ROOT / (name + ".json")).read_text())


def checked(candidate, mesh):
    subprocess.run([sys.executable, HERE / "voxel_mesh.py", candidate, mesh], check=True)
    subprocess.run([sys.executable, HERE / "run_fea.py", candidate, mesh], check=True)
    return read(f"fea-{candidate}-{mesh}-z9")[KEY] / read(f"fea-source-{mesh}-z9")[KEY]


def evaluate(width, broad, origin, domain, step):
    name = PREFIX + str(width + (100 if broad else 0))
    data = plan(width / 100, origin, domain, step, broad)
    (ROOT / f"{name}-mask.json").write_text(json.dumps(data) + "\n")
    subprocess.run(["node", HERE / "export_volumetric.mjs", name], check=True)
    geometry = read(name)
    coarse = checked(name, "coarse")
    record = {"id": name, "wideWebDomain": broad, "widthScale": width / 100,
              "coarseRetained": coarse, "removedVolumeMm3": geometry["removedVolumeMm3"]}
    print(record, flush=True)
    return record


def run():
    step = STEPS["coarse"]
    origin, source = rasterize(*read_geometry("source")[:2], step)
    trials = []

    def test(width, broad):
        result = evaluate(width, broad, origin, domains[broad], step)
        trials.append(result)
        return result["coarseRetained"] >= TARGET_STIFFNESS

    domains = {broad: web_domain(origin, source, step, rib_buffer_cells=0 if broad else 2)[0]
               for broad in (False, True)}
    # The initial branch verifies the full width with the original rib buffer.
    # If the stiffness floor still has headroom, fill closer to the rib transition.
    initial_pass = test(100, False)
    broad = initial_pass
    low, high = 55, 100
    low_pass = test(low, broad)
    high_pass = test(high, True) if broad else False
    if low_pass and not high_pass:
        while high - low > 1:
            middle = (low + high) // 2
            if test(middle, broad):
                low = middle
            else:
                high = middle
    print(json.dumps(trials, indent=2), flush=True)
    (ROOT / "topology-boundary-coarse.json").write_text(json.dumps(trials, indent=2) + "\n")


if __name__ == "__main__":
    run()
