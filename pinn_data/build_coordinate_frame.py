from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

from pinn_common import PINN, require_file, write_parquet


def main() -> None:
    src_path = require_file(PINN / "sources_utm_2021.parquet")
    sensor_path = require_file(PINN / "sensors_utm_2021.csv")
    sources = pd.read_parquet(src_path, engine="pyarrow")
    sensors = pd.read_csv(sensor_path)

    top_sources = sources[sources["srcgroup"].notna()].copy()
    if top_sources.empty:
        print("STOP: no top-20 sources with srcgroup labels found")
        sys.exit(1)

    all_eastings = np.concatenate([top_sources["utm_easting"].to_numpy(), sensors["utm_easting"].to_numpy()])
    all_northings = np.concatenate([top_sources["utm_northing"].to_numpy(), sensors["utm_northing"].to_numpy()])

    x_center = float(np.median(all_eastings))
    y_center = float(np.median(all_northings))
    x_local_min = float(all_eastings.min() - x_center)
    x_local_max = float(all_eastings.max() - x_center)
    y_local_min = float(all_northings.min() - y_center)
    y_local_max = float(all_northings.max() - y_center)

    print(f"Domain center: ({x_center:.0f}E, {y_center:.0f}N) UTM Zone 15N")
    print(f"Local x range: [{x_local_min:.0f}, {x_local_max:.0f}] m")
    print(f"Local y range: [{y_local_min:.0f}, {y_local_max:.0f}] m")
    print(f"Domain width:  {x_local_max - x_local_min:.0f} m")
    print(f"Domain height: {y_local_max - y_local_min:.0f} m")

    coord_frame = {
        "utm_zone": "15N",
        "epsg": 32615,
        "x_center_utm": x_center,
        "y_center_utm": y_center,
        "x_local_min": x_local_min,
        "x_local_max": x_local_max,
        "y_local_min": y_local_min,
        "y_local_max": y_local_max,
        "domain_size_m": float(max(x_local_max - x_local_min, y_local_max - y_local_min)),
    }
    coord_path = PINN / "coordinate_frame.json"
    with coord_path.open("w") as f:
        json.dump(coord_frame, f, indent=2)

    sources["x_local"] = sources["utm_easting"] - x_center
    sources["y_local"] = sources["utm_northing"] - y_center
    sensors["x_local"] = sensors["utm_easting"] - x_center
    sensors["y_local"] = sensors["utm_northing"] - y_center
    sources["local_coord_outside_30000m_flag"] = (
        (sources["x_local"].abs() > 30000) | (sources["y_local"].abs() > 30000)
    )
    sensors["local_coord_outside_30000m_flag"] = (
        (sensors["x_local"].abs() > 30000) | (sensors["y_local"].abs() > 30000)
    )

    print("\nLocal-coordinate QA:")
    print(f"  Top-20 sources outside +/-30000 m: {int(sources.loc[sources['srcgroup'].notna(), 'local_coord_outside_30000m_flag'].sum())}")
    print(f"  Sensors outside +/-30000 m: {int(sensors['local_coord_outside_30000m_flag'].sum())}")
    if sources.loc[sources["srcgroup"].notna(), "local_coord_outside_30000m_flag"].any():
        print("\nTop-20 source examples outside +/-30000 m (flagged, retained):")
        print(sources.loc[
            sources["srcgroup"].notna() & sources["local_coord_outside_30000m_flag"],
            ["facility_id", "facility_name", "srcgroup", "x_local", "y_local"],
        ].head(20).to_string(index=False))

    sources.to_csv(PINN / "sources_utm_2021.csv", index=False)
    write_parquet(sources, PINN / "sources_utm_2021.parquet")
    sensors.to_csv(PINN / "sensors_utm_2021.csv", index=False)
    print(f"\nSaved: {coord_path}")
    print("Updated sources and sensors with local coordinates")


if __name__ == "__main__":
    main()

