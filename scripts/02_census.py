"""Step 2: download Census inputs for every county the sheds touch.

  a) 2020 Census blocks (TIGER/Line tabblock20, includes POP20)  -- no key needed
     Used to apportion block-group data to the part of each block group that is
     actually inside a shed (instead of counting whole block groups).
  b) ACS 5-year block-group tables via the Census API             -- needs CENSUS_API_KEY
  c) Regional median household income (MSA) for the TPL-style low-income measure

Outputs
  data/raw/census/blocks_2020.gpkg
  data/raw/census/acs_bg_<year>.csv           raw API pull
  data/interim/acs_bg.csv                     derived counts per block group
  data/interim/census_meta.json
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pygris
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C
from common import counties_intersecting, get_blocks

CENSUS_DIR = C.RAW / "census"
CENSUS_DIR.mkdir(exist_ok=True)

# ---------------------------------------------------------------- ACS variables
r = lambda a, b, t: [f"{t}_{i:03d}E" for i in range(a, b + 1)]
ACS_VARS = (
    ["B01003_001E"]                                  # total population
    + ["B01001_001E"] + r(3, 6, "B01001") + r(27, 30, "B01001")      # under 18
    + r(20, 25, "B01001") + r(44, 49, "B01001")                      # 65+
    + ["B03002_001E", "B03002_003E", "B03002_004E", "B03002_005E",   # race/ethnicity
       "B03002_006E", "B03002_007E", "B03002_008E", "B03002_009E", "B03002_012E"]
    + ["B19013_001E"]                                # median household income
    + r(1, 17, "B19001")                             # household income brackets
    + r(1, 7, "C17002")                              # ratio of income to poverty
    + ["B25003_001E", "B25003_003E"]                 # tenure (renters)
    + ["B25070_001E"] + r(7, 11, "B25070")           # gross rent as % of income
    + ["B25044_001E", "B25044_003E", "B25044_010E"]  # vehicles available
    + ["C16002_001E", "C16002_004E", "C16002_007E", "C16002_010E", "C16002_013E"]  # limited English HH
)
# Upper bound of each B19001 bracket (002..017); last is open-ended
B19001_UPPER = [10e3, 15e3, 20e3, 25e3, 30e3, 35e3, 40e3, 45e3, 50e3, 60e3,
                75e3, 100e3, 125e3, 150e3, 200e3, np.inf]


def counties_touched():
    sheds_path = C.INTERIM / "sheds.gpkg"
    layers = gpd.list_layers(sheds_path)["name"].tolist()
    union = pd.concat([gpd.read_file(sheds_path, layer=l)[["geometry"]] for l in layers])
    union = gpd.GeoDataFrame(union, crs=C.ANALYSIS_CRS).union_all()
    fips, names = counties_intersecting(union)
    print(f"sheds ({', '.join(layers)}) touch: {', '.join(names)}")
    return fips, layers


    parts = []
    for c in county_fips:
        print(f"  downloading 2020 blocks for county {c}...")
        g = pygris.blocks(state="06", county=c, year=2020, cache=True)
        parts.append(g[["GEOID20", "COUNTYFP20", "POP20", "HOUSING20", "ALAND20", "geometry"]])
    b = pd.concat(parts, ignore_index=True)
    b = gpd.GeoDataFrame(b, crs=parts[0].crs).to_crs(C.ANALYSIS_CRS)
    b["bg_geoid"] = b["GEOID20"].str[:12]
    b.to_file(out, driver="GPKG")
    print(f"blocks: {len(b):,} ({b.POP20.sum():,} people)")
    return b


def census_get(url, params):
    if not C.CENSUS_API_KEY:
        raise SystemExit("\nNo CENSUS_API_KEY found. Add it to HARD_Parks_Equity_v2/.env:\n"
                         "    CENSUS_API_KEY=your_key\n(free: https://api.census.gov/data/key_signup.html)")
    resp = requests.get(url, params={**params, "key": C.CENSUS_API_KEY}, timeout=180)
    if resp.status_code != 200 or resp.text.lstrip().startswith("<"):
        raise RuntimeError(f"Census API error {resp.status_code}: {resp.text[:300]}")
    js = resp.json()
    return pd.DataFrame(js[1:], columns=js[0])


def get_acs(county_fips):
    raw = CENSUS_DIR / f"acs_bg_{C.ACS_YEAR}.csv"
    url = f"https://api.census.gov/data/{C.ACS_YEAR}/acs/acs5"
    if raw.exists() and set(county_fips) <= set(pd.read_csv(raw, dtype=str)["county"]):
        df = pd.read_csv(raw, dtype=str)
    else:
        frames = []
        for c in county_fips:
            chunks = [ACS_VARS[i:i + 45] for i in range(0, len(ACS_VARS), 45)]
            parts = [census_get(url, {"get": ",".join(ch), "for": "block group:*",
                                      "in": f"state:{C.STATE_FIPS} county:{c} tract:*"})
                     for ch in chunks]
            df_c = parts[0]
            for p in parts[1:]:
                df_c = df_c.merge(p, on=["state", "county", "tract", "block group"])
            frames.append(df_c)
            print(f"  ACS county {c}: {len(df_c)} block groups")
        df = pd.concat(frames, ignore_index=True)
        df.to_csv(raw, index=False)

    try:
        md = census_get(url, {"get": "NAME,B19013_001E",
                              "for": f"metropolitan division:{C.AMI_METRO_DIVISION}",
                              "in": f"metropolitan statistical area/micropolitan statistical area:{C.AMI_MSA}"})
        name, ami = md["NAME"].iloc[0].split(";")[0], float(md["B19013_001E"].iloc[0])
    except requests.exceptions.ConnectionError:
        # offline: reuse the AMI from the last run if it was for the same ACS year
        meta_path = C.INTERIM / "census_meta.json"
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        if meta.get("acs_year") != C.ACS_YEAR or "(override" in meta.get("ami_reference", ""):
            raise
        name, ami = meta["ami_reference"].split(" (")[0], float(meta["ami"])
        print(f"  Census API unreachable; reusing cached AMI ${ami:,.0f} from census_meta.json")
    if C.AMI_OVERRIDE:
        return df, float(C.AMI_OVERRIDE), f"{name} (override: HUD AMI)"
    return df, ami, f"{name} (ACS median household income)"


def share_below(row_counts, threshold):
    """Households below threshold from B19001 brackets (linear interpolation)."""
    lower = 0.0
    total = 0.0
    for cnt, upper in zip(row_counts, B19001_UPPER):
        if threshold >= upper:
            total += cnt
        else:
            if np.isfinite(upper) and threshold > lower:
                total += cnt * (threshold - lower) / (upper - lower)
            break
        lower = upper
    return total


def derive(df, regional_median):
    v = lambda c: pd.to_numeric(df[c], errors="coerce")
    s = lambda cols: sum(v(c) for c in cols)
    out = pd.DataFrame({"bg_geoid": df["state"] + df["county"] + df["tract"] + df["block group"]})
    out["pop"] = v("B01003_001E")
    out["pop_u18"] = s(r(3, 6, "B01001") + r(27, 30, "B01001"))
    out["pop_65p"] = s(r(20, 25, "B01001") + r(44, 49, "B01001"))
    out["pop_hisp"] = v("B03002_012E")
    out["pop_nh_white"] = v("B03002_003E")
    out["pop_nh_black"] = v("B03002_004E")
    out["pop_nh_asian"] = v("B03002_006E")
    out["pop_nh_nhpi"] = v("B03002_007E")
    out["pop_nh_aian"] = v("B03002_005E")          # American Indian / Alaska Native
    out["pop_nh_some_other"] = v("B03002_008E")    # some other race alone
    out["pop_nh_two_plus"] = v("B03002_009E")      # two or more races
    out["pop_poc"] = out["pop"] - out["pop_nh_white"]
    out["pov_universe"] = v("C17002_001E")
    out["pop_below_100fpl"] = s(["C17002_002E", "C17002_003E"])
    out["pop_below_200fpl"] = s(r(2, 7, "C17002"))
    out["hh"] = v("B19001_001E")
    brackets = df[r(2, 17, "B19001")].apply(pd.to_numeric, errors="coerce").to_numpy()
    thresholds = {}
    for pct in C.AMI_TIERS:
        thresholds[pct] = pct / 100 * regional_median
        out[f"hh_below_{pct}ami"] = [share_below(b, thresholds[pct]) for b in brackets]
    for i, col in enumerate(r(2, 17, "B19001")):
        out[f"hh_inc_b{i + 2:02d}"] = brackets[:, i]
    out["median_hh_income"] = v("B19013_001E").where(lambda x: x > 0)
    out["occ_units"] = v("B25003_001E")
    out["renter_hh"] = v("B25003_003E")
    out["rent_burden_universe"] = v("B25070_001E") - v("B25070_011E")
    out["rent_burdened_hh"] = s(r(7, 10, "B25070"))
    out["veh_universe"] = v("B25044_001E")
    out["hh_no_vehicle"] = s(["B25044_003E", "B25044_010E"])
    out["lep_universe"] = v("C16002_001E")
    out["hh_limited_english"] = s(["C16002_004E", "C16002_007E", "C16002_010E", "C16002_013E"])
    return out, thresholds


def main():
    county_fips, layers = counties_touched()
    get_blocks(county_fips)
    df, ami, ami_name = get_acs(county_fips)
    acs, thresholds = derive(df, ami)
    acs.to_csv(C.INTERIM / "acs_bg.csv", index=False)
    meta = {"acs_year": C.ACS_YEAR, "counties": county_fips, "shed_layers": layers,
            "ami_reference": ami_name, "ami": ami,
            "ami_thresholds": {f"{k}%": v for k, v in thresholds.items()},
            "block_groups": len(acs)}
    (C.INTERIM / "census_meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
