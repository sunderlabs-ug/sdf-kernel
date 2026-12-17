"""Independent element scatter, transfer, high-contrast and filter checks."""

import unittest

import numpy as np
from scipy.ndimage import convolve

from .check import cantilever
from .domain import Load
from .simp import E_MIN, Filter, Model


class TestVoxelSolver(unittest.TestCase):
    def test_invalid_block_inputs(self):
        model = Model(cantilever(32, 8, 8, 1, solid_all=True))
        model.solver.update(np.ones(len(model.edof)))
        loads = model.loads
        for guess in (np.repeat(loads, 2, axis=1), np.full_like(loads, np.nan)):
            with self.assertRaisesRegex(ValueError, "initial displacement"):
                model.solver.solve(loads, guess)
        with self.assertRaisesRegex(ValueError, "force matrix"):
            model.solver.solve(loads[:, 0])
        for rtol in (0, np.inf, np.nan):
            with self.assertRaisesRegex(ValueError, "tolerance"):
                model.solver.solve(loads, rtol=rtol)

    def test_block_high_contrast(self):
        problem = cantilever(32, 8, 8, 1, solid_all=False, vf=0.5)
        patch = problem.load_cases["tip"][0].region
        problem.load_cases["lateral"] = [Load(patch, force_n=(0, 20, 0))]
        model = Model(problem)
        # A fully supported horizontal web with void voxels above and below.
        z = problem.centers()[model.active][:, 2]
        scale = np.where((abs(z - 4) < 2) | model.solid[model.active], 1.0, E_MIN)
        solution, error, iterations = model.solve(scale)
        self.assertGreater(iterations, 0)
        self.assertLessEqual(error, 1e-8)
        force = np.zeros_like(solution)
        np.add.at(force, model.edof, scale[:, None, None] * (model.ke @ solution[model.edof]))
        residual = np.linalg.norm((force - model.loads)[model.free], axis=0)
        self.assertLessEqual(max(residual / np.linalg.norm(model.loads, axis=0)), 1.01e-8)
        self.assertTrue(np.all(solution[~np.repeat(model.grid.free_nodes, 3)] == 0))

    def test_galerkin(self):
        model = Model(cantilever(35, 7, 9, 1, solid_all=True))
        rng = np.random.default_rng(7)
        model.solver.update(rng.uniform(0.1, 1.0, len(model.edof)))
        level = model.solver.level
        self.assertIsNotNone(level.child)
        while level.child:
            child = level.child
            x = rng.standard_normal((child.size, 2))
            x[child.fixed] = 0
            fine = (level.p @ x.reshape(-1, 6)).reshape(-1, 2)
            self.assertTrue(np.all(fine[level.fixed] == 0))
            restricted = (level.p.T @ level.action(fine).reshape(-1, 6)).reshape(-1, 2)
            np.testing.assert_allclose(child.action(x)[child.free], restricted[child.free],
                                       rtol=1e-11, atol=1e-8)
            level = child

    def test_filter_adjoint(self):
        rng = np.random.default_rng(4)
        active = rng.random((7, 9, 13)) > 0.3
        x, g = rng.random((2, *active.shape))
        filt = Filter(active, 2.2)
        kernel = np.maximum(2.2 - np.linalg.norm(np.indices((5, 5, 5)) - 2, axis=0), 0)
        expected = convolve(x * active, kernel, mode="constant")
        norm = convolve(active.astype(float), kernel, mode="constant")
        np.testing.assert_allclose(filt.forward(x)[active], expected[active] / norm[active])
        self.assertAlmostEqual(np.vdot(filt.forward(x), g), np.vdot(x, filt.backward(g)))


if __name__ == "__main__":
    unittest.main()
