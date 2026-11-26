"""Search wider and deeper enclosed 3D cavities under several compliance budgets."""
import json

import numpy as np
from scipy.ndimage import binary_dilation

from gait_constants import WARMUP
from geometry import ROOT, read_geometry
from run_fea import scale_wrench
from topology import FIT_STOP, element_energies, stiffness_unit, web_domain
from volumetric_topology import BLEND_MM, field, template
from voxel_mesh import STEPS, rasterize

BUDGETS = (
    ("wide", 0.0045, 1.4, 0.38),
    ("max", 0.0045, 2.3, 0),
    ("low", 0.0022, 0, 0),
)


def shape(x, y, width, stretch, depth, sign):
    result = []
    for center, radii, angle, slope in template(x, 0, sign, stretch):
        cx, cy, cz = center
        rx, ry, rz = radii
        result.append(([cx, y + cy * width, cz], [rx, ry * width, rz * depth], angle * width, slope))
    return result


def proposals(origin, eligible, centers, step, loss, work):
    pitch = step / 2
    domain = np.repeat(np.repeat(eligible, 2, axis=0), 2, axis=1)
    offsets = np.indices((74, 34)).reshape(2, -1).T - [37, 17]
    output = []
    for i, j in np.argwhere(eligible)[::2]:
        x, y = origin[:2] + step * (np.array([i, j]) + 0.5)
        if x < 27 or abs(y) > 3.5:
            continue
        nearby = np.abs(centers[:, 0] - x) < 14
        subset = np.flatnonzero(nearby)
        for width in (0.49, 0.83, 1.20, 1.55):
            for stretch, depth, sign in ((.95, 1.23, 1), (1.56, 1.25, -1), (1.56, .99, 1)):
                primitives = shape(x, y, width, stretch, depth, sign)
                mask = field(centers[nearby], primitives) <= 0
                ids = subset[mask]
                if len(ids) < 12:
                    continue
                # Bound the projection and reserve a ligament around each cavity.
                probe_xy = np.floor(([x, y] - origin[:2]) / pitch).astype(int) + offsets
                probe_xyz = np.column_stack([origin[:2] + pitch * (probe_xy + 0.5), np.zeros(len(offsets))])
                inside = field(probe_xyz, primitives) <= 0
                ij = probe_xy[inside]
                if len(ij) < 30 or not domain[tuple(ij.T)].all():
                    continue
                projected = np.zeros(domain.shape, dtype=bool)
                projected[tuple(ij.T)] = True
                reserve = np.flatnonzero(binary_dilation(projected, iterations=2))
                taken = np.flatnonzero(projected)
                # Favor efficient removal and mildly prefer larger connected cavities.
                cost = float(loss[ids].sum())
                mass_proxy = len(taken)
                merit = (cost + .24 * work[ids].sum()) / mass_proxy**1.16
                output.append((merit, cost, taken, reserve, primitives))
    if not output:
        raise ValueError("No enclosed shape fits the protected web.")
    return output, domain.size


def run():
    step = STEPS["coarse"]
    origin, solid = rasterize(*read_geometry("source")[:2], step)
    eligible, _ = web_domain(origin, solid, step)
    voxels, energies, compliance = element_energies(origin, solid, eligible, step, stiffness_unit(step), verify=True)
    with np.load(ROOT / "gait-source.npz") as history:
        loads = scale_wrench(history["loads"][WARMUP:FIT_STOP]).reshape(-1, 6)
    gait = loads.T @ loads / len(loads)
    loss = energies[:, 2, 2] / compliance[2, 2]
    work = np.einsum("eij,ij->e", energies, gait) / np.sum(compliance * gait)
    centers = origin + step * (voxels + 0.5)
    candidates, size = proposals(origin, eligible, centers, step, loss, work)
    for label, budget, area_weight, allowed_overlap in BUDGETS:
        reserved = np.zeros(size, dtype=bool)
        chosen = []
        predicted = 0.0
        ordered = sorted(candidates, key=lambda item: item[0] / len(item[2]) ** area_weight)
        for _, cost, taken, reserve, primitives in ordered:
            if predicted + cost > budget or reserved[taken].mean() > allowed_overlap:
                continue
            chosen.extend(primitives)
            reserved[reserve] = True
            predicted += cost
        plan = {
            "blendMm": BLEND_MM, "primitives": chosen, "cavities": len(chosen) // 3,
            "predictedComplianceIncreasePct": 100 * predicted,
        }
        path = ROOT / f"topology-volumetric-{label}-mask.json"
        path.write_text(json.dumps(plan, indent=2) + "\n")
        print(label, plan["cavities"], plan["predictedComplianceIncreasePct"], flush=True)


if __name__ == "__main__":
    run()
