"""Render the four topology-optimisation demos as a 2x2 gallery.

Run from the repository root after `python -m topopt.run PROBLEM` and
`node topopt/export_stl.mjs PROBLEM` for every demo:

    uv run --no-project --with matplotlib==3.10.3 --with numpy==2.4.3 \
        python docs/figures/gallery.py

Teal faces lie on the passive solids the user specifies (bolt pads, bearing
seats, contact pads, seat and backrest panels); grey faces are optimised.
"""

import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "study"))
sys.path.insert(0, str(ROOT))
from geometry import read_stl  # noqa: E402
from render import THEMES, draw_mesh, save  # noqa: E402
from topopt.problems import PROBLEMS  # noqa: E402

OUT = ROOT / "out/topopt"
IMAGES = ROOT / "docs/images"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})

# name: (azimuth, elevation) of the viewer in degrees, z up.
VIEWS = {
    "motor-bracket": (-130, 24),
    "gripper-finger": (-70, 16),
    "arm-link": (-112, 38),
    "chair": (-38, 18),
}
MATERIAL = {"aluminium 6061-T6": "Al 6061-T6", "PA12 (EOS PA 2200 nominal)": "PA12 (SLS)",
            "plywood-like isotropic (simplification)": "plywood, isotropic model"}


def view(azimuth, elevation):
    a, e = np.radians(azimuth), np.radians(elevation)
    toward = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])
    right = np.cross([0.0, 0.0, 1.0], toward)
    right /= np.linalg.norm(right)
    return np.stack([right, np.cross(toward, right), toward])


def facts(report):
    material = report["material"]["name"]
    material = MATERIAL[material]
    check = report["verification"]
    cases = len(report["load_cases"])
    grams = check["mass_g"]
    mass = f"{grams / 1000:.1f} kg" if grams >= 1000 else f"{grams:.0f} g"
    return (f"{material}  ·  {mass}  ·  "
            f"{100 * check['binary_volume_fraction']:.0f}% of design space  ·  "
            f"{cases} load cases")


def panel(ax, name, theme):
    colors = THEMES[theme]
    report = json.loads((OUT / f"{name}.json").read_text())
    vertices, faces, _ = read_stl((OUT / f"{name}.stl").read_bytes())
    problem = PROBLEMS[name]()
    centroids = vertices[faces].mean(axis=1)
    accent = problem.solid(centroids) <= 0.6 * problem.voxel_mm
    lo, hi = draw_mesh(ax, vertices, faces, view(*VIEWS[name]), theme, accent=accent)
    ax.collections[-1].set_antialiased(False)  # antialiased seams let hidden faces show through
    centre, half = (lo + hi) / 2, (hi - lo).max() / 2 * 1.06
    ax.set_xlim(centre[0] - half, centre[0] + half)
    ax.set_ylim(centre[1] - half, centre[1] + half)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(report["title"], color=colors["ink"], fontsize=11, weight="bold", loc="left", pad=16)
    ax.text(0, 1.015, facts(report), transform=ax.transAxes, color=colors["muted"], fontsize=8.2)


def gallery(theme):
    fig, axes = plt.subplots(2, 2, figsize=(10, 9.4), gridspec_kw={"hspace": 0.22, "wspace": 0.08})
    for ax, name in zip(axes.ravel(), PROBLEMS):
        panel(ax, name, theme)
    save(fig, IMAGES / f"gallery-{theme}.png", theme)
    plt.close(fig)


if __name__ == "__main__":
    for theme in THEMES:
        gallery(theme)
