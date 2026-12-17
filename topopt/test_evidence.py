"""Revision and round-trip checks using the real small cantilever solve."""

from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from . import run
from .check import cantilever
from .domain import Resolved, box
from .evidence import EvidenceError, canonical, definition, digest, estimate_bytes, inspect_run


def beam():
    return cantilever(12, 4, 4, 1, solid_all=False, vf=0.8)


class TestEvidence(unittest.TestCase):
    def test_definition(self):
        problem = beam()
        grid = Resolved(problem)
        settings = run.settings(3)
        reference = canonical(definition(grid, settings))
        self.assertEqual(reference, canonical(definition(Resolved(beam()), dict(reversed(list(settings.items()))))))
        self.assertNotEqual(reference, canonical(definition(grid, run.settings(4))))
        self.assertGreater(estimate_bytes(problem), grid.loads.nbytes)
        for change in (dict(material=replace(problem.material, poisson=0.25)),
                       dict(fixed=box((-1, -1, -1), (1, 5, 5))),
                       dict(void=box((5, 1, 1), (7, 2, 2))),
                       dict(filter_voxels=2.1), dict(volume_fraction=0.4)):
            with self.subTest(change=change):
                self.assertNotEqual(reference, canonical(definition(Resolved(replace(problem, **change)), settings)))
        grid.loads *= 2
        self.assertNotEqual(reference, canonical(definition(grid, settings)))

    def setUp(self):
        original = run.OUT
        original.mkdir(parents=True, exist_ok=True)
        temp = TemporaryDirectory(dir=original)
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr, run, "OUT", original)
        run.OUT = Path(temp.name)
        run.PROBLEMS["cantilever"] = beam
        self.addCleanup(run.PROBLEMS.pop, "cantilever")

    def solve(self):
        with redirect_stdout(io.StringIO()):
            run.run("cantilever", 2)
        return run.OUT / "cantilever.json"

    def test_roundtrip(self):
        path = self.solve()
        report = inspect_run(path)
        rho = np.load(path.with_suffix(".npy"))
        with np.load(path.with_suffix(".npz")) as saved:
            self.assertEqual(str(saved["revision"]), report["revision"])
            np.testing.assert_array_equal(saved["binary"], rho >= 0.5)
        field = run.OUT / "cantilever-field.f32"
        header = field.with_suffix(".json")
        self.assertEqual(json.loads(header.read_text())["revision"], report["revision"])
        field.unlink()
        header.unlink()
        run.export_saved("cantilever")
        self.assertEqual(digest(field), report["artifacts"]["-field.f32"])
        self.assertEqual(digest(header), report["artifacts"]["-field.json"])

    def test_stale_export_does_not_overwrite(self):
        self.solve()
        field = run.OUT / "cantilever-field.f32"
        original = digest(field)
        run.PROBLEMS["cantilever"] = lambda: replace(beam(), volume_fraction=0.45)
        with self.assertRaises(EvidenceError) as context:
            run.export_saved("cantilever")
        self.assertEqual(context.exception.details["error"], "stale_revision")
        self.assertEqual(digest(field), original)

    def test_damaged_run(self):
        path = self.solve()
        for suffix in (".npy", ".npz", "-field.json", "-field.f32"):
            asset = path.with_name(path.stem + suffix)
            original = asset.read_bytes()
            asset.write_bytes(original[:-1])
            with self.assertRaisesRegex(EvidenceError, "artifact_mismatch"):
                inspect_run(path)
            asset.write_bytes(original)
        report = json.loads(path.read_text())
        report["definition"]["solver"]["max_iter"] += 1
        path.write_text(json.dumps(report))
        with self.assertRaisesRegex(EvidenceError, "invalid_revision"):
            inspect_run(path)

    def test_orphaned_mesh(self):
        path = self.solve()
        path.with_suffix(".stl").touch()
        with self.assertRaisesRegex(EvidenceError, "stl_mismatch"):
            inspect_run(path)
