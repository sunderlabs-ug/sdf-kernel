"""Shaded orthographic mesh rendering and theme colours for the README figures."""

import numpy as np
from matplotlib.collections import PolyCollection

THEMES = {
    "light": {"ink": "#0a0a0a", "muted": "#737373", "rule": "#e5e5e5", "sim": "#0e7c90",
              "material": np.array([0.80, 0.80, 0.82]), "faint": "#f0f0f0"},
    "dark": {"ink": "#fafafa", "muted": "#a1a1aa", "rule": "#27272a", "sim": "#67d4e8",
             "material": np.array([0.70, 0.70, 0.74]), "faint": "#1f1f23"},
}


def rotation(tilt_deg, turn_deg=0.0):
    """Tilt about X (towards the viewer), then turn about the view axis."""
    t, r = np.radians(tilt_deg), np.radians(turn_deg)
    tilt = np.array([[1, 0, 0], [0, np.cos(t), -np.sin(t)], [0, np.sin(t), np.cos(t)]])
    turn = np.array([[np.cos(r), -np.sin(r), 0], [np.sin(r), np.cos(r), 0], [0, 0, 1]])
    return turn @ tilt


def draw_mesh(ax, vertices, faces, rot, theme, offset=(0.0, 0.0), accent=None):
    """Painter's-algorithm render; `accent` is an optional per-face boolean mask."""
    tri = vertices[faces] @ rot.T
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-30
    front = normal[:, 2] > 0
    light = np.array([-0.35, 0.45, 0.82])
    light /= np.linalg.norm(light)
    shade = 0.38 + 0.62 * np.clip(normal @ light, 0, 1)
    base = np.broadcast_to(THEMES[theme]["material"], (len(tri), 3)).copy()
    if accent is not None:
        base[accent] = np.array([int(THEMES[theme]["sim"][i:i + 2], 16) / 255 for i in (1, 3, 5)])
    colors = np.clip(base * shade[:, None], 0, 1)
    order = np.argsort(tri[:, :, 2].mean(axis=1))
    order = order[front[order]]
    polygons = tri[order][:, :, :2] + np.asarray(offset)
    ax.add_collection(PolyCollection(polygons, facecolors=colors[order], edgecolors=colors[order],
                                     linewidths=0.15, antialiased=True))
    return polygons.reshape(-1, 2).min(axis=0), polygons.reshape(-1, 2).max(axis=0)


def save(fig, path, theme):
    fig.savefig(path, dpi=200, transparent=True, bbox_inches="tight", pad_inches=0.08)
    print("wrote", path, theme)
