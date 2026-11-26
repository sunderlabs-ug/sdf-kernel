"""Record matched benchmark results and publish the exact tested solids."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "out/structures"
OUTPUT = ROOT / "study/results/structure-transfer"
PITCHES = (1.0, 0.5, 0.4)
TARGET = 0.995


def load(kind, label, pitch):
    path = INPUT / f"{kind}-{label}-{pitch:g}mm.json"
    report = json.loads(path.read_text())
    if report["residual"] > 1e-5 or report["reaction_balance_error_n"] > 1e-5:
        raise ValueError(f"{path.name} failed equilibrium checks.")
    asset = INPUT / f"{kind}-{label}.stl"
    if report["stl_sha256"] != sha256(asset.read_bytes()).hexdigest():
        raise ValueError(f"{path.name} has a different STL hash.")
    return report


def compare(kind, label):
    meshes = []
    for pitch in PITCHES:
        original = load(kind, "source", pitch)
        edited = load(kind, label, pitch)
        if original["fixture_sha256"] != edited["fixture_sha256"]:
            raise ValueError(f"{kind} uses different fixtures at {pitch:g} mm.")
        retained = edited["stiffness_n_per_mm"] / original["stiffness_n_per_mm"]
        meshes.append(dict(pitch_mm=pitch, stiffness_retained=retained, original=original, edited=edited))
    fraction = 1 - edited["solid_volume_mm3"] / original["solid_volume_mm3"]
    return dict(
        original_stl=f"{kind}-source.stl", edited_stl=f"{kind}-{label}.stl",
        mass_fraction_saved=fraction,
        passes_all_meshes=min(row["stiffness_retained"] for row in meshes) >= TARGET,
        meshes=meshes,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bracket")
    parser.add_argument("bridge")
    args = parser.parse_args()
    examples = {kind: compare(kind, label) for kind, label in vars(args).items()}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for result in examples.values():
        for key in ("original_stl", "edited_stl"):
            name = result[key]
            shutil.copyfile(INPUT/name, OUTPUT/name)
    report = dict(target_retained=TARGET, examples=examples)
    (OUTPUT/"results.json").write_text(json.dumps(report, indent=2) + "\n")
    for name, result in examples.items():
        values = ", ".join(f"{row['stiffness_retained']:.3%}" for row in result["meshes"])
        print(f"{name}: {result['mass_fraction_saved']:.3%} lighter, {values}")
