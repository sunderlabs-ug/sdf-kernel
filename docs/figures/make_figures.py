"""Render the README figures from study and Metal outputs.

Run from the repository root after study/run.sh, the topology and open-span
exports and metal/run_live.sh:

    uv run --no-project --with matplotlib==3.10.3 --with numpy==2.4.3 \
        python docs/figures/make_figures.py
"""

import struct
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "study"))
from geometry import DENSITY, read_geometry  # noqa: E402
from render import THEMES, draw_mesh, rotation, save  # noqa: E402

OUT = ROOT / "docs/images"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})

DESIGNS = (
    ("source", "Source lower leg (ODRI Solo, BSD-3)"),
    ("candidate", "8.5 mm bore"),
    ("topology-trimmed", "Gait-driven openings, trimmed"),
    ("topology-open-span-0", "Open span, inside the envelope"),
    ("topology-open-span-organic-45", "Curved-rib span, grows beyond the envelope"),
)


def designs(theme):
    colors = THEMES[theme]
    rot = rotation(-38)
    source_mass = DENSITY * read_geometry("source")[2] * 1e-6
    fig, ax = plt.subplots(figsize=(7.2, 6.4))
    for row, (name, label) in enumerate(DESIGNS):
        vertices, faces, volume = read_geometry(name)
        offset = (0.0, -row * 38.0)
        draw_mesh(ax, vertices, faces, rot, theme, offset)
        saved = source_mass - DENSITY * volume * 1e-6
        mass = f"{DENSITY * volume * 1e-6:.2f} g" + ("" if name == "source" else f"  (−{saved:.2f} g)")
        ax.text(-14, offset[1] + 17, label, color=colors["ink"], fontsize=9.5, weight="bold")
        ax.text(176, offset[1] + 17, mass, color=colors["muted"], fontsize=9, ha="right")
    ax.set_xlim(-16, 178)
    ax.set_ylim(-4 * 38 - 18, 24)
    ax.set_aspect("equal")
    ax.axis("off")
    save(fig, OUT / f"designs-{theme}.png", theme)
    plt.close(fig)


def read_program(path):
    lines = path.read_text().split("\n")
    as_float = lambda word: struct.unpack("<d", int(word).to_bytes(8, "little"))[0]
    grid = [as_float(w) for w in lines[0].split()[1:]]
    ops = [(parts[0], [as_float(w) for w in parts[1:]]) for parts in (l.split() for l in lines[2:]) if parts]
    return grid, ops


def evaluate(ops, points):
    stack = []
    for code, args in ops:
        if code == "S":
            stack.append(np.linalg.norm(points - np.array(args[:3]), axis=-1) - args[3])
        elif code == "P":
            stack.append(points @ np.array(args[:3]) - args[3])
        elif code == "O":
            stack.append(stack.pop() - args[0])
        else:
            b, a = stack.pop(), stack.pop()
            stack.append({"U": np.minimum(a, b), "I": np.maximum(a, b), "D": np.maximum(a, -b)}[code])
    return stack[0]


