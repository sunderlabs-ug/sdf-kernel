"""Remove low-compliance-sensitivity web regions in three reanalysis rounds."""

import json

import numpy as np
from scipy.ndimage import binary_erosion
from skfem import Basis, ElementHex1, ElementVector, MeshHex, asm
from skfem.models.elasticity import lame_parameters, linear_elasticity

from elasticity import E, NU, setup
from gait import WARMUP
from geometry import ROOT, read_geometry
from run_fea import scale_wrench
from voxel_mesh import STEPS, grid_to_hex, rasterize

FIT_STOP = 1500
TARGET_STIFFNESS = 0.995
# Disk footprint is the admissible update. Neighbouring updates can merge.
GROWTH_RADIUS_CELLS = 2


def stiffness_unit(step):
    ref = MeshHex.init_tensor([0, step], [0, step], [0, step])
    basis = Basis(ref, ElementVector(ElementHex1()), intorder=2)
    indices = basis.element_dofs[:, 0]
    matrix = asm(linear_elasticity(*lame_parameters(E, NU)), basis).toarray()
    return matrix[np.ix_(indices, indices)]


def web_domain(origin, solid, step, rib_buffer_cells=2):
    xs, _, zs = [origin[i] + step * (np.arange(n) + 0.5) for i, n in enumerate(solid.shape)]
    web = np.abs(zs) < 1.5
    columns = np.all(solid[:, :, web], axis=2) & ~np.any(solid[:, :, ~web], axis=2)
    # Keep material between the cut and the transition into each rib.
    protected = binary_erosion(columns, iterations=rib_buffer_cells) if rib_buffer_cells else columns
    protected &= ((xs >= 22) & (xs <= 140))[:, None]
    return protected, web


def element_energies(origin, solid, eligible, step, element_stiffness, verify):
    points, cells = grid_to_hex(origin, solid, step)
    basis, modes, compliance, _ = setup(points, cells)
    voxel_indices = np.argwhere(solid)
    if not np.allclose(points[basis.mesh.t.T].mean(axis=1), origin + step * (voxel_indices + 0.5)):
        raise ValueError("FE element ordering disagrees with the voxel grid.")
    design = np.where(eligible[voxel_indices[:, 0], voxel_indices[:, 1]])[0]
    if verify:
        energy = np.zeros((6, 6))
        for start in range(0, len(cells), 5000):
            whole = modes[basis.element_dofs[:, start:start + 5000].T]
            energy += np.einsum("edi,df,efj->ij", whole, element_stiffness, whole, optimize=True)
        if np.linalg.norm(energy - compliance) > 1e-6 * np.linalg.norm(compliance):
            raise ValueError("Element strain energies do not reproduce the global compliance.")
    responses = modes[basis.element_dofs[:, design].T]
    local = np.einsum("edi,df,efj->eij", responses, element_stiffness, responses, optimize=True)
    return voxel_indices[design], local, compliance


def sensitivities(origin, solid, eligible, step, covariance, element_stiffness, verify):
    voxels, local, compliance = element_energies(origin, solid, eligible, step, element_stiffness, verify)
    xy = tuple(voxels[:, :2].T)
    gait_score = np.zeros(eligible.shape)
    thickness_score = np.zeros_like(gait_score)
    np.add.at(gait_score, xy, np.einsum("eij,ij->e", local, covariance))
    np.add.at(thickness_score, xy, local[:, 2, 2])
    if np.min(gait_score) < -1e-9 or np.min(thickness_score) < -1e-9:
        raise ValueError("Removing a positive stiffness contribution cannot reduce compliance.")
    return gait_score, thickness_score, compliance


