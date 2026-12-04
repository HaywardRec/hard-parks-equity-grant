"""Step 4: SPPR / Community FactFinder (CFF) replica -- half-mile circle around each park.

Reproduces the numbers the state's Community FactFinder report gives for a pin in the
middle of each park, using CFF's own method (validated in SPPR - Round 5 work):
  * ACS 2019-2023 block groups, apportioned to the circle by AREA
  * population = sum; people in poverty = B17021_002E, summed
  * median household income = population-weighted mean of block-group medians
  * park acres = every CFF park holding (all agencies, all access types) clipped to circle
  * SPPR eligibility: < 3 park acres per 1,000 residents, OR median HH income < 80% of
    the California median, (OR a climate vulnerability -- not computed here; see CFF)

Pin = a point inside the middle of the park (what OGALS uses if a report doesn't match).
The SPPR - Round 5 scripts also search for the best pin inside each park.

Output: outputs/sppr_halfmile.csv  (+ comparison to real CFF pulls if available)
"""
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pygris
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C
from common import counties_intersecting, get_cff_parks

sys.path.insert(0, str(Path(__file__).resolve().parent))
census = __import__("02_census")

ACRE = 4046.8564224
REAL_CFF = C.REAL_CFF_CSV


def acs_bg(county_fips, year):
    cache = C.RAW / "census" / f"sppr_acs_bg_{year}.csv"
    if cache.exists() and set(county_fips) <= set(pd.read_csv(cache, dtype=str)["county"]):
        df = pd.read_csv(cache, dtype=str)
    else:
        url = f"https://api.census.gov/data/{year}/acs/acs5"
        df = pd.concat([census.census_get(url, {
            "get": "B01003_001E,B19013_001E,B17021_002E", "for": "block group:*",
            "in": f"state:{C.STATE_FIPS} county:{c} tract:*"}) for c in county_fips])
        df.to_csv(cache, index=False)
    df["GEOID"] = df["state"] + df["county"] + df["tract"] + df["block group"]
    for c in ["B01003_001E", "B19013_001E", "B17021_002E"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["B19013_001E"] = df["B19013_001E"].where(df["B19013_001E"] > 0)
    df["B17021_002E"] = df["B17021_002E"].clip(lower=0)
    url = f"https://api.census.gov/data/{year}/acs/acs5"
    ca_median = float(census.census_get(url, {"get": "B19013_001E", "for": f"state:{C.STATE_FIPS}"})["B19013_001E"].iloc[0])
    return df.set_index("GEOID"), ca_median


def load_bgs(area):
    fips, _ = counties_intersecting(area)
    acs, ca_median = acs_bg(fips, C.SPPR_ACS_YEAR)
    bgs = pd.concat([pygris.block_groups(state="CA", county=c, year=2020, cache=True) for c in fips])
    bgs = gpd.GeoDataFrame(bgs, crs=bgs.crs).to_crs(C.ANALYSIS_CRS)[["GEOID", "geometry"]]
    bgs = bgs.join(acs, on="GEOID")
    bgs["bg_area"] = bgs.area
    return bgs, ca_median


def halfmile(pins, bgs, cff):
    """CFF-style stats for half-mile circles around pins (GeoSeries in ANALYSIS_CRS)."""
    circ = pins.buffer(C.SPPR_RADIUS_M, resolution=32).to_numpy()
    n = len(circ)
    ci, bi = bgs.sindex.query(circ, predicate="intersects")
    share = shapely.area(shapely.intersection(circ[ci], bgs.geometry.to_numpy()[bi])) / bgs["bg_area"].to_numpy()[bi]
    pop = bgs["B01003_001E"].to_numpy()[bi] * share
    pov = bgs["B17021_002E"].to_numpy()[bi] * share
    med = bgs["B19013_001E"].to_numpy()[bi]
    ok = ~np.isnan(med)
    agg = pd.DataFrame({"c": ci, "pop": pop, "pov": pov, "wm": np.where(ok, med * pop, 0),
                        "w": np.where(ok, pop, 0)}).groupby("c").sum().reindex(range(n), fill_value=0)
    pi, ki = cff.sindex.query(circ, predicate="intersects")
    inter = shapely.area(shapely.intersection(circ[pi], cff.geometry.to_numpy()[ki])) / ACRE
    acres = pd.Series(inter).groupby(pi).sum().reindex(range(n), fill_value=0)
    return pd.DataFrame({
        "halfmile_population": agg["pop"].round(0).to_numpy(),
        "halfmile_park_acres_cff": acres.round(2).to_numpy(),
        "halfmile_park_acres_per_1000": (acres / (agg["pop"] / 1000).replace(0, np.nan)).round(2).to_numpy(),
        "halfmile_median_hh_income": (agg["wm"] / agg["w"].replace(0, np.nan)).round(0).to_numpy(),
        "halfmile_people_in_poverty": agg["pov"].round(0).to_numpy()})


def main():
    parks = gpd.read_file(C.INTERIM / "parks.gpkg")
    pins = gpd.GeoSeries(parks.representative_point(), crs=parks.crs)
    bgs, ca_median = load_bgs(pins.buffer(C.SPPR_RADIUS_M + 2000).union_all())
    cff = get_cff_parks()

    out = parks[["park_name", "p_type", "park_acres"]].copy()
    pins_wgs = pins.to_crs(4326)
    out["pin_lat"], out["pin_lng"] = pins_wgs.y.round(7).to_numpy(), pins_wgs.x.round(7).to_numpy()
    out = pd.concat([out.reset_index(drop=True), halfmile(pins, bgs, cff)], axis=1)
    out["sppr_park_poor"] = out["halfmile_park_acres_per_1000"] < C.SPPR_PARK_POOR
    out["sppr_income_threshold"] = C.SPPR_INCOME_PCT * ca_median
    out["sppr_below_income_threshold"] = out["halfmile_median_hh_income"] < out["sppr_income_threshold"]
    out["sppr_eligible_parks_or_income"] = out["sppr_park_poor"] | out["sppr_below_income_threshold"]
    out = out.sort_values("halfmile_park_acres_per_1000")
    out.to_csv(C.OUTPUTS / "sppr_halfmile.csv", index=False)
    print(f"CA median HH income (ACS {C.SPPR_ACS_YEAR}): ${ca_median:,.0f} -> 80% = ${C.SPPR_INCOME_PCT*ca_median:,.0f}")
    print(f"park-poor (<3 ac/1,000): {out.sppr_park_poor.sum()} of {len(out)} | "
          f"below income threshold: {out.sppr_below_income_threshold.sum()} | "
          f"eligible on either: {out.sppr_eligible_parks_or_income.sum()}")

    if REAL_CFF.exists():   # validate the METHOD at the exact pins real CFF reports used
        real = pd.read_csv(REAL_CFF)
        rp = gpd.GeoSeries(gpd.points_from_xy(real["lng"], real["lat"]), crs=4326).to_crs(C.ANALYSIS_CRS)
        m = pd.concat([real.reset_index(drop=True), halfmile(rp, bgs, cff)], axis=1)
        print()
        print(f"method check vs real CFF reports at the same pins ({len(m)} pins):")
        for ours, theirs, lab in [("halfmile_median_hh_income", "cff_mhhinc", "median income"),
                                  ("halfmile_population", "cff_pop", "population"),
                                  ("halfmile_park_acres_per_1000", "cff_pp1k", "acres/1,000"),
                                  ("halfmile_people_in_poverty", "pplpoverty", "poverty")]:
            d = (m[ours] - m[theirs]) / m[theirs].replace(0, np.nan) * 100
            print(f"  {lab:14s} median |diff| {d.abs().median():5.1f}%   90th pct {d.abs().quantile(.9):5.1f}%")
        flag_ours = m["halfmile_park_acres_per_1000"] < C.SPPR_PARK_POOR
        flag_real = m["cff_pp1k"] < C.SPPR_PARK_POOR
        print(f"  park-poor flag agrees at {(flag_ours == flag_real).sum()} of {len(m)} pins")


if __name__ == "__main__":
    main()
