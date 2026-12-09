"""Step 6: package outputs as JS data files for the static dashboard (dashboard/).

Data are written as .js files that assign globals, so the dashboard opens straight from
disk (file://) without a local server. Shed outlines are one file per shed and are
loaded only when needed.
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config as C

DASH = C.ROOT / "dashboard" / "data"
DASH.mkdir(parents=True, exist_ok=True)

SHED_FIELDS = [
    "shed_acres", "served_population", "pop_density_per_acre",
    "children_share", "senior_share", "people_of_color_share", "hispanic_share",
    "white_nh_share", "black_nh_share", "asian_nh_share", "pacific_islander_nh_share",
    "aian_nh_share", "two_plus_nh_share", "some_other_nh_share",
    "limited_english_hh_share", "no_vehicle_hh_share",
    "median_hh_income", "median_hh_income_cff_style",
    "hh_below_30ami_share", "hh_below_50ami_share", "hh_below_75ami_share",
    "hh_below_80ami_share", "hh_below_120ami_share",
    "poverty_share", "below_200pct_poverty_share", "renter_share", "rent_burdened_share",
    "ces_overall_pctl", "ces_pollution_burden", "ces_asthma", "ces_pm25", "ces_diesel",
    "ces_traffic", "ces_housing_burden", "ces_linguistic_isolation", "dac_pop_share",
    "all_park_acres_in_shed", "hard_park_acres_in_shed", "park_acres_per_1000",
    "hard_park_acres_per_1000", "residents_per_park_acre", "park_poor_lt3", "low_population_shed",
]
SPPR_FIELDS = ["halfmile_population", "halfmile_park_acres_cff", "halfmile_park_acres_per_1000",
               "halfmile_median_hh_income", "halfmile_people_in_poverty", "sppr_park_poor",
               "sppr_below_income_threshold", "sppr_eligible_parks_or_income", "sppr_income_threshold"]


def clean(v):
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return None
    if isinstance(v, (np.floating, float)):
        return round(float(v), 4)
    if isinstance(v, np.integer):
        return int(v)
    return v


def write_js(name, var, obj):
    (DASH / name).write_text(f"window.{var} = {json.dumps(obj, separators=(',', ':'))};\n",
                             encoding="utf-8")
    print(f"  {name}: {(DASH / name).stat().st_size / 1e6:.2f} MB")


def main():
    parks = gpd.read_file(C.INTERIM / "parks.gpkg")
    long = pd.read_csv(C.OUTPUTS / "park_indicators_long.csv")
    sppr = pd.read_csv(C.OUTPUTS / "sppr_halfmile.csv").set_index("park_name")
    amen = [c for c in parks.columns if c.startswith("amen_")]

    pw = parks.to_crs(4326)
    cent = parks.representative_point().to_crs(4326)
    feats = []
    for i, r in pw.iterrows():
        sheds = {}
        for s, row in long[long.park_name == r.park_name].set_index("shed").iterrows():
            sheds[s] = {f: clean(row.get(f)) for f in SHED_FIELDS}
        props = {"park_name": r.park_name, "p_type": r.p_type, "park_acres": clean(r.park_acres),
                 "lat": round(cent.iloc[i].y, 6), "lng": round(cent.iloc[i].x, 6),
                 "amenities": {a.replace("amen_", "").replace("_ac", ""): clean(r[a]) for a in amen},
                 "has_amenity_data": clean(r.get("has_amenity_data")),
                 "sppr": {f: clean(sppr.loc[r.park_name, f]) for f in SPPR_FIELDS} if r.park_name in sppr.index else None,
                 "sheds": sheds}
        geom = r.geometry.simplify(0.00002)
        feats.append({"type": "Feature", "properties": props,
                      "geometry": json.loads(gpd.GeoSeries([geom]).to_json())["features"][0]["geometry"]})
    write_js("parks.js", "HARD_PARKS", {"type": "FeatureCollection", "features": feats})

    # shed outlines, one file per shed (loaded on demand)
    tol = {"walk": 0.00005, "drive": 0.0004}
    for name, (mode, _) in C.SHEDS.items():
        s = gpd.read_file(C.INTERIM / "sheds.gpkg", layer=name).to_crs(4326)
        s["geometry"] = s.geometry.make_valid().simplify(tol[mode])
        gj = json.loads(s[["park_name", "geometry"]].to_json(na="drop"))
        for f in gj["features"]:
            f["geometry"]["coordinates"] = json.loads(json.dumps(f["geometry"]["coordinates"]),
                                                      parse_float=lambda x: round(float(x), 5))
        write_js(f"shed_{name}.js", f"SHED_{name.upper()}", gj)

    # park need block groups + district summary
    need = gpd.read_file(C.OUTPUTS / "park_need_blockgroups.gpkg").to_crs(4326)
    need["geometry"] = need.geometry.simplify(0.00005)
    need = need[["bg_geoid", "pop", "unserved_pop", "pct_unserved", "park_need_score", "park_need",
             "poc_share", "hispanic_share", "asian_nh_share", "white_nh_share", "black_nh_share", "geometry"]]
    gj = json.loads(need.to_json(na="null"))
    for f in gj["features"]:
        f["properties"] = {k: clean(v) for k, v in f["properties"].items()}
    write_js("park_need.js", "PARK_NEED", gj)

    summary = json.loads((C.OUTPUTS / "district_access_summary.json").read_text())
    census = json.loads((C.INTERIM / "census_meta.json").read_text())
    boundary = gpd.read_file(C.BOUNDARY_SHP).to_crs(4326)
    summary["boundary"] = json.loads(boundary.simplify(0.0001).to_json())
    summary["census"] = census
    summary["drive_speed_factor"] = C.DRIVE_SPEED_FACTOR
    write_js("summary.js", "DISTRICT", summary)

    # bump ?v= on the dashboard's script/style links so browsers fetch the new files
    # (GitHub Pages lets browsers cache them for 10 minutes otherwise)
    page = C.ROOT / "dashboard" / "index.html"
    stamp = datetime.now().strftime("%Y%m%d%H%M")
    page.write_text(re.sub(r"\?v=\d+", f"?v={stamp}", page.read_text(encoding="utf-8")), encoding="utf-8")


if __name__ == "__main__":
    main()
