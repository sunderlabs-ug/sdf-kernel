"""Replay the published trajectory with an unassisted Solo12 in MuJoCo."""

import json
from urllib.request import urlopen
from zipfile import ZipFile
from io import BytesIO

import mujoco as mj
import numpy as np
from scipy.spatial.transform import Rotation

from geometry import ROOT, cad_frame, parallel_axis, signed_delta
from gait_constants import LEGS, REV, WARMUP

UPSTREAM = ROOT / "upstream/examples"
KP, KD, TORQUE_LIMIT = 12.0, 0.25, 1.8


def fetch_inputs():
    names = ["world_solo12.xml", "trot_traj.npz"] + [
        f"solo12_stl/{name}.stl" for name in (
            "solo_12_base", "solo12_hip_fe_fl", "solo12_hip_fe_fr",
            "solo12_hip_fe_hl", "solo12_hip_fe_hr", "solo_foot",
            "solo_lower_leg_left_side", "solo_lower_leg_right_side",
            "solo_upper_leg_left_side", "solo_upper_leg_right_side",
        )
    ]
    if all((UPSTREAM / name).is_file() for name in names):
        return
    with urlopen(f"https://codeload.github.com/machines-in-motion/mujoco_utils/zip/{REV}", timeout=30) as request:
        with ZipFile(BytesIO(request.read())) as archive:
            for name in names:
                data = archive.read(f"mujoco_utils-{REV}/examples/{name}")
                path = UPSTREAM / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)


def robot_model(delta=None):
    """Compile the robot, adding a signed CAD-frame mass delta to each lower leg.

    ``delta`` is (mass, first moment, inertia) of edited minus source solid,
    about the CAD origin, in SI units. Editing a compiled MjModel in place
    leaves MuJoCo's collision bounding volumes in the old inertial frame and
    drops foot contacts, so the edit goes through MjSpec and recompiles.
    """
    path = str(UPSTREAM / "world_solo12.xml")
    if delta is None:
        return mj.MjModel.from_xml_path(path)
    mass, first, inertia = delta
    spec = mj.MjSpec.from_file(path)
    for i, leg in enumerate(LEGS):
        body = spec.body(f"{leg}_LOWER_LEG")
        axes, origin = cad_frame(i)
        rotation = Rotation.from_quat(body.iquat, scalar_first=True).as_matrix()
        prior_mass, prior_center = body.mass, np.array(body.ipos)
        # Sum both inertias about the body origin, then return to the new center.
        about_origin = rotation @ np.diag(body.inertia) @ rotation.T + prior_mass * parallel_axis(prior_center)
        moment = axes @ first
        about_origin += (
            axes @ inertia @ axes.T + mass * parallel_axis(origin)
            + 2 * (origin @ moment) * np.eye(3) - np.outer(origin, moment) - np.outer(moment, origin)
        )
        next_mass = prior_mass + mass
        next_center = (prior_mass * prior_center + moment + mass * origin) / next_mass
        principal, vectors = np.linalg.eigh(about_origin - next_mass * parallel_axis(next_center))
        if next_mass <= 0 or principal[0] <= 0 or principal[0] + principal[1] <= principal[2]:
            raise ValueError("The adjusted lower-leg assembly inertia is unphysical.")
        if np.linalg.det(vectors) < 0:
            vectors[:, -1] *= -1
        body.mass = next_mass
        body.ipos = next_center
        body.inertia = principal
        body.iquat = Rotation.from_matrix(vectors).as_quat(scalar_first=True)
        body.explicitinertial = True
    return spec.compile()


def world_frames(data, ids):
    bases, centers = [], []
    for i, body in enumerate(ids):
        axes, origin = cad_frame(i)
        rotation = data.xmat[body].reshape(3, 3)
        bases.append(rotation @ axes)
        centers.append(data.xpos[body] + rotation @ (origin + axes @ [0.16, 0, 0]))
    return bases, centers


def contact_wrenches(model, data, floor, geom_to_leg, bases, centers):
    wrenches = np.zeros((4, 6))
    z_load = np.zeros(4)
    other_z = 0.0
    wrench = np.empty(6)
    for index in range(data.ncon):
        contact = data.contact[index]
        if floor not in contact.geom:
            continue
        sign = 1 if floor == contact.geom[0] else -1
        geom = int(contact.geom[1] if sign > 0 else contact.geom[0])
        mj.mj_contactForce(model, data, index, wrench)
        frame = sign * contact.frame.reshape(3, 3).T
        force = frame @ wrench[:3]
        if geom not in geom_to_leg:
            other_z += force[2]
            continue
        leg, shell = geom_to_leg[geom]
        basis = bases[leg]
        # The upstream foot and shell are separate collision geoms. A shell
        # contact at the foot ring belongs to the same load path.
        if shell and abs((basis.T @ (contact.pos - centers[leg]))[0]) > 0.020:
            other_z += force[2]
            continue
        moment = frame @ wrench[3:] + np.cross(contact.pos - centers[leg], force)
        wrenches[leg, :3] += basis.T @ force
        wrenches[leg, 3:] += np.linalg.det(basis) * (basis.T @ moment) * 1000
        z_load[leg] += force[2]
    return wrenches, z_load, other_z


