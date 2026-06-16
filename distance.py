from pyproj import Transformer
import numpy as np

# FAC016 emission-weighted center
fac016_lat = 29.7271
fac016_lon = -95.2320

# Candidate TCEQ addresses for Galena Park Terminal
candidates = [
    ("RN103137790", "1500 CLINTON DR",          29.7268, -95.2327),
    ("RN102180486", "12901 AMERICAN PETROLEUM RD", 29.7198, -95.2198),
    ("RN100214212", "12510 AMERICAN PETROLEUM RD", 29.7201, -95.2241),
    ("RN100237452", "906 CLINTON DR",            29.7265, -95.2334),
    ("RN101921781", "901 CLINTON DR",            29.7263, -95.2336),
    ("RN102753670", "1500 CLINTON DR WEST",      29.7268, -95.2327),
    ("RN104879390", "12901 AMERICAN PETROLEUM RD MAGELLAN", 29.7198, -95.2198),
    ("RN100706811", "12523 AMERICAN PETROLEUM RD CHEVRON",  29.7200, -95.2220),
]

# Convert to UTM for accurate distance in meters
transformer = Transformer.from_crs("EPSG:4326", "EPSG:32615", always_xy=True)
fac_e, fac_n = transformer.transform(fac016_lon, fac016_lat)

print(f"FAC016 UTM: {fac_e:.0f}E  {fac_n:.0f}N\n")
print(f"{'RN':<15} {'Address':<40} {'Distance (m)':>12}")
print("-" * 70)

results = []
for rn, addr, lat, lon in candidates:
    e, n = transformer.transform(lon, lat)
    dist = np.sqrt((e - fac_e)**2 + (n - fac_n)**2)
    results.append((dist, rn, addr))

for dist, rn, addr in sorted(results):
    print(f"{rn:<15} {addr:<40} {dist:>12.0f} m")