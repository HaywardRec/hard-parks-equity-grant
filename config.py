"""Shared settings for the HARD Parks Equity v2 pipeline."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
OUTPUTS = ROOT / "outputs"
for p in (RAW, INTERIM, OUTPUTS):
    p.mkdir(parents=True, exist_ok=True)

# --- Census API key (free: https://api.census.gov/data/key_signup.html) ---
# Put CENSUS_API_KEY=xxxx in a .env file in this folder (never commit/share it).
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass
CENSUS_API_KEY = os.getenv("CENSUS_API_KEY")

# --- Inputs ---
# HARD park inventory built by scripts/00_park_inventory.py (3/18/26 parks + edits + 9/20/26 amenities)
PARKS_SHP = RAW / "parks" / "HARD_Parks_inventory.gpkg"
# Community FactFinder park holdings (all agencies, all access types) -- what CFF/SPPR counts
# The statewide CFF shapefile is only needed to rebuild the clipped regional copy (committed);
# set its location in .env as CFF_PARKS_SHP=... (download: parksforcalifornia.org).
CFF_PARKS_SHP = Path(os.getenv("CFF_PARKS_SHP", RAW / "parks" / "CFF_parks.shp"))
CFF_PARKS_REGION = RAW / "parks" / "cff_parks_region.gpkg"   # clipped copy for this study area
# Optional: real CFF report pulls used to validate step 04 (SPPR Round 5 work), set in .env
REAL_CFF_CSV = Path(os.getenv("REAL_CFF_CSV", RAW / "parks" / "hard_parks_cff.csv"))
BOUNDARY_SHP = RAW / "boundary" / "HARD_Boundaries.shp"   # HARD district boundary
CES_GEOJSON = RAW / "calenviro" / "ces4_tracts.geojson"
CES_URL = ("https://gis.data.ca.gov/api/download/v1/items/"
           "b6e0a01c423b489f8d98af641445da28/geojson?layers=0")

# --- Geography ---
STATE_FIPS = "06"
ACS_YEAR = 2024          # ACS 5-year 2020-2024 (latest released as of Dec 2026)
DECENNIAL_YEAR = 2020    # block-level population used to apportion block groups

# --- Area Median Income (AMI) reference ---
# Oakland-Fremont-Berkeley, CA Metro Division (Alameda + Contra Costa), ACS median
# household income for ACS_YEAR. Households are binned against % of this value.
AMI_MSA = "41860"
AMI_METRO_DIVISION = "36084"
# To use HUD's published AMI instead (4-person family median), put the dollar value here:
AMI_OVERRIDE = None
AMI_TIERS = [30, 50, 75, 80, 120]   # % of AMI (75 = TPL ParkServe low-income definition)
ANALYSIS_CRS = 26910     # NAD83 / UTM 10N (meters)

# --- Sheds ---
# Walk: 3 mph (TPL ParkServe convention: 10 min = 0.5 mile).
WALK_SPEED_MPH = 3.0
# Drive: OSM speed limits (imputed by road class where missing), free-flow.
# Free-flow ignores traffic/signals, so drive sheds are an upper bound.
# Set < 1.0 to slow all roads (e.g. 0.75 = 25% slower) if sheds look too big.
DRIVE_SPEED_FACTOR = 0.7   # 70% of speed limits ~ typical traffic (user decision 2026-12-04)

SHEDS = {
    #  name       mode     minutes
    "walk10":  ("walk",  10),
    "walk20":  ("walk",  20),
    "drive10": ("drive", 10),
    "drive20": ("drive", 20),
}

# How close a street node must be to a park boundary to count as an entry point (m)
ENTRY_DIST_M = {"walk": 40, "drive": 120}
# Buffer around reached streets that forms the shed polygon (m)
SHED_BUFFER_M = {"walk": 50, "drive": 100}
# Fill holes in shed polygons smaller than this (m^2) — ~10 ac walk, ~50 ac drive
SHED_HOLE_FILL_M2 = {"walk": 40_000, "drive": 200_000}
# Street-network download extent: buffer around the HARD parks (m)
GRAPH_BUFFER_M = {"walk": 2_500, "drive": 30_000}

# --- SPPR / Community FactFinder replica (half-mile circle around a pin in the park) ---
SPPR_RADIUS_M = 804.672
SPPR_ACS_YEAR = 2023          # CFF currently reports ACS 2019-2023
SPPR_PARK_POOR = 3.0          # < 3 park acres per 1,000 residents
SPPR_INCOME_PCT = 0.80        # < 80% of California median household income
