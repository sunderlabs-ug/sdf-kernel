"""3D small-strain isotropic elasticity in N, mm and MPa."""

import numpy as np
from scipy.sparse import diags
from scipy.sparse.linalg import cg, splu
from pyamg import smoothed_aggregation_solver
from skfem import Basis, ElementHex1, ElementVector, MeshHex, asm
from skfem.models.elasticity import lame_parameters, linear_elasticity

E, NU = 1650.0, 0.39  # nominal modulus; Poisson ratio is an assumed study input
FOOT = np.array([160.0, 0.0, 0.0])
MOMENT_SCALE = 100.0  # load basis uses 100 N mm per unit moment


def rigid_modes(points, origin):
    offset = (points - origin) / MOMENT_SCALE
    translations = np.broadcast_to(np.eye(3), (len(points), 3, 3))
    rotations = np.cross(np.eye(3)[None, :, :], offset[:, None, :]).transpose(0, 2, 1)
    return np.concatenate((translations, rotations), axis=2).reshape(-1, 6)


def fixtures(basis, clamp_z=9.0):
    mesh = basis.mesh
    boundary = mesh.boundary_facets()
    facets = mesh.facets[:, boundary].T
    vertices = mesh.p.T[facets]
    centroids = vertices.mean(axis=1)
    x, y, z = centroids.T
    normal = np.cross(vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0])
    areas = np.prod(np.sort(np.ptp(vertices, axis=1), axis=1)[:, 1:], axis=1)
    normals = normal / np.linalg.norm(normal, axis=1)[:, None]
    radial = centroids[:, :2] - FOOT[:2]
    radius = np.linalg.norm(radial, axis=1)
    # CAD-Z is the knee shaft direction. Couple the raised square socket to
    # an ideal rigid mount. Distribute the foot wrench over the bare outer ring.
    fixed = basis.get_dofs(facets=boundary[(x**2 + y**2 < 9**2) & (z >= clamp_z)]).all()
    bearing = ((radius > 12.5) & (radius < 14.0)
               & (np.abs(normals[:, 2]) < 0.5))
    weights = np.bincount(facets[bearing].ravel(), np.repeat(areas[bearing] / 4, 4),
                          minlength=basis.N // 3)
    if len(fixed) == 0 or np.count_nonzero(weights) < 6 or np.any(weights[fixed // 3] > 0):
        raise ValueError("The knee and foot surface patches must be nonempty and disjoint.")
    return fixed, weights


def solve_loads(basis, fixed_dofs, loads, e=E, nu=NU):
    form = linear_elasticity(*lame_parameters(e, nu))
    if basis.mesh.nelements <= 20_000:
        matrix = asm(form, basis).tocsc()
    else:
        # Bound temporary assembly memory even on the finer voxel grid.
        matrix = None
        for start in range(0, basis.mesh.nelements, 10_000):
            subset = Basis(basis.mesh, basis.elem, intorder=2,
                           elements=np.arange(start, min(start + 10_000, basis.mesh.nelements)))
            piece = asm(form, subset).tocsc()
            matrix = piece if matrix is None else matrix + piece
    free = np.setdiff1d(np.arange(basis.N), fixed_dofs)
    rhs = loads[free]
    stiffness = matrix[free][:, free].tocsc()
    scale = 1 / np.sqrt(stiffness.diagonal())
    scaling = diags(scale, format="csc")
    scaled_stiffness = scaling @ stiffness @ scaling
    u = np.zeros_like(loads)
    if len(free) < 65_000:
        factor = splu(scaled_stiffness, permc_spec="MMD_AT_PLUS_A",
                      diag_pivot_thresh=0, options={"SymmetricMode": True})
        u[free] = scale[:, None] * factor.solve(scale[:, None] * rhs)
    else:
        coords = basis.doflocs[:, ::3].T
        near_null = rigid_modes(coords, coords.mean(axis=0))[free] / scale[:, None]
        # Use node blocks only when constraints fix all three components of a node.
        fixed_components = np.bincount(fixed_dofs // 3)
        whole_nodes = np.all((fixed_components == 0) | (fixed_components == 3))
        amg_matrix = (scaled_stiffness.tobsr(blocksize=(3, 3)) if whole_nodes
                      else scaled_stiffness.tocsr())
        hierarchy = smoothed_aggregation_solver(amg_matrix, B=near_null, max_coarse=180)
        preconditioner = hierarchy.aspreconditioner()
        for j, force in enumerate(rhs.T):
            solution, info = cg(scaled_stiffness, scale * force, M=preconditioner,
                                rtol=2e-10, maxiter=550)
            if info != 0:
                raise ValueError(f"Elastic CG failed for load basis {j}: {info}")
            u[free, j] = scale * solution
    imbalance = matrix @ u - loads
    residual = np.linalg.norm(imbalance[free], axis=0) / np.linalg.norm(loads, axis=0)
    if residual.max() > 1e-5:
        raise ValueError(f"Elastic solve failed free-DOF residual check: {residual.max():.2e}")
    return u, imbalance, float(residual.max())


def load_basis(points, weights):
    # Virtual work against three translations and rotations recovers the
    # prescribed net wrench while distributing the forces by patch area.
    modes = rigid_modes(points, FOOT)
    weighted = modes * np.repeat(weights, 3)[:, None]
    loads = np.linalg.solve(modes.T @ weighted, weighted.T).T
    if not np.allclose(modes.T @ loads, np.eye(6), atol=1e-10):
        raise ValueError("Foot traction does not recover the six prescribed wrench components.")
    return loads, modes


def setup(points, cells, clamp_z=9.0):
    mesh = MeshHex(points.T.copy(), cells.T.copy())
    elements = ElementVector(ElementHex1())
    center = (np.full((3, 1), 0.5), np.ones(1))
    basis = Basis(mesh, elements, quadrature=center)
    if not np.array_equal(np.stack(basis.split_indices(), axis=1).ravel(), np.arange(basis.N)):
        raise ValueError("Expected DOFs ordered by point and axis.")
    fixed, weights = fixtures(basis, clamp_z)
    loads, modes = load_basis(basis.doflocs[:, ::3].T, weights)
    stiffness_basis = Basis(mesh, elements, intorder=2) if len(cells) <= 20_000 else None
    # Batch quadrature bases are created without constructing all 24 shape
    # derivative fields for every element at once.
    u, reactions, residual = solve_loads(stiffness_basis or basis, fixed, loads)
    equilibrium = np.max(np.abs(modes.T @ reactions + np.eye(6)))
    if equilibrium > 1e-5:
        raise ValueError(f"Foot load and knee reactions do not equilibrate: {equilibrium:.2e}")
    compliance = loads.T @ u
    reciprocity = np.linalg.norm(compliance - compliance.T) / np.linalg.norm(compliance)
    compliance = (compliance + compliance.T) / 2
    if reciprocity > 1e-6 or np.linalg.eigvalsh(compliance).min() <= 0:
        raise ValueError(f"Invalid generalized compliance: reciprocity error {reciprocity:.2e}.")
    return basis, u, compliance, {
        "nodes": len(points),
        "hexahedra": len(cells),
        "clamp_nodes": len(fixed) // 3,
        "foot_nodes": int(np.count_nonzero(weights)),
        "foot_area_mm2": float(weights.sum()),
        "residual": residual,
        "reaction_balance_error": float(equilibrium),
        "reciprocity_error": float(reciprocity),
    }


def von_mises(basis, displacement):
    grad = basis.interpolate(displacement).grad[..., 0]
    strain = 0.5 * (grad + grad.swapaxes(0, 1))
    shear_modulus = lame_parameters(E, NU)[1]
    deviatoric = strain - np.eye(3)[:, :, None] * np.einsum("iik->k", strain) / 3
    return shear_modulus * np.sqrt(6 * np.einsum("ijk,ijk->k", deviatoric, deviatoric))
