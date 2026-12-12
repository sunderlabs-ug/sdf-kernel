import json
import re
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1] / "out/gait-fea"
VOLUMETRIC_LAYOUTS = ("topology-volumetric", "topology-volumetric-max", "topology-volumetric-wide", "topology-volumetric-low")
DENSITY = 930.0  # kg/m³, nominal EOS PA 2200
CAD_TO_LEFT = np.array([[0, -1, 0], [0, 0, 1], [-1, 0, 0]])


def is_volumetric_layout(name):
    return name in VOLUMETRIC_LAYOUTS or re.fullmatch(r"topology-volumetric-boundary-[0-9]{2,3}", name) is not None


def study_variant(name):
    names = ("source", "candidate", "topology", "topology-matched", "topology-trimmed", "topology-gait", "topology-torsion", "topology-organic")
    if name not in names and not is_volumetric_layout(name):
        raise ValueError(f"Unknown study geometry: {name}")
    return name


def read_geometry(name):
    data = json.loads((ROOT / f"{name}.json").read_text())
    if "vertices" not in data:
        # Open-span exporters store only metadata; the solid is the exported STL.
        vertices, faces, volume = read_stl((ROOT / f"solo12-gait-{name}.stl").read_bytes())
        if abs(volume / data["volume"] - 1) > 1e-6:
            raise ValueError(f"{name} STL volume {volume} differs from its export record {data['volume']}.")
        return vertices, faces, data["volume"]
    vertices = np.asarray(data["vertices"], dtype=float).reshape(-1, 3)
    faces = np.asarray(data["faces"], dtype=np.int32).reshape(-1, 3)
    return vertices, faces, data["volume"]


def read_stl(data):
    dtype = np.dtype([("normal", "<f4", (3,)), ("points", "<f4", (3, 3)), ("attribute", "<u2")])
    if len(data) < 84:
        raise ValueError("Incomplete STL header.")
    count = int.from_bytes(data[80:84], "little")
    if count == 0 or len(data) != 84 + count * dtype.itemsize:
        raise ValueError("Invalid binary STL size.")
    triangles = np.frombuffer(data, dtype=dtype, offset=84)["points"].astype(float)
    a, b, c = triangles.transpose(1, 0, 2)
    volume = np.einsum("ni,ni->", a, np.cross(b, c)) / 6
    if not np.isfinite(volume) or volume <= 0:
        raise ValueError("Expected a closed STL with positive volume.")
    vertices, indices = np.unique(triangles.reshape(-1, 3), axis=0, return_inverse=True)
    return vertices, indices.reshape(-1, 3), volume


def solid_moments(vertices, faces):
    """Mass, first moment and inertia about the CAD origin, in SI units."""
    tri = vertices[faces] / 1000.0
    volume = np.einsum("ni,ni->n", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])) / 6
    summed = tri.sum(axis=1)
    first = DENSITY * (volume @ summed) / 4
    second = DENSITY * (
        np.einsum("n,ni,nj->ij", volume, summed, summed)
        + np.einsum("n,nki,nkj->ij", volume, tri, tri)
    ) / 20
    return DENSITY * volume.sum(), first, np.trace(second) * np.eye(3) - second


def cad_frame(leg_index):
    sign = 1 if leg_index % 2 == 0 else -1
    return np.diag([1, sign, 1]) @ CAD_TO_LEFT, np.array([0, sign * 0.008, 0])


def parallel_axis(offset):
    return (offset @ offset) * np.eye(3) - np.outer(offset, offset)


def signed_delta(variant):
    """Edited minus source mass, first moment and inertia about the CAD origin.

    Unlike ``removed_material`` this also represents designs that add material.
    """
    source = solid_moments(*read_geometry("source")[:2])
    edited = solid_moments(*read_geometry(variant)[:2])
    return tuple(after - before for before, after in zip(source, edited))


def removed_material(variant="candidate"):
    mass1, first1, inertia1 = solid_moments(*read_geometry("source")[:2])
    mass2, first2, inertia2 = solid_moments(*read_geometry(variant)[:2])
    mass = mass1 - mass2
    if not 0 < mass < mass1:
        raise ValueError("Edited mesh must remove a positive amount of polymer.")
    center = (first1 - first2) / mass
    central = inertia1 - inertia2 - mass * parallel_axis(center)
    if np.linalg.eigvalsh(central).min() <= 0:
        raise ValueError("Removed material has invalid inertia.")
    return mass, center, central
