from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from pinn_common import PINN, require_file


def main() -> None:
    scenario_base = require_file(PINN / "scenarios_houston_2021")
    all_data = []
    for scenario_dir in sorted(Path(scenario_base).iterdir()):
        if scenario_dir.is_dir():
            for npz_file in sorted(scenario_dir.glob("*.npz")):
                arr = np.load(npz_file)["data"]
                if arr.size == 0:
                    print(f"STOP: empty npz file: {npz_file}")
                    sys.exit(1)
                all_data.append(arr)
    if not all_data:
        print("STOP: no scenario npz files found")
        sys.exit(1)

    combined = np.vstack(all_data)
    cols = ["t", "x", "y", "cx", "cy", "d", "Q", "u", "v", "kappa", "phi"]
    norm_meta = {}
    print("Normalization ranges:")
    for i, col in enumerate(cols):
        values = combined[:, i]
        norm_meta[col] = {
            "min": float(np.percentile(values, 0.1)),
            "max": float(np.percentile(values, 99.9)),
            "mean": float(np.mean(values)),
            "std": float(np.std(values)),
            "p50": float(np.median(values)),
        }
        print(
            f"  {col:8s}: min={norm_meta[col]['min']:.4e}, "
            f"max={norm_meta[col]['max']:.4e}, mean={norm_meta[col]['mean']:.4e}"
        )

    out_path = PINN / "normalization_metadata.json"
    with out_path.open("w") as f:
        json.dump(norm_meta, f, indent=2)

    update_code = []
    for col, meta in norm_meta.items():
        if col == "phi":
            continue
        update_code.append(f"self.register_buffer('{col}_min', torch.tensor({meta['min']:.6f}))")
        update_code.append(f"self.register_buffer('{col}_max', torch.tensor({meta['max']:.6f}))")

    code_path = PINN / "pinn_normalization_update.py"
    with code_path.open("w") as f:
        f.write("import torch\n\n")
        f.write("# Paste these lines into ParametricADEPINN.__init__().\n")
        for line in update_code:
            f.write(line + "\n")

    print("\nPaste these lines into ParametricADEPINN.__init__():")
    print("(Replace the existing register_buffer lines for x_min, x_max, etc.)\n")
    for line in update_code:
        print(line)
    if not update_code:
        print("STOP: no register_buffer lines generated")
        sys.exit(1)
    print(f"\nSaved: {out_path}")
    print(f"Saved: {code_path}")


if __name__ == "__main__":
    main()