def rollout(xs, fs, variant, initial_height_offset=0.0):
    model = robot_model(None if variant == "source" else signed_delta(variant))
    return replay(model, xs, fs, initial_height_offset)


def replay(model, xs, fs, initial_height_offset=0.0):
    ids = [model.body(f"{leg}_LOWER_LEG").id for leg in LEGS]
    data = mj.MjData(model)
    data.qpos[:] = xs[0, np.r_[0:3, 6, 3:6, 7:19]]
    data.qpos[2] += initial_height_offset
    data.qvel[:] = xs[0, 19:]
    mj.mj_forward(model, data)
    floor = model.geom("floor").id
    # The pinned model declares the leg shell first, followed by the foot mesh.
    geom_to_leg = {}
    for i, body in enumerate(ids):
        geom = model.body_geomadr[body] + 1
        if mj.mj_id2name(model, mj.mjtObj.mjOBJ_MESH, model.geom_dataid[geom]) != "solo_foot":
            raise ValueError("Expected the named foot mesh on each lower leg.")
        geom_to_leg[geom] = (i, False)
        geom_to_leg[geom - 1] = (i, True)

    jacobian = np.empty((3, model.nv))
    loads, vertical, nonfoot, pose, torques, power = [], [], [], [], [], []
    for x, planned_force in zip(xs, fs, strict=True):
        mj.mj_step1(model, data)
        _, centers = world_frames(data, ids)
        command = KP * (x[7:19] - data.qpos[7:]) + KD * (x[25:] - data.qvel[6:])
        command += data.qfrc_bias[6:]
        for body, center, force in zip(ids, centers, planned_force, strict=True):
            mj.mj_jac(model, data, jacobian, None, center, body)
            command -= jacobian[:, 6:].T @ force
        data.ctrl[:] = np.clip(command, -TORQUE_LIMIT, TORQUE_LIMIT)
        power.append(np.maximum(data.ctrl * data.qvel[6:], 0).sum())
        mj.mj_step2(model, data)
        # Contact positions and kinematics refer to the dynamics evaluation.
        bases, centers = world_frames(data, ids)
        load, fz, stray = contact_wrenches(model, data, floor, geom_to_leg, bases, centers)
        loads.append(load)
        vertical.append(fz)
        nonfoot.append(stray)
        pose.append(data.qpos[:3].copy())
        torques.append(data.ctrl.copy())

    pose, vertical, torques = map(np.asarray, (pose, vertical, torques))
    if pose[:, 2].min() < 0.15 or pose[-1, 0] - pose[0, 0] < 0.35:
        raise ValueError("Replay did not complete an upright forward gait.")
    analyzed = slice(WARMUP, None)
    ground_ratio = vertical[analyzed].sum(axis=1).mean() / (model.body_mass.sum() * 9.81)
    if not 0.9 < ground_ratio < 1.1 or np.max(nonfoot) > 1e-6:
        raise ValueError(f"Unexpected ground balance: {ground_ratio:.4f}, peak non-foot contact {max(nonfoot):.4f} N.")
    analyzed_travel = pose[-1, 0] - pose[WARMUP, 0]
    positive_work = float(np.sum(power[WARMUP:]) * model.opt.timestep)
    summary = {
        "min_height_m": float(pose[:, 2].min()),
        "travel_m": float(pose[-1, 0] - pose[0, 0]),
        "robot_mass_kg": float(model.body_mass.sum()),
        "mean_vertical_to_weight": float(ground_ratio),
        "peak_foot_vertical_n": float(vertical[analyzed].max()),
        "torque_rms_nm": float(np.sqrt(np.mean(torques[analyzed] ** 2))),
        "max_joint_command_nm": float(np.abs(torques[analyzed]).max()),
        "positive_joint_work_j": positive_work,
        "positive_joint_work_per_meter_j": float(positive_work / analyzed_travel),
        "contact_frames_by_leg": (vertical[analyzed] > 0.5).sum(axis=0).tolist(),
    }
    return np.asarray(loads), vertical, pose, summary


def run():
    fetch_inputs()
    plan = np.load(UPSTREAM / "trot_traj.npz")
    xs, fs = plan["xs_plan"], plan["f_plan"].reshape(-1, 4, 3)
    summaries = {"height_sensitivity": {}}
    for offset in (0.0, -0.0005, 0.0005):
        for name in ("source", "candidate"):
            loads, vertical, pose, report = rollout(xs, fs, name, offset)
            if offset == 0:
                np.savez_compressed(ROOT / f"gait-{name}.npz", loads=loads, vertical=vertical, pose=pose)
                summaries[name] = report
            else:
                summaries["height_sensitivity"].setdefault(str(offset), {})[name] = report
    summaries["warmup_ms"] = WARMUP
    summaries["source_commit"] = REV
    (ROOT / "gait-summary.json").write_text(json.dumps(summaries, indent=2) + "\n")
    print(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    run()
