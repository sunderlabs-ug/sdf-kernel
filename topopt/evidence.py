"""Content-addressed problem definitions and inspectable run artifacts."""

from hashlib import sha256
from importlib.metadata import version
import json
from itertools import product
from math import prod
from pathlib import Path
import platform

import numpy as np

from .gmg import COARSE_DOFS
from .simp import E_MIN, MOVES


class EvidenceError(ValueError):
    def __init__(self, code, **details):
        self.details = {"error": code, **details}
        super().__init__(json.dumps(self.details, sort_keys=True))


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def array_hash(value, dtype):
    data = np.ascontiguousarray(value, dtype)
    return {"shape": list(data.shape), "dtype": data.dtype.str, "sha256": sha256(data).hexdigest()}


def estimate_bytes(problem):
    """Planning estimate for a full envelope before allocating even the masks."""
    cells = prod(problem.shape)
    nodes = prod(n + 1 for n in problem.shape)
    radius = int(np.ceil(problem.filter_voxels))
    neighbors = sum(i*i + j*j + k*k < problem.filter_voxels**2
                    for i, j, k in product(range(-radius, radius + 1), repeat=3))
    vectors = nodes * 3 * 8 * (11 * len(problem.load_cases) + 3)
    return int(vectors + cells * (256 + 36 * neighbors + 24**2 * 8 / 7) + 8 * COARSE_DOFS**2)


def definition(grid, settings):
    problem = grid.problem
    folder = Path(__file__).parent
    sources = ("domain.py", "problems.py", "run.py", "simp.py", "gmg.py", "voxel.py",
               "voxel.cpp", "evidence.py", "export_stl.mjs", "contour.mjs",
               "../study/lib/stl.js", "../study/lib/surface.js",
               "../package-lock.json")
    points = problem.centers()
    return {
        "schema": 1, "problem": problem.name, "title": problem.title, "material": vars(problem.material).copy(),
        "shape": list(problem.shape), "origin": list(problem.origin), "voxel_mm": problem.voxel_mm,
        "volume_fraction": problem.volume_fraction, "filter_voxels": problem.filter_voxels,
        "extrude_axis": problem.extrude_axis,
        "masks": {key: array_hash(getattr(grid, key), "?") for key in ("active", "solid", "design")},
        "field_sdf": {key: array_hash(getattr(problem, key)(points), "<f8") for key in ("solid", "void")},
        "fixed": array_hash(~grid.free_nodes, "?"), "case_names": grid.case_names,
        "loads": array_hash(grid.loads, "<f8"), "solver": settings,
        "constants": {"void": E_MIN, "moves": {str(k): v for k, v in MOVES.items()}, "coarse": COARSE_DOFS},
        "sources": {name: digest(folder / name) for name in sources},
        "versions": {"python": platform.python_version(), **{p: version(p) for p in ("scipy", "numpy", "scikit-fem")}},
    }


def read_saved(path):
    """Validate the immutable inputs to field export, even if the field was deleted."""
    path = Path(path)
    report = json.loads(path.read_text())
    if not all(k in report for k in ("definition", "revision", "artifacts")):
        raise EvidenceError("missing_revision", path=str(path))
    revision = report["revision"]
    if canonical(report["definition"]) != revision or report["problem"] != report["definition"]["problem"]:
        raise EvidenceError("invalid_revision", path=str(path))
    base = path.with_suffix("")
    for suffix in (".npy", ".npz"):
        asset = base.with_suffix(suffix)
        if not asset.is_file() or digest(asset) != report["artifacts"].get(suffix):
            raise EvidenceError("artifact_mismatch", path=str(asset), revision=revision)
    with np.load(base.with_suffix(".npz"), allow_pickle=False) as saved:
        density = np.load(base.with_suffix(".npy"), allow_pickle=False)
        if (str(saved["revision"]) != revision or float(saved["beta"]) != report["final_beta"]
                or not np.array_equal(saved["binary"], saved["active"] & (density >= 0.5))):
            raise EvidenceError("geometry_mismatch", revision=revision)
    return report, density


def inspect_run(path):
    """Verify a JSON report and its exported evidence without constructing a solver."""
    path = Path(path)
    report, _ = read_saved(path)
    for suffix in ("-field.json", "-field.f32"):
        asset = path.with_name(path.stem + suffix)
        if not asset.is_file() or digest(asset) != report["artifacts"].get(suffix):
            raise EvidenceError("artifact_mismatch", path=str(asset), revision=report["revision"])
    header = json.loads(path.with_name(path.stem + "-field.json").read_text())
    if header.get("revision") != report["revision"] or header.get("field_sha256") != report["artifacts"]["-field.f32"]:
        raise EvidenceError("field_mismatch", revision=report["revision"])
    metadata = path.with_name(path.stem + "-stl.json")
    mesh = path.with_suffix(".stl")
    if mesh.exists() != metadata.exists():
        raise EvidenceError("stl_mismatch", revision=report["revision"])
    if metadata.exists():
        stl = json.loads(metadata.read_text())
        if (stl.get("revision") != report["revision"] or stl.get("field_sha256") != header["field_sha256"]
                or stl.get("stl_sha256") != digest(mesh)):
            raise EvidenceError("stl_mismatch", revision=report["revision"])
        report["stl"] = stl
    return report
