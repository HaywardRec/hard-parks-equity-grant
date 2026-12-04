"""Step 0: build the HARD park inventory used by every later step.

Base = HARD_Parks_3_18_26 (131 parks, Eden Greenway kept as separate segments)
  - remove: Mia's Dream Park (now part of Tennyson Park), Skywest Golf Course
  + add new parks from HARD_Parks_9_20_26: Alameda County Agricultural History Center,
    Challenge Course, Evalyn Thomas Park
Amenity acres (active, lawn, playground, soccer, baseball, passive, other, not maintained)
come from HARD_Parks_9_20_26 by park name. 9/20 merges Eden Greenway into one record, so
its amenity acres are split across the 3/18 segments by area.

Output: data/raw/parks/HARD_Parks_inventory.gpkg
"""
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config as C

PARKS_DIR = C.RAW / "parks"
OLD = PARKS_DIR / "old_3_18_26" / "HARD_Parks_3_18_26.shp"
NEW = PARKS_DIR / "HARD_Parks_9_20_26.shp"
REMOVE = ["Mia's Dream Park", "Skywest Golf Course"]
ADD_FROM_NEW = ["Alameda County Agricultural History Center", "Challenge Course", "Evalyn Thomas Park"]
AMENITY_COLS = {"SUM_active": "amen_active_ac", "SUM_lawn": "amen_lawn_ac",
                "SUM_playgr": "amen_playground_ac", "SUM_soccer": "amen_soccer_ac",
                "MAX_baseba": "amen_baseball_ac", "SUM_passiv": "amen_passive_ac",
                "MAX_other": "amen_other_ac", "SUM_not_ma": "amen_not_maintained_ac"}
FIX_TYPE = {"Special Use facility": "Special Use Facility"}


def main():
    old = gpd.read_file(OLD)
    old["park_name"] = old["Name"].str.strip()
    old["p_type"] = old["P_TYPE"].str.strip().replace(FIX_TYPE)
    old = old.dissolve(by="park_name", aggfunc={"p_type": "first"}).reset_index()   # Bohannon x2

    new = gpd.read_file(NEW).to_crs(old.crs)
    new["park_name"] = new["Name_1"].str.strip()
    new["p_type"] = new["FIRST_P_TY"].str.strip().replace(FIX_TYPE)
    for c in AMENITY_COLS:
        new[c] = pd.to_numeric(new[c], errors="coerce").fillna(0)
    new = new.rename(columns=AMENITY_COLS)
    amen = list(AMENITY_COLS.values())

    inv = old[~old["park_name"].isin(REMOVE)][["park_name", "p_type", "geometry"]]
    inv = pd.concat([inv, new[new["park_name"].isin(ADD_FROM_NEW)][["park_name", "p_type", "geometry"]]],
                    ignore_index=True)
    inv = gpd.GeoDataFrame(inv, crs=old.crs).to_crs(C.ANALYSIS_CRS)
    inv["park_acres"] = inv.area / 4046.856

    # amenities by name
    inv = inv.merge(new[["park_name"] + amen], on="park_name", how="left")
    # Eden Greenway: split the merged 9/20 record across 3/18 segments by area
    eg = new.loc[new["park_name"] == "Eden Greenway", amen]
    seg = inv["park_name"].str.match(r"Eden Greenway \d+")
    if len(eg) and seg.any():
        w = inv.loc[seg, "park_acres"] / inv.loc[seg, "park_acres"].sum()
        for c in amen:
            inv.loc[seg, c] = w.to_numpy() * eg[c].iloc[0]
    inv["has_amenity_data"] = inv[amen].notna().all(axis=1)

    inv = inv[["park_name", "p_type", "park_acres"] + amen + ["has_amenity_data", "geometry"]] \
        .sort_values("park_name").reset_index(drop=True)
    out = PARKS_DIR / "HARD_Parks_inventory.gpkg"
    inv.to_file(out, driver="GPKG")
    print(f"inventory: {len(inv)} parks -> {out.name}")
    print(f"  removed: {', '.join(REMOVE)}")
    print(f"  added:   {', '.join(ADD_FROM_NEW)}")
    print(f"  without amenity data: {', '.join(inv.loc[~inv.has_amenity_data, 'park_name']) or 'none'}")
    print(inv["p_type"].value_counts().to_string())


if __name__ == "__main__":
    main()
