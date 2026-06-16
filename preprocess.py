import pandas as pd
import geopandas as gpd
from pathlib import Path
import zipfile
import os

# ─────────────────────────────────────────────
# CONFIGURE THESE PATHS TO MATCH YOUR WORKSPACE
# ─────────────────────────────────────────────
WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS   = Path("/Users/neevpratap/Downloads/emmisionsdata/outputs")
OUTPUTS.mkdir(exist_ok=True)

# Target counties (Harris, Galveston, Brazoria)
TARGET_FIPS = ["48201", "48167", "48039"]

# Benzene HAP code
BENZENE_HAP = "71432"

# ─────────────────────────────────────────────────────────────────────────────
# STEP 1 — Filter point source inventory (nonEGU industrial + oil & gas)
# ─────────────────────────────────────────────────────────────────────────────
def step1_filter_point_sources():
    print("\n=== STEP 1: Filtering point source inventories ===\n")

    files = {
        "nonegu": WORKSPACE / "inputs/ptnonipm/nonegu_norail_2022_POINT_20250812_14aug2025_nf_v1.csv",
        "oilgas": WORKSPACE / "inputs/pt_oilgas/oilgas_2022_POINT_20250812_14aug2025_v0.csv",
    }

    for label, filepath in files.items():
        print(f"Processing {label}: {filepath.name}")
        if not filepath.exists():
            print(f"  ⚠ File not found: {filepath}")
            continue

        chunks = []
        chunk_num = 0
        for chunk in pd.read_csv(
            filepath,
            chunksize=500_000,
            dtype=str,           # read everything as string first — avoids FIPS leading-zero issues
            low_memory=False,
            comment="#",         # NEI files have # comment header lines
        ):
            chunk_num += 1

            # Standardize column names (NEI files sometimes vary)
            chunk.columns = chunk.columns.str.strip().str.lower().str.replace(" ", "_")

            # Print columns on first chunk so you can verify
            if chunk_num == 1:
                print(f"  Columns: {list(chunk.columns)}")

            # Filter to target counties
            # NEI uses 'region_cd' or 'fips' or 'state_and_county_fips_code'
            fips_col = next((c for c in chunk.columns if "fips" in c or "region_cd" in c), None)
            if fips_col is None:
                print(f"  ⚠ Could not find FIPS column. Columns are: {list(chunk.columns)}")
                break

            # FIPS codes may be 5-digit strings or zero-padded
            chunk[fips_col] = chunk[fips_col].str.zfill(5)
            county_mask = chunk[fips_col].isin(TARGET_FIPS)

            # Filter to benzene
            hap_col = next((c for c in chunk.columns if "poll" in c or "hap" in c or "pollutant" in c), None)
            if hap_col is None:
                print(f"  ⚠ Could not find pollutant column.")
                break

            benz_mask = chunk[hap_col].str.strip() == BENZENE_HAP

            filtered = chunk[county_mask & benz_mask]
            if len(filtered) > 0:
                chunks.append(filtered)
                print(f"  Chunk {chunk_num}: {len(filtered)} benzene rows in target counties")

        if chunks:
            result = pd.concat(chunks, ignore_index=True)
            out_path = OUTPUTS / f"point_{label}_benzene_HGB.parquet"
            result.to_parquet(out_path, index=False, engine='fastparquet')
            print(f"  ✓ Saved {len(result)} rows → {out_path.name}")
            print(f"  Facilities found: {result['facility_id'].nunique() if 'facility_id' in result.columns else 'unknown'}")
        else:
            print(f"  ⚠ No matching rows found for {label}")

    print("\nStep 1 complete. Check outputs/ for point_nonegu_benzene_HGB.parquet and point_oilgas_benzene_HGB.parquet")


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2 — Filter nonpoint (area source) inventory
# ─────────────────────────────────────────────────────────────────────────────

