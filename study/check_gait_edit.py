"""Regression checks for editing lower-leg mass properties before a replay."""

import sys

import numpy as np

from gait import UPSTREAM, replay, robot_model
from gait_constants import LEGS
from geometry import DENSITY, read_geometry, signed_delta, solid_moments

ZERO = (0.0, np.zeros(3), np.zeros((3, 3)))


def check_null_edit(xs, fs):
    """A zero delta still re-diagonalizes and recompiles; the replay must not move."""
    _, vertical0, pose0, source = replay(robot_model(), xs, fs)
    _, vertical1, pose1, edited = replay(robot_model(ZERO), xs, fs)
    key = "positive_joint_work_per_meter_j"
    contacts = np.array_equal(vertical0 > 0, vertical1 > 0)
    base = float(np.abs(pose1 - pose0).max())
    work = abs(edited[key] / source[key] - 1)
    print(f"Null edit: contact masks equal {contacts}; base drift {base:.2e} m; work change {work:.2e}")
    if not contacts or base > 1e-8 or work > 1e-6:
        raise ValueError("A zero mass edit changed the replay.")


def check_mass(variant):
    """The surface integral must match the exporter's volume and reach the compiled model."""
    vertices, faces, volume = read_geometry(variant)
    integrated = solid_moments(vertices, faces)[0]
    reported = DENSITY * volume * 1e-9
    if abs(integrated / reported - 1) > 1e-4:
        raise ValueError(f"{variant}: integrated mass {integrated} vs exported {reported}.")
    delta = signed_delta(variant)
    source, edited = robot_model(), robot_model(delta)
    for leg in LEGS:
        change = edited.body(f"{leg}_LOWER_LEG").mass[0] - source.body(f"{leg}_LOWER_LEG").mass[0]
        if abs(change - delta[0]) > 1e-12:
            raise ValueError(f"{variant}: {leg} mass changed by {change}, expected {delta[0]}.")
    print(f"{variant}: mass delta {1000 * delta[0]:+.5f} g per leg")


if __name__ == "__main__":
    with np.load(UPSTREAM / "trot_traj.npz") as plan:
        xs, fs = plan["xs_plan"], plan["f_plan"].reshape(-1, 4, 3)
    check_null_edit(xs, fs)
    for name in sys.argv[1:] or ["candidate"]:
        check_mass(name)
