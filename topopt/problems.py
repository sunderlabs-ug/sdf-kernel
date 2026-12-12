"""Four industrial topology-optimisation demos. Units: mm, N, MPa.

Supports and loads act only on passive-solid material (bolt bosses, pads,
bearing housings), so they stay attached whatever the optimiser removes.
"""

from math import cos, radians, sin

from topopt.domain import (Load, Material, Problem, box, cylinder, difference, intersection, plane,
                           union)

ALUMINIUM = Material("aluminium 6061-T6", 68_900.0, 0.33, 2.70)
PA12 = Material("PA12 (EOS PA 2200 nominal)", 1_650.0, 0.39, 0.93)
PLYWOOD = Material("plywood-like isotropic (simplification)", 9_000.0, 0.30, 0.68)
X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)


def motor_bracket():
    """NEMA 17 motor mount: base bolted with 4 M5 screws, motor on the x = 0 face."""
    pads = [(x, y) for x in (20, 50) for y in (-26, 26)]
    bosses = [(y, z) for y in (-15.5, 15.5) for z in (29.5, 60.5)]
    boss = lambda y, z, r: cylinder((0, y, z), X, r, 0, 5)
    face_ring = difference(cylinder((0, 0, 45), X, 20, 0, 5), cylinder((0, 0, 45), X, 12, -1, 6))
    face = intersection(union(*[boss(y, z, 4.6) for y, z in bosses]), box((-0.1, -24, 24), (0.1, 24, 66)))
    return Problem(
        name="motor-bracket", title="Motor mount bracket", voxel_mm=1.5, origin=(0, -36, 0),
        shape=(40, 48, 44), material=ALUMINIUM, volume_fraction=0.24,
        domain=intersection(plane((1, 0, 1), 72 / 2**0.5),
                            union(box((0, -33, 0), (60, -12, 66)), box((0, 12, 0), (60, 33, 66)))),
        solid=union(face_ring, *[boss(y, z, 4.5) for y, z in bosses],
                    *[cylinder((x, y, 0), Z, 6, 0, 6) for x, y in pads]),
        void=union(cylinder((0, 0, 45), X, 11.5, -1, 61),
                   *[cylinder((0, y, z), X, 1.7, -1, 6) for y, z in bosses],
                   *[cylinder((x, y, 0), Z, 2.75, -1, 7) for x, y in pads],
                   *[cylinder((0, y, z), X, 3.5, 5, 61) for y, z in bosses],
                   *[cylinder((x, y, 0), Z, 5.25, 6, 67) for x, y in pads]),
        fixed=union(*[cylinder((x, y, 0), Z, 6.1, -1, 0.01) for x, y in pads]),
        load_cases={
            "motor weight, 50 N with 30 mm overhang": [
                Load(face, force_n=(0, 0, -50)),
                Load(face, torque_nmm=-1_500.0, point=(0, 0, 45), axis=Y),
            ],
            "torque reaction, 1 N m": [Load(face, torque_nmm=1_000.0, point=(0, 0, 45), axis=X)],
        },
        notes=["Base pads are clamped on their bottom faces.",
               "Two side gussets only; screwdriver paths to all eight screws stay open.",
               "The pilot and shaft clearance (23 mm) runs through the whole part."],
    )


def gripper_finger():
    """Parallel-jaw finger, 12 mm thick, extruded: flange on 2 M4 inserts, pad on the +x face."""
    holes = (7, 31)
    face = box((45.9, -7, 68), (46.1, 7, 90))
    return Problem(
        name="gripper-finger", title="Gripper finger", voxel_mm=1.0, origin=(0, -6, 0),
        shape=(46, 12, 90), material=PA12, volume_fraction=0.2, filter_voxels=2.2, extrude_axis=1,
        domain=union(box((0, -6, 8), (40, 6, 68)), box((18, -6, 68), (40, 6, 90))),
        solid=union(box((0, -6, 0), (38, 6, 8)), box((40, -6, 68), (46, 6, 90))),
        void=union(*[cylinder((x, 0, 0), Z, 2.8, -1, 7) for x in holes]),
        fixed=union(*[cylinder((x, 0, 0), Z, 5.5, -1, 0.01) for x in holes]),
        load_cases={
            "grip, 40 N": [Load(face, force_n=(-40, 0, 0))],
            "slip, 10 N": [Load(face, force_n=(0, 10, 0))],
            "fingertip pinch, 25 N": [Load(box((45.9, -7, 84), (46.1, 7, 90)), force_n=(-25, 0, -8))],
        },
        notes=["The flange is clamped around two M4 heat-set inserts; screws come from the jaw side.",
               "Every design variable is shared through the 12 mm thickness, so the web is a cut-out "
               "profile that can be laser-cut, milled or printed flat."],
    )