def step2_filter_nonpoint():
    print("\n=== STEP 2: Filtering nonpoint area source inventory ===\n")

    nonpoint_dir = WORKSPACE / "2022he_cb6_22m/inputs"
    if not nonpoint_dir.exists():
        zp = WORKSPACE / "2022he_nonpoint_inventory_25sep2025.zip"
        if zp.exists():
            print(f"Found zip. Extracting...")
            with zipfile.ZipFile(zp) as z:
                z.extractall(WORKSPACE)
        else:
            print("⚠ Nonpoint inventory not found. Check WORKSPACE path.")
            return

    csv_files = list(nonpoint_dir.rglob("*.csv"))
    print(f"Found {len(csv_files)} CSV files in nonpoint inventory:")
    for f in csv_files:
        print(f"  {f.name}  ({f.stat().st_size / 1e6:.1f} MB)")

    all_chunks = []
    for csv_file in csv_files:
        print(f"\nProcessing: {csv_file.name}")
        for chunk in pd.read_csv(csv_file, chunksize=500_000, dtype=str, low_memory=False, comment="#"):
            chunk.columns = chunk.columns.str.strip().str.lower().str.replace(" ", "_")

            fips_col = next((c for c in chunk.columns if "fips" in c or "region_cd" in c), None)
            hap_col  = next((c for c in chunk.columns if "poll" in c or "hap" in c), None)

            if not fips_col or not hap_col:
                continue

            chunk[fips_col] = chunk[fips_col].str.zfill(5)
            filtered = chunk[
                chunk[fips_col].isin(TARGET_FIPS) &
                (chunk[hap_col].str.strip() == BENZENE_HAP)
            ]
            if len(filtered) > 0:
                all_chunks.append(filtered)

    if all_chunks:
        result = pd.concat(all_chunks, ignore_index=True)
        out_path = OUTPUTS / "nonpoint_benzene_HGB.parquet"
        result.to_parquet(out_path, index=False, engine='fastparquet')
        print(f"\n✓ Saved {len(result)} nonpoint rows → {out_path.name}")
    else:
        print("⚠ No nonpoint benzene rows found in target counties")

    print("\nStep 2 complete.")


# ─────────────────────────────────────────────────────────────────────────────
# STEP 3 — Filter on-road inventory
# ─────────────────────────────────────────────────────────────────────────────

def step3_filter_onroad():
    print("\n=== STEP 3: Filtering on-road inventory ===\n")

    onroad_dir = WORKSPACE / "2022hd_cb6_22m/inputs/onroad"
    if not onroad_dir.exists():
        zp = WORKSPACE / "2022he_onroad_SMOKE-MOVES_inventory_19jun2025.zip"
        if zp.exists():
            print("Extracting onroad zip...")
            with zipfile.ZipFile(zp) as z:
                z.extractall(WORKSPACE)
        else:
            print("⚠ Onroad inventory not found.")
            return

    csv_files = list(onroad_dir.rglob("*.csv"))
    print(f"Found {len(csv_files)} CSV files:")
    for f in csv_files:
        print(f"  {f.name}")

    all_chunks = []
    for csv_file in csv_files:
        for chunk in pd.read_csv(csv_file, chunksize=500_000, dtype=str, low_memory=False, comment="#"):
            chunk.columns = chunk.columns.str.strip().str.lower().str.replace(" ", "_")

            fips_col = next((c for c in chunk.columns if "fips" in c or "region_cd" in c), None)
            hap_col  = next((c for c in chunk.columns if "poll" in c or "hap" in c), None)

            if not fips_col or not hap_col:
                continue

            chunk[fips_col] = chunk[fips_col].str.zfill(5)
            filtered = chunk[
                chunk[fips_col].isin(TARGET_FIPS) &
                (chunk[hap_col].str.strip() == BENZENE_HAP)
            ]
            if len(filtered) > 0:
                all_chunks.append(filtered)

    if all_chunks:
        result = pd.concat(all_chunks, ignore_index=True)
        out_path = OUTPUTS / "onroad_benzene_HGB.parquet"
        result.to_parquet(out_path, index=False, engine='fastparquet')
        print(f"✓ Saved {len(result)} onroad rows → {out_path.name}")
    else:
        print("⚠ No onroad benzene rows found")

    print("\nStep 3 complete.")


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4 — Build receptor grid from Census block group centroids
# ─────────────────────────────────────────────────────────────────────────────