def cut_round(allowed, removed, gait, lateral, cap, goal):
    radius = GROWTH_RADIUS_CELLS
    d = np.arange(-radius, radius + 1)
    footprint = d[:, None] ** 2 + d**2 <= radius**2
    offsets = np.argwhere(footprint) - radius
    centers = np.argwhere(binary_erosion(allowed, structure=footprint))
    coordinates = (centers[:, None, :] + offsets).transpose(2, 0, 1)
    used_lateral = 0.0
    while np.count_nonzero(removed) < goal:
        # Count only new columns. Adjacent footprints can merge into a slot.
        new = ~removed[tuple(coordinates)]
        size = new.sum(axis=1)
        left = goal - np.count_nonzero(removed)
        cost = (new * gait[tuple(coordinates)]).sum(axis=1)
        z_cost = (new * lateral[tuple(coordinates)]).sum(axis=1)
        viable = (size > 0) & (size <= left + 1) & (z_cost + used_lateral <= cap)
        if not np.any(viable):
            break
        merit = np.full(len(size), np.inf)
        merit[viable] = cost[viable] / size[viable]
        winner = merit.argmin()
        removed[tuple(coordinates[:, winner, :])] = True
        used_lateral += z_cost[winner]
    return removed


def run():
    step = STEPS["coarse"]
    vertices, faces, initial_volume = read_geometry("source")
    bore_volume = read_geometry("candidate")[2]
    origin, solid = rasterize(vertices, faces, step)
    allowed, web = web_domain(origin, solid, step)
    active = solid.copy()
    removed = np.zeros(allowed.shape, dtype=bool)
    goal = round((initial_volume - bore_volume) / (3 * step**2))
    load_history = np.load(ROOT / "gait-source.npz")["loads"][WARMUP:FIT_STOP]
    samples = scale_wrench(load_history).reshape(-1, 6)
    covariance = samples.T @ samples / len(samples)
    element_stiffness = stiffness_unit(step)
    rounds = []
    source_compliance = None
    for index, fraction in enumerate((0.35, 0.70, 1.0), start=1):
        gait, lateral, response = sensitivities(origin, active, allowed & ~removed, step,
                                                 covariance, element_stiffness, verify=index == 1)
        if source_compliance is None:
            source_compliance = float(response[2, 2])
        budget = source_compliance / TARGET_STIFFNESS - float(response[2, 2])
        # The derivative is first-order. Reserve headroom before deciding
        # whether the exact reanalysis clears the original stiffness floor.
        removed = cut_round(allowed, removed, gait, lateral, max(0, budget) * 0.85,
                            round(goal * fraction))
        active = solid & ~(removed[:, :, None] & web[None, None, :])
        record = {
            "round": index,
            "columns": int(removed.sum()),
            "input_gait_compliance_nmm": float(np.sum(response * covariance)),
            "input_lateral_compliance_mm_per_n": float(response[2, 2]),
        }
        print(json.dumps(record), flush=True)
        rounds.append(record)
    if not np.any(removed):
        raise ValueError("No admissible topology removal under this stiffness allowance.")
    details = {
        "step_mm": step, "origin_xy_mm": origin[:2].tolist(), "target_columns": goal,
        "target_volume_mm3": initial_volume - bore_volume,
        "rounds": rounds,
    }
    matched = cut_round(allowed, removed.copy(), gait, lateral, np.inf, goal)
    for name, mask in (("topology", removed), ("topology-matched", matched)):
        report = {**details, "columns": np.argwhere(mask).tolist()}
        (ROOT / f"{name}-mask.json").write_text(json.dumps(report, indent=2) + "\n")


def export_trimmed_mask():
    # If the first-order stiffness constraint misses in the 3D reanalysis,
    # return 2.25 mm at the knee-side end of the opening to solid material.
    path = ROOT / "topology-mask.json"
    report = json.loads(path.read_text())
    columns = np.asarray(report["columns"])
    first_x = columns[:, 0].min()
    report["columns"] = columns[columns[:, 0] >= first_x + 3].tolist()
    report["trimmed_from_knee_side_mm"] = 3 * report["step_mm"]
    (ROOT / "topology-trimmed-mask.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["--trim"]:
        export_trimmed_mask()
        sys.exit(0)
    run()
