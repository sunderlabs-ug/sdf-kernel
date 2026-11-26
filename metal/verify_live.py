"""Check every browser-accessible sparse edit against dense Metal and STL topology."""
from hashlib import sha256
import json
from pathlib import Path
import struct
from urllib.request import urlopen

import numpy as np

BASE = "http://127.0.0.1:5192"
OUTPUT = Path(__file__).resolve().parents[1] / "out/live-parity.json"


def fetch(step, mode):
    with urlopen(f"{BASE}/api/live/edit?step={step}&mode={mode}", timeout=20) as response:
        return response.read(), json.loads(response.headers["X-Metal-Metrics"])


def topology(data):
    count = struct.unpack_from("<I", data, 80)[0]
    dtype = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attribute", "<u2")])
    assert len(data) == 84 + dtype.itemsize * count
    record = np.frombuffer(data, dtype=dtype, offset=84)
    assert np.isfinite(record["normal"]).all()
    xyz = record["vertices"].reshape(-1, 3)
    vertices, original_ids = np.unique(xyz, axis=0, return_inverse=True)
    faces = original_ids.reshape(-1, 3)
    directed = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    edges, ids, counts = np.unique(np.sort(directed, axis=1), axis=0, return_inverse=True, return_counts=True)
    assert np.all(counts == 2), "The exported surface is not closed."
    winding = np.bincount(ids, np.where(directed[:, 0] < directed[:, 1], 1, -1))
    assert (winding == 0).all(), "Inconsistent edge winding."
    euler = len(vertices) - len(edges) + count
    assert euler == -4, f"Expected three through-openings, Euler characteristic was {euler}."
    return count


def main():
    rows = []
    for step in range(17):
        dense, _ = fetch(step, "dense")
        sparse, metrics = fetch(step, "sparse")
        assert sparse == dense, f"Preview diverged from dense Metal at step {step}."
        assert topology(sparse) == metrics["triangles"]
        rows.append(dict(step=step, stl_sha256=sha256(sparse).hexdigest(), **metrics))
    OUTPUT.write_text(json.dumps(rows, indent=2) + "\n")
    print(f"{len(rows)} byte-identical sparse/dense STLs, all closed with three openings.")


if __name__ == "__main__":
    main()
