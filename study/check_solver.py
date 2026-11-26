"""Independent closed-form checks for the hexahedral elasticity path."""

import numpy as np
from skfem import Basis, ElementHex1, ElementVector, MeshHex

from elasticity import E, solve_loads
from geometry import removed_material


def check_bar():
    length, width, height = 60, 8, 4
    mesh = MeshHex.init_tensor(np.linspace(0, length, 121), np.linspace(0, width, 17),
                               np.linspace(0, height, 9))
    basis = Basis(mesh, ElementVector(ElementHex1()), intorder=2)
    fixed = basis.get_dofs(lambda x: x[0] == 0).all()
    faces = mesh.facets_satisfying(lambda x: x[0] == length, boundaries_only=True)
    p = mesh.p.T[mesh.facets[:, faces].T]
    areas = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
    loads = np.zeros((basis.N, 2))
    for case, axis in enumerate((0, 2)):
        dofs = basis.nodal_dofs[axis, mesh.facets[:, faces].T]
        np.add.at(loads[:, case], dofs.ravel(), np.repeat(areas / (4 * width * height), 4))
    displacement, _, residual = solve_loads(basis, fixed, loads, E, 0)
    numerical = np.diag(loads.T @ displacement)
    analytic = np.array([length / (E * width * height), length**3 / (3 * E * width * height**3 / 12)])
    errors = np.abs(numerical / analytic - 1)
    if errors[0] > 1e-9 or errors[1] > 0.02:
        raise ValueError(f"Bar verification failed: {errors}")
    print(f"Axial error {errors[0]:.2e}; bending error {errors[1]:.4%}; residual {residual:.2e}")


def check_removed_material():
    mass, center, inertia = removed_material()
    if abs(mass * 1000 - 0.15821) > 0.0001 or abs(center[0] * 1000 - 44) > 0.05:
        raise ValueError("Removed material misses the approved studio variant.")
    print(f"Removed PA12 {mass * 1000:.6f} g at {center * 1000} mm.")
    print(f"Removed centroidal moments {np.linalg.eigvalsh(inertia)} kg m².")


if __name__ == "__main__":
    check_bar()
    check_removed_material()
