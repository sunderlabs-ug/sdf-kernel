"""Optimise one demo and verify the thresholded design.

Usage (repository root): python -m topopt.run PROBLEM [--max-iter N]
Writes out/topopt/PROBLEM.{npy,npz,json} and PROBLEM-field.{f32,json} for
topopt/export_stl.mjs. --field-only rewrites the field from a finished run.
"""

import argparse
import json
import resource
import sys
import time
from pathlib import Path

import numpy as np
from scipy import ndimage

from topopt.domain import Resolved
from topopt.evidence import EvidenceError, canonical, definition, digest, estimate_bytes, read_saved
from topopt.problems import PROBLEMS
from topopt.simp import E_MIN, evaluate, optimize

OUT = Path(__file__).resolve().parents[1] / "out/topopt"


def peak_rss_gb():
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / 2**30 if sys.platform == "darwin" else rss / 2**20


def export_field(problem, rho, active, beta, revision):
    """Voxel-centre field, positive inside: the filtered density minus one half.

    Inverting the tanh projection (eta = 0.5) recovers the smooth filtered field,
    whose zero level is exactly the rho = 0.5 threshold used for verification.
    The passive solid and void SDFs then sharpen bolt holes and pads.
    """
    scaled = np.clip((2 * rho.astype(float) - 1) * np.tanh(beta / 2), -1 + 1e-12, 1 - 1e-12)
    field = np.where(active, np.arctanh(scaled) / beta, -0.5)  # the filter leaks past the domain
    field = np.pad(field, 1, constant_values=-0.5)
    h = problem.voxel_mm
    origin = np.asarray(problem.origin, float) - 0.5 * h
    idx = np.stack(np.meshgrid(*[np.arange(n) for n in field.shape], indexing="ij"), axis=-1)
    points = origin + idx * h
    slope = 1.0 / h  # +-0.5 at voxel centres half a voxel from the surface
    field = np.maximum(field, -slope * problem.solid(points))
    field = np.minimum(field, slope * problem.void(points))
    inner = tuple(slice(1, -1) for _ in field.shape)
    field = np.pad(np.clip(field[inner], -0.5, 0.5), 1, constant_values=-0.5)  # ends at the grid faces
    field.astype("<f4").ravel(order="F").tofile(OUT / f"{problem.name}-field.f32")
    header = {"revision": revision, "field_sha256": digest(OUT / f"{problem.name}-field.f32"),
              "shape": list(field.shape), "origin": origin.tolist(), "voxel_mm": h,
              "order": "x fastest", "title": f"sdf-kernel topopt: {problem.title}"}
    (OUT / f"{problem.name}-field.json").write_text(json.dumps(header, indent=2) + "\n")


def settings(max_iter):
    return dict(max_iter=max_iter, beta_every=20, beta_max=16, move=0.2, penal=3.0, rtol=1e-8)


def export_saved(name, max_iter=None):
    report, rho = read_saved(OUT / f"{name}.json")
    problem = PROBLEMS[name]()
    try:
        grid = Resolved(problem)
    except ValueError as error:
        raise EvidenceError("stale_revision", problem=name, reason=str(error)) from error
    iterations = report["definition"]["solver"]["max_iter"] if max_iter is None else max_iter
    current = canonical(definition(grid, settings(iterations)))
    if current != report["revision"]:
        raise EvidenceError("stale_revision", saved=report["revision"], current=current, problem=name)
    export_field(problem, rho, grid.active, report["final_beta"], current)


def enclosed_void_voxels(binary):
    """Void voxels with no path to the outside: trapped powder or resin."""
    labels, _ = ndimage.label(~np.pad(binary, 1))
    return int(np.count_nonzero(labels != labels[0, 0, 0]) - np.count_nonzero(np.pad(binary, 1)))


def run(name, max_iter):
    problem = PROBLEMS[name]()
    OUT.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    estimate = estimate_bytes(problem)
    print(f"Estimated solver memory {estimate / 2**20:.1f} MiB before allocation.", flush=True)
    config = settings(max_iter)
    model, filt, x, beta, history = optimize(problem, **config)
    identity = definition(model.grid, config)
    revision = canonical(identity)
    compliance, _, rho, u, residual, _ = evaluate(model, filt, x, beta, rtol=1e-8)
    optimised_seconds = time.perf_counter() - start

    binary = np.zeros(problem.shape, bool)
    binary[model.active] = rho[model.active] >= 0.5
    binary |= model.solid
    scale = np.where(binary[model.active], 1.0, E_MIN)
    u_bin, residual_bin, _ = model.solve(scale, u, rtol=1e-8)
    per_case = model.loads.T @ u_bin
    verified = float(np.trace(per_case))
    h = problem.voxel_mm
    mass_g = float(binary.sum() * h**3 * problem.material.density_g_cm3 * 1e-3)
    design_mm3 = float(model.design.sum() * h**3)

    np.save(OUT / f"{name}.npy", rho, allow_pickle=False)
    np.savez_compressed(OUT / f"{name}.npz", revision=revision, beta=beta, rho=rho.astype(np.float32), binary=binary,
                        active=model.active, solid=model.solid, origin=problem.origin, voxel_mm=h)
    export_field(problem, rho, model.active, beta, revision)
    report = {
        "revision": revision, "definition": identity, "estimated_bytes": estimate,
        "artifacts": {ext: digest(OUT / f"{name}{ext}") for ext in (".npy", ".npz", "-field.json", "-field.f32")},
        "problem": name, "title": problem.title, "material": vars(problem.material),
        "voxel_mm": h, "grid": list(problem.shape), "design_voxels": int(model.design.sum()),
        "passive_solid_voxels": int(model.solid.sum()), "dofs": model.ndof,
        "load_cases": model.case_names, "volume_fraction_target": problem.volume_fraction,
        "iterations": len(history), "final_beta": beta, "seconds": optimised_seconds,
        "peak_rss_gb": peak_rss_gb(),
        "final": {"compliance_nmm": compliance, "residual": residual,
                  "volume_fraction": float(rho[model.design].mean()),
                  "grey": float(np.mean(4 * rho[model.design] * (1 - rho[model.design])))},
        "verification": {
            "binary_compliance_nmm": verified,
            "binary_compliance_by_case_nmm": dict(zip(model.case_names, np.diag(per_case).tolist())),
            "gap_to_optimised": verified / compliance - 1,
            "binary_volume_fraction": float(binary[model.design].mean()),
            "residual": residual_bin,
            "enclosed_void_voxels": enclosed_void_voxels(binary),
            "mass_g": mass_g,
            "design_domain_mass_g": design_mm3 * problem.material.density_g_cm3 * 1e-3,
        },
        "notes": problem.notes,
        "history": history,
    }
    (OUT / f"{name}.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k not in ("history", "definition")}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("problem", choices=PROBLEMS)
    parser.add_argument("--max-iter", type=int)
    parser.add_argument("--field-only", action="store_true", help="re-export the mesh field of a finished run")
    args = parser.parse_args()
    if args.max_iter is not None and args.max_iter < 1:
        parser.error("--max-iter must be positive")
    try:
        if args.field_only:
            export_saved(args.problem, args.max_iter)
        else:
            run(args.problem, args.max_iter or 100)
    except EvidenceError as error:
        sys.exit(str(error))