def step4_build_receptor_grid():
    print("\n=== STEP 4: Building AERMOD receptor grid from Census block groups ===\n")

    tiger_dir = WORKSPACE / "tiger_shapefiles"
    shp_files = list(tiger_dir.rglob("*.shp"))

    if not shp_files:
        print("⚠ No shapefiles found. Download TIGER/Line block group shapefiles to:")
        print(f"   {tiger_dir}")
        print("   From: https://www.census.gov/cgi-bin/geo/shapefiles/index.php")
        print("   Select: Year 2022 → Block Groups → State: Texas → Counties: Harris, Galveston, Brazoria")
        return

    gdfs = []
    for shp in shp_files:
        print(f"Loading: {shp.name}")
        gdf = gpd.read_file(shp)
        gdfs.append(gdf)

    combined = pd.concat(gdfs, ignore_index=True)
    print(f"Total block groups loaded: {len(combined)}")

    # Reproject to UTM Zone 15N (EPSG:32615) — appropriate for Houston
    combined = combined.to_crs(epsg=32615)
    combined["centroid"] = combined.geometry.centroid

    # Back to WGS84 for lat/lon output
    centroids = combined.copy()
    centroids = centroids.set_geometry("centroid").to_crs(epsg=4326)
    centroids["lon"] = centroids.geometry.x
    centroids["lat"] = centroids.geometry.y

    # Build receptor table
    receptors = centroids[["GEOID", "lon", "lat"]].copy()
    receptors.columns = ["block_group_id", "lon", "lat"]
    receptors = receptors.dropna(subset=["lon", "lat"])

    # Filter receptors to just our 3 counties to match emissions (Harris 48201, Galveston 48167, Brazoria 48039)
    # GEOID starts with 2-digit state and 3-digit county
    receptors = receptors[receptors["block_group_id"].str.slice(0, 5).isin(TARGET_FIPS)]

    print(f"Receptor count: {len(receptors)}")
    print(f"Lat range: {receptors['lat'].min():.4f} to {receptors['lat'].max():.4f}")
    print(f"Lon range: {receptors['lon'].min():.4f} to {receptors['lon'].max():.4f}")

    out_csv = OUTPUTS / "receptors_HGB_centroids.csv"
    out_parquet = OUTPUTS / "receptors_HGB_centroids.parquet"
    receptors.to_csv(out_csv, index=False)
    receptors.to_parquet(out_parquet, index=False, engine='fastparquet')

    aermod_rec = OUTPUTS / "receptors_AERMOD.dat"
    with open(aermod_rec, "w") as f:
        f.write("RE DISCCART\n")
        for _, row in receptors.iterrows():
            f.write(f"RE DISCCART  {row['lon']:.6f}  {row['lat']:.6f}\n")

    print(f"\n✓ Saved {len(receptors)} receptors:")
    print(f"   {out_csv.name}")
    print(f"   {aermod_rec.name}  ← paste into AERMOD RE pathway")

    print("\nStep 4 complete.")


# ─────────────────────────────────────────────────────────────────────────────
# STEP 5 — QA summary
# ─────────────────────────────────────────────────────────────────────────────

def step5_qa_summary():
    print("\n=== STEP 5: QA summary of all filtered outputs ===\n")

    files = {
        "Point nonEGU": OUTPUTS / "point_nonegu_benzene_HGB.parquet",
        "Point oil&gas": OUTPUTS / "point_oilgas_benzene_HGB.parquet",
        "Nonpoint area": OUTPUTS / "nonpoint_benzene_HGB.parquet",
        "On-road":       OUTPUTS / "onroad_benzene_HGB.parquet",
        "Receptors":     OUTPUTS / "receptors_HGB_centroids.parquet",
    }

    for label, path in files.items():
        if not path.exists():
            print(f"  {label}: ⚠ NOT FOUND — run the corresponding step first")
            continue

        df = pd.read_parquet(path, engine='fastparquet')
        print(f"  {label}")
        print(f"    Rows:    {len(df):,}")
        # print(f"    Columns: {list(df.columns)}")

        emis_col = next((c for c in df.columns if "ann" in c and ("val" in c or "emis" in c)), None)
        if emis_col:
            try:
                total = pd.to_numeric(df[emis_col], errors="coerce").sum()
                print(f"    Total annual benzene (tons): {total:.4f}")
            except Exception:
                pass
        print()

    print("Step 5 complete.")

if __name__ == "__main__":
    print("Houston Benzene AERMOD Pre-Processing Pipeline")
    print("=" * 50)
    print(f"Workspace: {WORKSPACE}")
    print(f"Outputs:   {OUTPUTS}")
    print()

    # step1_filter_point_sources()
    step2_filter_nonpoint()
    step3_filter_onroad()
    # step4_build_receptor_grid()
    step5_qa_summary()

    print("\n✓ All steps complete. You are ready to build AERMET inputs and AERMOD source files.")
