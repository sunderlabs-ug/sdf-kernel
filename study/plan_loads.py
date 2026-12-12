"""Planned foot forces from the published trot, in each lower leg's CAD frame.

The replayed contact forces include feet sliding at the friction limit, which
the plan never asks for. This independent load set uses the trajectory
optimizer's own forces along the planned pose: force only, applied at the foot
centre, as in the controller's feedforward. Writes out/gait-fea/plan-loads.npz
with the same (frame, leg, 6) layout as gait-source.npz.
"""

import mujoco as mj
import numpy as np

from gait import UPSTREAM, robot_model, world_frames
from gait_constants import LEGS, WARMUP
from geometry import ROOT


def planned_wrenches():
    model = robot_model()
    data = mj.MjData(model)
    ids = [model.body(f"{leg}_LOWER_LEG").id for leg in LEGS]
    with np.load(UPSTREAM / "trot_traj.npz") as plan:
        xs, fs = plan["xs_plan"], plan["f_plan"].reshape(-1, 4, 3)
    loads = np.zeros((len(xs), 4, 6))
    for frame, x in enumerate(xs):
        data.qpos[:] = x[np.r_[0:3, 6, 3:6, 7:19]]
        mj.mj_kinematics(model, data)
        bases, _ = world_frames(data, ids)
        for leg, basis in enumerate(bases):
            loads[frame, leg, :3] = basis.T @ fs[frame, leg]
    return loads


if __name__ == "__main__":
    loads = planned_wrenches()
    np.savez_compressed(ROOT / "plan-loads.npz", loads=loads)
    analyzed = loads[WARMUP:]
    print(f"{len(analyzed)} frames; max |F| {np.linalg.norm(analyzed[..., :3], axis=-1).max():.2f} N; "
          f"max |CAD-Z| {np.abs(analyzed[..., 2]).max():.2f} N")
