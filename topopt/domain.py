"""Signed-distance design domains on voxel grids, and the problem definition.

The primitives mirror the Lean CSG language in SdfKernel/Spec.lean (sphere,
plane, union, intersection, difference, offset); every one is 1-Lipschitz and
negative inside. `cylinder` adds one primitive the Lean language lacks: the
distance to an infinite axis, |p_perp| - r, clipped by two planes.
Units are millimetres, newtons and MPa.
"""

from dataclasses import dataclass, field

import numpy as np


def sphere(center, radius):
    center = np.asarray(center, float)
    return lambda p: np.linalg.norm(p - center, axis=-1) - radius


def plane(normal, offset):
    normal = np.asarray(normal, float)
    normal = normal / np.linalg.norm(normal)
    return lambda p: p @ normal - offset


def union(*shapes):
    return lambda p: np.min([s(p) for s in shapes], axis=0)


def intersection(*shapes):
    return lambda p: np.max([s(p) for s in shapes], axis=0)


def difference(a, b):
    return lambda p: np.maximum(a(p), -b(p))


def offset(shape, radius):
    return lambda p: shape(p) - radius


def box(lo, hi):
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    planes = [plane(axis, hi[i]) for i, axis in enumerate(np.eye(3))]
    planes += [plane(-axis, -lo[i]) for i, axis in enumerate(np.eye(3))]
    return intersection(*planes)


def cylinder(point, axis, radius, start, stop):
    """Solid cylinder around `axis` through `point`, between axial coordinates start and stop."""
    point, axis = np.asarray(point, float), np.asarray(axis, float) / np.linalg.norm(axis)

    def infinite(p):
        d = p - point
        return np.linalg.norm(d - (d @ axis)[..., None] * axis, axis=-1) - radius

    return intersection(infinite, plane(-axis, -(start + point @ axis)), plane(axis, stop + point @ axis))


EMPTY = lambda p: np.full(p.shape[:-1], np.inf)


@dataclass
class Material:
    name: str
    modulus_mpa: float
    poisson: float
    density_g_cm3: float


@dataclass
class Load:
    """Force on the passive-solid nodes inside `region`: a total force vector,
    or a torque `torque_nmm` about the line through `point` along `axis`."""
    region: object
    force_n: tuple = None
    torque_nmm: float = None
    point: tuple = None
    axis: tuple = None

    def nodal(self, xyz):
        """Equal share per node for forces; tangential forces summing to the torque."""
        if self.force_n is not None:
            return np.broadcast_to(np.asarray(self.force_n, float) / len(xyz), xyz.shape).copy()
        axis = np.asarray(self.axis, float) / np.linalg.norm(self.axis)
        radial = xyz - np.asarray(self.point, float)
        radial -= (radial @ axis)[:, None] * axis
        arm = np.linalg.norm(radial, axis=1)
        if np.any(arm < 1e-9):
            raise ValueError("Torque patch contains nodes on the torque axis.")
        tangent = np.cross(axis, radial) / arm[:, None]
        return tangent * self.torque_nmm / arm.sum()


@dataclass
class Problem:
    name: str
    title: str
    shape: tuple
    voxel_mm: float
    origin: tuple
    material: Material
    volume_fraction: float
    domain: object
    fixed: object
    load_cases: dict
    solid: object = EMPTY
    void: object = EMPTY
    filter_voxels: float = 1.5
    extrude_axis: int = None  # share each design variable along this grid axis (a 2.5-D part)
    notes: list = field(default_factory=list)

    def centers(self):
        idx = np.stack(np.meshgrid(*[np.arange(n) for n in self.shape], indexing="ij"), axis=-1)
        return np.asarray(self.origin, float) + (idx + 0.5) * self.voxel_mm

    def nodes(self):
        idx = np.stack(np.meshgrid(*[np.arange(n + 1) for n in self.shape], indexing="ij"), axis=-1)
        return np.asarray(self.origin, float) + idx * self.voxel_mm

    def masks(self):
        """Boolean element masks: active (solved), design (optimised), passive solid."""
        c = self.centers()
        void = self.void(c) <= 0
        solid = (self.solid(c) <= 0) & ~void
        active = ((self.domain(c) <= 0) | solid) & ~void
        return active, active & ~solid, solid