def arm_link():
    """Arm link between two 6204 bearing seats (47 mm), 150 mm apart, milled from 24 mm plate."""
    housing = lambda x: difference(cylinder((x, 0, 0), Z, 31, -12, 12), cylinder((x, 0, 0), Z, 23.5, -13, 13))
    seat = lambda x: intersection(cylinder((x, 0, 0), Z, 25.6, -13, 13), housing(x))
    away_from_axis = union(box((100, 4, -20), (200, 40, 20)), box((100, -40, -20), (200, -4, 20)))
    return Problem(
        name="arm-link", title="Robot arm link", voxel_mm=2.0, origin=(-32, -32, -20),
        shape=(107, 32, 20), material=ALUMINIUM, volume_fraction=0.3, filter_voxels=2.5, extrude_axis=2,
        domain=box((0, -31, -12), (150, 31, 12)),
        solid=union(housing(0), housing(150)),
        void=union(cylinder((0, 0, 0), Z, 23.5, -21, 21), cylinder((150, 0, 0), Z, 23.5, -21, 21)),
        fixed=cylinder((0, 0, 0), Z, 25.6, -13, 13),
        load_cases={
            "in-plane bending, 400 N": [Load(seat(150), force_n=(0, 400, 0))],
            "out-of-plane bending, 250 N": [Load(seat(150), force_n=(0, 0, 250))],
            "torsion, 15 N m": [Load(intersection(seat(150), away_from_axis), torque_nmm=15_000.0,
                                     point=(150, 0, 0), axis=X)],
        },
        notes=["The first bearing seat is fixed; loads act on the second seat's bore wall.",
               "Every design variable is shared through the 24 mm thickness: pockets cut straight "
               "through, as on a milled or water-jet plate."],
    )


def chair():
    """Side chair: a moulded seat at 450 mm and a wrapped backrest reclined to 102 degrees,
    carried by two side frames to four feet. x points forward, z up."""
    t = radians(12)
    n, up = (cos(t), 0, sin(t)), (-sin(t), 0, cos(t))
    back = lambda r, a, b: cylinder((630 * n[0], 0, 450 + 630 * n[2]), up, r, a, b)
    pan = lambda r: cylinder((0, 0, 1650), X, r, 0, 420)
    sides = lambda lo, hi, y, z, top: union(box((lo, y, z), (hi, 210, top)), box((lo, -210, z), (hi, -y, top)))
    seat = difference(pan(1220), pan(1200))
    rest = difference(back(650, 90, 360), back(630, 80, 370))
    posts = intersection(sides(-130, 80, 140, 400, 780), difference(back(700, -45, 305), back(630, -55, 315)))
    frame = union(sides(-40, 420, 160, 0, 450), posts, box((0, -210, 400), (420, 210, 430)))
    feet = union(*[sides(x, x + 50, 160, 0, 20) for x in (-40, 370)])
    sit = lambda x0, x1: intersection(box((x0, -150, 440), (x1, 150, 470)), difference(pan(1205), pan(1195)))
    lumbar = intersection(box((-100, -150, 530), (70, 150, 710)),
                          difference(back(635, 110, 210), back(625, 100, 220)))
    return Problem(
        name="chair", title="Chair", voxel_mm=10.0, origin=(-130, -210, 0),
        shape=(55, 42, 84), material=PLYWOOD, volume_fraction=0.26, filter_voxels=2.0,
        domain=frame,
        solid=union(seat, rest, feet),
        void=union(box((60, -155, -1), (430, 155, 360)), box((70, -220, -1), (310, 220, 260))),
        fixed=box((-50, -220, -1), (430, 220, 0.1)),
        load_cases={
            "seated, 1000 N": [Load(sit(60, 300), force_n=(0, 0, -1_000))],
            "perched on the front edge, 650 N": [Load(sit(350, 410), force_n=(0, 0, -650))],
            "leaning back, 150 N": [Load(lumbar, force_n=(-147, 0, -31))],
        },
        notes=["Isotropic plywood-like material is a simplification: real plywood is orthotropic.",
               "The seat dishes 10 mm across its width; the backrest wraps on a 640 mm radius.",
               "Feet are clamped, so tipping is not modelled."],
    )


PROBLEMS = {p.__name__.replace("_", "-"): p for p in (motor_bracket, gripper_finger, arm_link, chair)}
