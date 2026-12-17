"""Drive the native Metal engine over all 17 rib edits.

Checks that sparse and dense evaluation give byte-identical STLs, that every
surface is closed with consistent winding and three through-openings, and
times both modes. Writes the STLs to out/live/ and a report to
out/live-benchmark.json.
"""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import platform
import struct
import subprocess

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
STEPS = range(17)
REPEATS = 4
TIMINGS = ("metalMS", "meshMS", "encodeMS", "nativeMS")


class Engine:
    def __init__(self):
        self.process = subprocess.Popen(
            [OUT / "live-engine", ROOT / "metal/sdf.metal", OUT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        if self.process.stdout.readline().strip() != b"ready":
            raise RuntimeError("The Metal engine did not start.")

    def edit(self, step, mode):
        self.process.stdin.write(f"{step} {mode}\n".encode())
        self.process.stdin.flush()
        metrics = json.loads(self.process.stdout.readline())
        if "error" in metrics:
            raise RuntimeError(f"Step {step} {mode}: {metrics['error']}")
        data = self.process.stdout.read(metrics["bytes"])
        if len(data) != metrics["bytes"]:
            raise RuntimeError("The Metal engine stopped mid-mesh.")
        return data, metrics

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=10)


def topology(data):
    if len(data) < 84:
        raise ValueError("Incomplete STL header.")
    count = struct.unpack_from("<I", data, 80)[0]
    dtype = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attribute", "<u2")])
    if count == 0 or len(data) != 84 + dtype.itemsize * count:
        raise ValueError("Invalid STL triangle count.")
    record = np.frombuffer(data, dtype=dtype, offset=84)
    xyz = record["vertices"].reshape(-1, 3)
    if not np.isfinite(record["normal"]).all() or not np.isfinite(xyz).all():
        raise ValueError("Non-finite STL normal or vertex.")
    vertices, original_ids = np.unique(xyz, axis=0, return_inverse=True)
    faces = original_ids.reshape(-1, 3)
    directed = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    edges, ids, counts = np.unique(np.sort(directed, axis=1), axis=0, return_inverse=True, return_counts=True)
    if not np.all(counts == 2):
        raise ValueError("The exported surface is not closed.")
    winding = np.bincount(ids, np.where(directed[:, 0] < directed[:, 1], 1, -1))
    if np.any(winding):
        raise ValueError("Inconsistent edge winding.")
    euler = len(vertices) - len(edges) + count
    if euler != -4:
        raise ValueError(f"Expected three through-openings, Euler characteristic was {euler}.")
    return count


def percentiles(samples):
    return {key: {"p50": float(np.percentile([s[key] for s in samples], 50)),
                  "p95": float(np.percentile([s[key] for s in samples], 95))} for key in TIMINGS}


def verify(engine):
    baseline = json.loads((ROOT / "metal/results/live-benchmark.json").read_text())["edits"]
    (OUT / "live").mkdir(exist_ok=True)
    rows = []
    for step in STEPS:
        dense, _ = engine.edit(step, "dense")
        sparse, metrics = engine.edit(step, "sparse")
        if sparse != dense:
            raise ValueError(f"Sparse evaluation diverged from dense Metal at step {step}.")
        if topology(sparse) != metrics["triangles"]:
            raise ValueError(f"Reported triangle count differs from STL at step {step}.")
        expected = baseline[step]
        digest = sha256(sparse).hexdigest()
        if expected["step"] != step or expected["stl_sha256"] != digest:
            raise ValueError(f"STL differs from the recorded CPU mesh at step {step}.")
        for key in ("triangles", "uncertainTiles", "volumeMM3"):
            if metrics[key] != expected[key]:
                raise ValueError(f"Step {step} {key}: {metrics[key]}, expected {expected[key]}.")
        (OUT / f"live/rib-{step}.stl").write_bytes(sparse)
        rows.append(dict(step=step, stl_sha256=digest, **metrics))
    samples = {"dense": [], "sparse": []}
    for repeat in range(REPEATS):
        order = ("dense", "sparse") if repeat % 2 == 0 else ("sparse", "dense")
        for step in STEPS:
            for mode in order:
                samples[mode].append(engine.edit(step, mode)[1])
    return rows, samples


def main():
    with closing(Engine()) as engine:
        rows, samples = verify(engine)
    revision = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout.strip()
    device = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                            capture_output=True, text=True, check=True).stdout.strip()
    report = {
        "device": device, "macos": platform.mac_ver()[0], "revision": revision,
        "engine_sha256": sha256((OUT / "live-engine").read_bytes()).hexdigest(),
        "shader_sha256": sha256((ROOT / "metal/sdf.metal").read_bytes()).hexdigest(),
        "grid": "97^3", "steps": len(rows), "samples_per_mode": len(samples["sparse"]),
        "uncertain_tiles": rows[0]["uncertainTiles"], "total_tiles": rows[0]["totalTiles"],
        "timing_ms": {mode: percentiles(values) for mode, values in samples.items()},
        "edits": rows,
    }
    (OUT / "live-benchmark.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"{len(rows)} byte-identical sparse/dense STLs, all closed with three openings.")
    for mode, timing in report["timing_ms"].items():
        print(mode, {key: value["p50"] for key, value in timing.items()})


if __name__ == "__main__":
    main()
