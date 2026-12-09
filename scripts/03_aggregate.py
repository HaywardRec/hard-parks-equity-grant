"""Step 3: roll Census + CalEnviroScreen up to each park's sheds, plus park-access metrics.

Method (dasymetric apportionment)
  * ACS block-group counts are split to 2020 Census blocks in proportion to each
    block's 2020 population.
  * Each block counts toward a shed by the fraction of its area inside the shed.
    (Most blocks are entirely in or out; only edge blocks are split.)
  * Counts are summed; shares are recomputed from the summed counts.
  * Median income and CalEnviroScreen percentiles are population-weighted averages.
  * CalEnviroScreen 4.0 uses 2010 tracts, so it is attached spatially (block -> CES
    tract polygon), not by GEOID.

Park-access ("park-poor", TPL ParkServe-style) metrics
  * per park/shed: HARD park acres reachable in the shed, acres per 1,000 residents,
    residents per acre of this park
  * district: % of residents within a 10- and 20-min walk of any HARD park
  * block-group park-need layer: the TPL approach -- for residents OUTSIDE a 10-min
    walk, rank density of people, children, low-income households and people of color

Outputs (outputs/)
  park_indicators_long.csv       one row per park x shed
  park_indicators_wide.csv       one row per park, columns prefixed by shed
  (district access + park need moved to 05_district_access.py)
  sheds_<name>.geojson           WGS84, simplified, for the dashboard
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C
from common import get_cff_parks

ACRE = 4046.856
UNSERVED_MIN = 0.25   # block group is ranked for need if >=25% of residents lack a 10-min walk
LABEL_SERVED = "Mostly served (75%+ within 10-min walk)"
COUNT_COLS = ["pop", "pop_u18", "pop_65p", "pop_hisp", "pop_nh_white", "pop_nh_black",
              "pop_nh_asian", "pop_nh_nhpi", "pop_nh_aian", "pop_nh_some_other",
              "pop_nh_two_plus", "pop_poc",
              "pov_universe", "pop_below_100fpl", "pop_below_200fpl",
              "hh", "hh_below_30ami", "hh_below_50ami", "hh_below_75ami", "hh_below_80ami",
              "hh_below_120ami", "occ_units", "renter_hh",
              "rent_burden_universe", "rent_burdened_hh", "veh_universe", "hh_no_vehicle",
              "lep_universe", "hh_limited_english"] + [f"hh_inc_b{i:02d}" for i in range(2, 18)]
B19001_EDGES = [0, 10e3, 15e3, 20e3, 25e3, 30e3, 35e3, 40e3, 45e3, 50e3, 60e3,
                75e3, 100e3, 125e3, 150e3, 200e3, np.inf]


def pooled_median(counts):
    """Median household income from pooled B19001 bracket counts (linear within bracket)."""
    total = counts.sum()
    if total < 1:
        return np.nan
    cum = np.cumsum(counts)
    k = int(np.searchsorted(cum, total / 2))
    if np.isinf(B19001_EDGES[k + 1]):
        return 250_001.0
    prev = cum[k - 1] if k else 0
    lo, hi = B19001_EDGES[k], B19001_EDGES[k + 1]
    return lo + (total / 2 - prev) / counts[k] * (hi - lo)
CES_COLS = {"CIscoreP": "ces_overall_pctl", "PollutionP": "ces_pollution_burden",
            "PopCharP": "ces_pop_characteristics", "asthmaP": "ces_asthma",
            "pmP": "ces_pm25", "dieselP": "ces_diesel", "trafficP": "ces_traffic",
            "housingBP": "ces_housing_burden", "lingP": "ces_linguistic_isolation",
            "povP": "ces_poverty"}
SHARES = {  # name: (numerator, denominator)
    "children_share": ("pop_u18", "pop"), "senior_share": ("pop_65p", "pop"),
    "hispanic_share": ("pop_hisp", "pop"), "white_nh_share": ("pop_nh_white", "pop"),
    "black_nh_share": ("pop_nh_black", "pop"), "asian_nh_share": ("pop_nh_asian", "pop"),
    "pacific_islander_nh_share": ("pop_nh_nhpi", "pop"), "aian_nh_share": ("pop_nh_aian", "pop"),
    "two_plus_nh_share": ("pop_nh_two_plus", "pop"), "some_other_nh_share": ("pop_nh_some_other", "pop"),
    "people_of_color_share": ("pop_poc", "pop"),
    "poverty_share": ("pop_below_100fpl", "pov_universe"),
    "below_200pct_poverty_share": ("pop_below_200fpl", "pov_universe"),
    "hh_below_30ami_share": ("hh_below_30ami", "hh"),    # extremely low income (HUD tier)
    "hh_below_50ami_share": ("hh_below_50ami", "hh"),    # very low income
    "hh_below_75ami_share": ("hh_below_75ami", "hh"),    # TPL ParkServe low-income
    "hh_below_80ami_share": ("hh_below_80ami", "hh"),    # low income
    "hh_below_120ami_share": ("hh_below_120ami", "hh"),  # moderate income and below
    "renter_share": ("renter_hh", "occ_units"),
    "rent_burdened_share": ("rent_burdened_hh", "rent_burden_universe"),
    "no_vehicle_hh_share": ("hh_no_vehicle", "veh_universe"),
    "limited_english_hh_share": ("hh_limited_english", "lep_universe"),
}


def load_blocks():
    b = gpd.read_file(C.RAW / "census" / "blocks_2020.gpkg")
    b = b[b["POP20"] > 0].reset_index(drop=True)          # only populated blocks matter
    acs = pd.read_csv(C.INTERIM / "acs_bg.csv", dtype={"bg_geoid": str})
    # split ACS block-group counts to blocks by 2020 population share
    b["bg_pop20"] = b.groupby("bg_geoid")["POP20"].transform("sum")
    b["w"] = b["POP20"] / b["bg_pop20"]
    b = b.merge(acs, on="bg_geoid", how="left")
    for c in COUNT_COLS:
        b[c] = b[c].fillna(0) * b["w"]
    b["inc_x_pop"] = b["median_hh_income"] * b["pop"]
    b["inc_pop"] = np.where(b["median_hh_income"].notna(), b["pop"], 0)
    b["inc_x_pop"] = b["inc_x_pop"].fillna(0)

    # CalEnviroScreen 4.0 (2010 tracts) attached by location
    ces = gpd.read_file(C.CES_GEOJSON).to_crs(C.ANALYSIS_CRS)
    ces = ces[["tract", *CES_COLS, "geometry"]].rename(columns=CES_COLS)
    for c in CES_COLS.values():
        ces.loc[ces[c] < 0, c] = np.nan            # -999 = no data
    pts = gpd.GeoDataFrame(b[["GEOID20"]], geometry=b.representative_point(), crs=b.crs)
    j = gpd.sjoin(pts, ces, how="left", predicate="within").drop_duplicates("GEOID20")
    for c in CES_COLS.values():
        b[c] = j[c].to_numpy()
        b[c + "_xpop"] = (b[c] * b["pop"]).fillna(0)
        b[c + "_pop"] = np.where(b[c].notna(), b["pop"], 0)
    b["pop_in_dac"] = np.where(b["ces_overall_pctl"] >= 75, b["pop"], 0)  # SB 535 (CES >= 75th pctl)
    b["block_m2"] = b.area
    b["rep_point"] = b.representative_point()
    return b


def coverage_pairs(blocks, polys):
    """(block_idx, poly_idx, fraction of block area inside poly) for intersecting pairs."""
    bi, pi = polys.sindex.query(blocks.geometry, predicate="intersects")
    pg = shapely.make_valid(polys.geometry.to_numpy())
    bg = shapely.make_valid(blocks.geometry.to_numpy())
    shapely.prepare(pg)
    frac = np.ones(len(bi))
    inside = shapely.contains_properly(pg[pi], bg[bi])
    edge = ~inside
    frac[edge] = shapely.area(shapely.intersection(pg[pi[edge]], bg[bi[edge]])) / blocks["block_m2"].to_numpy()[bi[edge]]
    keep = frac > 1e-4
    return bi[keep], pi[keep], frac[keep]


def park_acres_in(sheds, polys):
    """Acres of polys inside each shed (overlapping holdings dissolved first)."""
    si, pi = polys.sindex.query(sheds.geometry, predicate="intersects")
    a = shapely.area(shapely.intersection(sheds.geometry.to_numpy()[si], polys.geometry.to_numpy()[pi])) / ACRE
    return pd.Series(a).groupby(si).sum().reindex(range(len(sheds)), fill_value=0).to_numpy()


def point_pairs(blocks, polys):
    """Drive sheds are unions of whole blocks: a block is in if its interior point is."""
    pts = blocks["rep_point"].to_numpy()
    bi, si = polys.sindex.query(pts, predicate="within")
    return bi, si, np.ones(len(bi))


def aggregate(blocks, sheds, parks, cff):
    if (sheds["mode"] == "drive").all():
        bi, si, frac = point_pairs(blocks, sheds)
    else:
        bi, si, frac = coverage_pairs(blocks, sheds)
    sum_cols = COUNT_COLS + ["inc_x_pop", "inc_pop", "pop_in_dac"] + \
        [c + s for c in CES_COLS.values() for s in ("_xpop", "_pop")]
    vals = blocks[sum_cols].to_numpy()[bi] * frac[:, None]
    agg = pd.DataFrame(vals, columns=sum_cols)
    agg["shed_idx"] = si
    agg = agg.groupby("shed_idx").sum().reindex(range(len(sheds)), fill_value=0)

    out = sheds[["park_name", "p_type", "shed", "mode", "minutes", "shed_acres"]].copy()
    out["served_population"] = agg["pop"].round(0).to_numpy()
    for k in ["pop_u18", "pop_65p", "hh"]:
        out[k] = agg[k].round(0).to_numpy()
    for name, (n, d) in SHARES.items():
        out[name] = (agg[n] / agg[d].replace(0, np.nan)).to_numpy()
    out["median_hh_income"] = [pooled_median(b) for b in agg[[f"hh_inc_b{i:02d}" for i in range(2, 18)]].to_numpy()]
    out["median_hh_income_cff_style"] = (agg["inc_x_pop"] / agg["inc_pop"].replace(0, np.nan)).to_numpy()
    for c in CES_COLS.values():
        out[c] = (agg[c + "_xpop"] / agg[c + "_pop"].replace(0, np.nan)).to_numpy()
    out["dac_pop_share"] = (agg["pop_in_dac"] / agg["pop"].replace(0, np.nan)).to_numpy()
    out["pop_density_per_acre"] = out["served_population"] / out["shed_acres"]

    # --- park-access metrics
    acres = parks.set_index("park_name")["park_acres"]
    out["park_acres"] = out["park_name"].map(acres).to_numpy()
    out["residents_per_park_acre"] = out["served_population"] / out["park_acres"]
    hard_union = gpd.GeoDataFrame(geometry=[parks.union_all()], crs=parks.crs).explode(index_parts=False).reset_index(drop=True)
    out["hard_park_acres_in_shed"] = park_acres_in(sheds, hard_union)   # overlaps dissolved
    out["hard_parks_in_shed"] = pd.Series(parks.sindex.query(sheds.geometry, predicate="intersects")[0])         .value_counts().reindex(range(len(sheds)), fill_value=0).to_numpy()
    out["all_park_acres_in_shed"] = park_acres_in(sheds, cff)      # every CFF provider (SPPR basis)
    out["park_acres_per_1000"] = out["all_park_acres_in_shed"] / (out["served_population"] / 1000)
    out["hard_park_acres_per_1000"] = out["hard_park_acres_in_shed"] / (out["served_population"] / 1000)
    # per-capita ratios are meaningless for sheds with almost no residents (shoreline, open space)
    few = out["served_population"] < 100
    out["park_acres_per_1000"] = out["park_acres_per_1000"].mask(few)
    out["hard_park_acres_per_1000"] = out["hard_park_acres_per_1000"].mask(few)
    out["park_poor_lt3"] = (out["park_acres_per_1000"] < 3).where(~few)
    out["residents_per_park_acre"] = out["residents_per_park_acre"].mask(few)
    out["low_population_shed"] = few
    return out


def main():
    parks = gpd.read_file(C.INTERIM / "parks.gpkg")
    cff = get_cff_parks()
    # all providers = every CFF holding + the HARD inventory (some HARD parks are missing or
    # drawn smaller in CFF), dissolved so nothing is counted twice
    allp = pd.concat([cff[["geometry"]], parks[["geometry"]].to_crs(cff.crs)], ignore_index=True)
    cff = gpd.GeoDataFrame(geometry=[allp.union_all()], crs=cff.crs).explode(index_parts=False).reset_index(drop=True)
    boundary = gpd.read_file(C.BOUNDARY_SHP).to_crs(C.ANALYSIS_CRS)
    blocks = load_blocks()
    print(f"populated blocks: {len(blocks):,}")
    layers = [l for l in C.SHEDS if l in gpd.list_layers(C.INTERIM / "sheds.gpkg")["name"].tolist()]
    sheds_by_name, results = {}, []
    for name in layers:
        s = gpd.read_file(C.INTERIM / "sheds.gpkg", layer=name)
        s["geometry"] = s.geometry.make_valid()
        sheds_by_name[name] = s
        results.append(aggregate(blocks, s, parks, cff))
        print(f"  {name}: median served pop {results[-1].served_population.median():,.0f}")
        s.to_crs(4326).assign(geometry=lambda d: d.simplify(0.0001)) \
         [["park_name", "shed", "shed_acres", "geometry"]] \
         .to_file(C.OUTPUTS / f"sheds_{name}.geojson", driver="GeoJSON")

    long = pd.concat(results, ignore_index=True)
    long.to_csv(C.OUTPUTS / "park_indicators_long.csv", index=False)
    base = parks.drop(columns="geometry").set_index("park_name")   # includes amenity acres
    drop = ["p_type", "shed", "mode", "minutes", "park_acres"]
    wide = base.join([r.set_index("park_name").drop(columns=drop).add_prefix(f"{r.shed.iloc[0]}_")
                      for r in results]).reset_index()
    wide.to_csv(C.OUTPUTS / "park_indicators_wide.csv", index=False)

    print(f"parks x sheds: {len(long)}  | parks with zero served pop: "
          f"{(long.served_population == 0).sum()}")


if __name__ == "__main__":
    main()
