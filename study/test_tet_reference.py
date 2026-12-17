"""Geometry provenance and convergence checks for tetrahedral reports."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import tet_reference as tet


class TestTetReference(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, tet, "ROOT", tet.ROOT)
        tet.ROOT = Path(tmp.name)

    def test_stale_level(self):
        source = tet.ROOT / "source.json"
        source.write_text("{}")
        path = tet.ROOT / "tet-source-1.json"
        record = dict(variant="source", geometry_sha256=tet.geometry_hash("source"), size_mm=1)
        path.write_text(json.dumps(record))
        self.assertEqual(tet.checked_levels("source"), [record])
        path.write_text(json.dumps(dict(record, size_mm=2)))
        with self.assertRaisesRegex(ValueError, "size mismatch"):
            tet.checked_levels("source")
        source.write_text('{"volume": 1}')
        with self.assertRaisesRegex(ValueError, "Stale geometry"):
            tet.checked_levels("source")

    def test_span_record(self):
        name = "topology-open-span-0"
        mesh = tet.ROOT / tet.VARIANTS[name]
        mesh.write_bytes(b"test span")
        digest = sha256(mesh.read_bytes()).hexdigest()
        record = dict(checkedStlSha256=digest, newOpenings=6, minimumRailMm=1.48)
        path = tet.ROOT / f"{name}.json"
        path.write_text(json.dumps(record))
        self.assertEqual(tet.geometry_hash(name), digest)
        for change in (dict(newOpenings=5), dict(minimumRailMm=0.8), dict(checkedStlSha256="")):
            path.write_text(json.dumps({**record, **change}))
            with self.assertRaisesRegex(ValueError, "Unverified"):
                tet.geometry_hash(name)

    def test_nonconvergent_sequence(self):
        for values in ([1, 2, 3], [1, 2, 4], [2, 1, 1.5]):
            self.assertEqual(tet.richardson([4, 2, 1], values), (None, None))
        self.assertEqual(tet.richardson([4, 2, 1], [1, 2, 2.5]), (1.0, 3.0))
