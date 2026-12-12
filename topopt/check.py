"""Fast checks of the topology optimiser: python -m topopt.check (from the repo root)."""

import numpy as np

from topopt.domain import EMPTY, Load, Material, Problem, box
from topopt.simp import Filter, Model, evaluate, optimize

STEEL = Material("isotropic test material", 200_000.0, 0.3, 7.85)


def cantilever(length, width, depth, h, solid_all, vf=1.0, load=-100.0):
    lo, hi = (0, 0, 0), (length, width, depth)
    end = box((length - 2 * h, -1, -1), (length + 1, width + 1, depth + 1))
    root = box((-1, -1, -1), (1e-9, width + 1, depth + 1))
    pads = box((-1, -1, -1), (2 * h, width + 1, depth + 1))
    return Problem(
        name="cantilever", title="Cantilever", voxel_mm=h, origin=(0, 0, 0),
        shape=tuple(int(round(v / h)) for v in (length, width, depth)),
        material=STEEL, volume_fraction=vf, domain=box(lo, hi),
        solid=box(lo, hi) if solid_all else lambda p: np.minimum(end(p), pads(p)),
        fixed=root, load_cases={"tip": [Load(box((length - 1e-9, -1, -1), (length + 1, width + 1, depth + 1)),
                                             force_n=(0, 0, load))]},
    )


def check_beam():
    """Full-solid cantilever against Timoshenko beam theory (shear coefficient 5/6)."""
    length, width, depth, h = 80.0, 8.0, 8.0, 1.0
    problem = cantilever(length, width, depth, h, solid_all=True)
    model = Model(problem)
    u, residual, _ = model.solve(np.ones(model.edof.shape[0]))
    tip = np.flatnonzero(np.isclose(model.xyz[:, 0], length))
    deflection = -u[3 * tip + 2, 0].mean()
    e, nu = STEEL.modulus_mpa, STEEL.poisson
    inertia = width * depth**3 / 12
    exact = 100 * length**3 / (3 * e * inertia) + 100 * length / (5 / 6 * e / (2 * (1 + nu)) * width * depth)
    error = deflection / exact - 1
    print(f"Cantilever tip deflection {deflection:.5f} mm vs Timoshenko {exact:.5f} mm ({error:+.2%}); "
          f"residual {residual:.1e}")
    if abs(error) > 0.03:
        raise ValueError("Cantilever deflection is outside 3% of beam theory.")


def check_gradient():
    """Adjoint compliance gradient through filter and projection against central differences."""
    problem = cantilever(12.0, 4.0, 4.0, 1.0, solid_all=False, vf=0.5)
    model = Model(problem)
    filt = Filter(model.active, 1.5)
    rng = np.random.default_rng(3)
    x = np.where(model.design, rng.uniform(0.2, 0.8, problem.shape), 0.0) + model.solid
    _, gradient, *_ = evaluate(model, filt, x, beta=4.0)
    worst = 0.0
    for flat in rng.choice(np.flatnonzero(model.design), 6, replace=False):
        index = np.unravel_index(flat, problem.shape)
        step = 1e-6
        plus, minus = x.copy(), x.copy()
        plus[index] += step
        minus[index] -= step
        numeric = (evaluate(model, filt, plus, 4.0)[0] - evaluate(model, filt, minus, 4.0)[0]) / (2 * step)
        worst = max(worst, abs(gradient[index] / numeric - 1))
    print(f"Sensitivity vs central differences: worst relative error {worst:.2e}")
    if worst > 1e-4:
        raise ValueError("Compliance sensitivity disagrees with finite differences.")


def check_volume():
    """A small optimisation meets its volume fraction and lowers compliance."""
    problem = cantilever(30.0, 6.0, 10.0, 1.0, solid_all=False, vf=0.3)
    model, filt, x, beta, history = optimize(problem, max_iter=60, beta_every=12, beta_max=8,
                                             log=lambda _: None)
    final = history[-1]
    print(f"Small cantilever: volume {final['volume_fraction']:.4f} (target 0.3), compliance "
          f"{history[0]['compliance_nmm']:.4g} -> {final['compliance_nmm']:.4g} N mm, grey {final['grey']:.3f}")
    if abs(final["volume_fraction"] - 0.3) > 0.005 or final["compliance_nmm"] >= history[0]["compliance_nmm"]:
        raise ValueError("Volume constraint or compliance descent failed.")


if __name__ == "__main__":
    check_beam()
    check_gradient()
    check_volume()
