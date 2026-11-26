"""Search smooth, non-extruded cavities using individual 3D element energies."""
import json

import numpy as np

from gait_constants import WARMUP
from geometry import ROOT, read_geometry
from run_fea import scale_wrench
from topology import FIT_STOP, element_energies, stiffness_unit, web_domain
from voxel_mesh import STEPS, rasterize

BLEND_MM = 0.18
MARGIN = 0.0031
VOLUME_LIMIT_MM3 = 155.0


def field(points, primitives):
    value = np.full(len(points), np.inf)
    for center, radii, angle, slope in primitives:
        local = points - center
        cosine, sine = np.cos(angle), np.sin(angle)
        u = (cosine * local[:, 0] + sine * local[:, 1]) / radii[0]
        v = (-sine * local[:, 0] + cosine * local[:, 1]) / radii[1]
        w = (local[:, 2] - slope * u) / radii[2]
        candidate = (np.sqrt(u*u + v*v + w*w) - 1) * radii[2]
        h = np.maximum(BLEND_MM - np.abs(value - candidate), 0) / BLEND_MM
        value = np.minimum(value, candidate) - h*h*BLEND_MM/4
    return value


def template(x, y, sign, stretch):
    return [
        ([x, y, 0.06], [6.4 * stretch, 1.18, 0.69], 0.0, 0.14),
        ([x + 2.2 * stretch, y + 0.80 * sign, -0.08], [3.3 * stretch, 1.02, 0.55], 0.38 * sign, -0.16),
        ([x + 0.7 * stretch, y - 0.68 * sign, 0.05], [2.95 * stretch, 0.91, 0.60], -0.34 * sign, 0.12),
    ]


def run():
    step = STEPS["coarse"]
    origin, solid = rasterize(*read_geometry("source")[:2], step)
    eligible, _ = web_domain(origin, solid, step)
    voxels, energies, compliance = element_energies(origin, solid, eligible, step, stiffness_unit(step), verify=True)
    centers = origin + step * (voxels + 0.5)
    source_z = float(compliance[2, 2])
    with np.load(ROOT / "gait-source.npz") as data:
        loads = scale_wrench(data["loads"][WARMUP:FIT_STOP]).reshape(-1, 6)
    gait = loads.T @ loads / len(loads)
    z_cost = energies[:, 2, 2] / source_z
    gait_cost = np.einsum("eij,ij->e", energies, gait) / np.sum(compliance * gait)
    xs, ys = [origin[i] + step * (np.arange(n) + 0.5) for i,n in enumerate(eligible.shape)]
    # Check the entire XY projection, including the parts between coarse FE samples.
    probes = np.array([[x, y, z] for x in np.arange(-11, 11.1, .375)
                       for y in np.arange(-3.5, 3.51, .375) for z in (-.375, 0, .375)])
    candidates = []
    for i, j in np.argwhere(eligible)[::2]:
        if not 29 <= xs[i] <= 125:
            continue
        for sign in (-1, 1):
            for stretch in (0.85, 1.15):
                primitives = template(xs[i], ys[j], sign, stretch)
                frame = probes + [xs[i], ys[j], 0]
                inside = field(frame, primitives) <= 0
                indices = np.floor((frame[inside, :2] - origin[:2]) / step).astype(int)
                if not eligible[tuple(indices.T)].all():
                    continue
                removed = np.flatnonzero(field(centers, primitives) <= 0)
                if len(removed) >= 12:
                    merit = (z_cost[removed] + .35 * gait_cost[removed]).mean()
                    candidates.append((merit, xs[i], removed, primitives))
    chosen = []
    predicted_loss = 0
    occupied = np.zeros(len(centers), dtype=bool)
    for _, x, removed, primitives in sorted(candidates, key=lambda candidate: candidate[0]):
        if any(abs(other_x - x) < 16 for other_x, _ in chosen):
            continue
        loss = z_cost[removed].sum()
        if predicted_loss + loss > MARGIN or (occupied.sum() + len(removed)) * step**3 > VOLUME_LIMIT_MM3:
            continue
        occupied[removed] = True
        predicted_loss += loss
        chosen.append((x, primitives))
    if not chosen:
        raise ValueError("No volumetric cavity fits the design limits.")
    report = {
        "blendMm": BLEND_MM, "primitives": [p for _, group in chosen for p in group],
        "cavities": len(chosen), "predictedComplianceIncreasePct": 100 * predicted_loss,
        "predictedRemovedVolumeMm3": float(occupied.sum() * step**3),
    }
    (ROOT / "topology-volumetric-mask.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report, flush=True)


if __name__ == "__main__":
    run()