def tiles(theme):
    colors = THEMES[theme]
    (n, ox, oy, oz, s, half), ops = read_program(ROOT / "out/rib-12.prog")
    n, half = int(n), int(half)
    count = (n - 1) // (2 * half)
    centers = (np.arange(count) * 2 * half + half) * s + ox
    cx, cy, cz = np.meshgrid(centers, centers, centers, indexing="ij")
    values = evaluate(ops, np.stack([cx, cy, cz], axis=-1))
    threshold = half * s * np.sqrt(3) + 1.8e-7  # proved float32 error bound, see metal/MARGIN.md
    uncertain = np.abs(values) <= threshold
    xs = np.linspace(ox, ox + (n - 1) * s, 700)
    px, py = np.meshgrid(xs, xs, indexing="ij")
    zs = np.linspace(-0.2, 0.2, 33)
    solid = np.min([evaluate(ops, np.stack([px, py, np.full_like(px, z)], axis=-1)) for z in zs], axis=0)
    fig, ax = plt.subplots(figsize=(5.4, 5.6))
    edge = 2 * half * s
    for i, j in zip(*np.nonzero(uncertain.any(axis=2))):
        ax.add_patch(plt.Rectangle((centers[i] - edge / 2, centers[j] - edge / 2), edge, edge,
                                   facecolor=colors["sim"], alpha=0.28, edgecolor=colors["sim"], lw=0.8))
    ax.contourf(px, py, solid, levels=[-10, 0], colors=[colors["muted"]], alpha=0.75)
    ax.contour(px, py, solid, levels=[0], colors=[colors["ink"]], linewidths=0.7)
    for c in np.append(centers - edge / 2, centers[-1] + edge / 2):
        ax.axvline(c, color=colors["rule"], lw=0.5, zorder=0)
        ax.axhline(c, color=colors["rule"], lw=0.5, zorder=0)
    ax.set_xlim(-1.5, 1.5)
    ax.set_ylim(-1.5, 1.5)
    ax.set_aspect("equal")
    ax.axis("off")
    total, kept = uncertain.size, int(uncertain.sum())
    ax.set_title(f"{kept} of {total:,} tiles ({100 * kept / total:.1f}%) straddle the surface.\n"
                 "Top view, two tiles deep per column. Metal evaluates only these;\nthe Lean proof and interval checker show the rest are empty.", color=colors["ink"],
                 fontsize=9.5, loc="left")
    save(fig, OUT / f"tiles-{theme}.png", theme)
    plt.close(fig)


TRADEOFF = (  # name, label, inside envelope, label offset (points), alignment
    ("candidate", "8.5 mm bore", True, (8, 6), "left"),
    ("topology-matched", "Mass-matched opening", True, (8, -12), "left"),
    ("topology-trimmed", "Trimmed openings", True, (4, -26), "left"),
    ("topology-volumetric", "Enclosed cavities", True, (-12, -46), "left"),
    ("topology-open-span-0", "Open span", True, (-8, 6), "right"),
    ("topology-open-span-organic-0", "Organic open span", False, (-8, 6), "right"),
    ("topology-open-span-organic-45", "Curved-rib span", False, (8, -3), "left"),
)


def tradeoff(theme, pitch=0.5):
    import json
    colors = THEMES[theme]
    data = lambda name: json.loads((ROOT / f"out/gait-fea/compare-{name}-{pitch:g}.json").read_text())
    source = data("source")
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    ax.add_patch(plt.Rectangle((3, -0.75), 4, 1.75, color=colors["faint"], zorder=0, lw=0))
    for name, label, inside, shift, align in TRADEOFF:
        design = data(name)
        saved = 100 * (1 - design["mass_g"] / source["mass_g"])
        work = 100 * (design["mean_work_nmm"]["plan"] / source["mean_work_nmm"]["plan"] - 1)
        ax.scatter(saved, work, s=46, zorder=3, linewidths=1.6, edgecolors=colors["sim"],
                   facecolors=colors["sim"] if inside else "none")
        ax.annotate(label, (saved, work), xytext=shift, textcoords="offset points", ha=align,
                    color=colors["ink"], fontsize=8.5,
                    arrowprops={"arrowstyle": "-", "color": colors["muted"], "lw": 0.5}
                    if abs(shift[1]) > 10 else None)
    ax.set_xlabel("Mass saved (%)", color=colors["muted"])
    ax.set_ylabel("Compliance change under planned loads (%)", color=colors["muted"])
    ax.text(3.1, -0.66, "pass: filled, ≥3% saved, ≤1% compliance", color=colors["muted"], fontsize=8)
    ax.set_xlim(0, 6.6)
    ax.set_ylim(-0.75, 2.0)
    ax.set_title(f"Filled: inside the original envelope.  Voxel FEA at {pitch:g} mm.",
                 color=colors["ink"], fontsize=9, loc="left")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(colors["rule"])
    ax.tick_params(colors=colors["muted"])
    ax.grid(axis="y", color=colors["rule"], lw=0.5)
    ax.set_axisbelow(True)
    save(fig, OUT / f"tradeoff-{theme}.png", theme)
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        designs(theme)
        tiles(theme)
        tradeoff(theme)
