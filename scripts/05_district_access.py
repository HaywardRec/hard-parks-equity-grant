"""Step 5: district-wide walk access to parks + block-group park need (TPL ParkServe-style).

For every populated 2020 Census block in the HARD district: what is the walking distance
along the street network to the nearest park? One multi-source search from the entry
points of ALL parks at once gives each street node its distance to the nearest park; a
block's distance = straight line from the block to its nearest street node + that node's
network distance. A block is "served" if that is within a 10- (or 20-) minute walk.

Park sets compared
  any_provider : HARD parks (excluding School Recreation Sites, mostly closed to the
                 public -- except El Rancho Verde Park) + every non-HARD Community FactFinder holding (EBRPD, cities,
                 county, flood control, ...). Main measure.
  hard_only    : HARD parks, excluding School Recreation Sites
  hard_all     : all HARD parks including School Recreation Sites

Park need (TPL approach) for block groups where >= 25% of residents lack a 10-min walk to
any_provider parks: rank density of unserved people, children, households < 75% AMI and
people of color; average the percentile ranks; split into Moderate / High / Very high.

Outputs
  outputs/district_access_summary.json
  outputs/park_need_blockgroups.gpkg
  outputs/block_access.gpkg   (block-level, for mapping gaps)
"""
import importlib
import json
import sys
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C
from common import get_cff_parks

agg = importlib.import_module("03_aggregate")
sheds = importlib.import_module("01_build_sheds")

ACRE = 4046.856
EXCLUDE_P_TYPES = ["School Recreation Site"]      # mostly closed to the public
KEEP_ANYWAY = ["El Rancho Verde Park"]            # school site that is open as a park
UNSERVED_MIN = 0.25
LABEL_SERVED = "Mostly served (75%+ within 10-min walk)"
RACE_GROUPS = {"hispanic": "pop_hisp", "asian_nh": "pop_nh_asian", "white_nh": "pop_nh_white",
               "black_nh": "pop_nh_black", "two_plus_nh": "pop_nh_two_plus",
               "pacific_islander_nh": "pop_nh_nhpi", "aian_nh": "pop_nh_aian",
               "some_other_nh": "pop_nh_some_other", "people_of_color": "pop_poc"}


def nearest_park_distance(G, nodes, sindex, park_geoms):
    entries = set()
    for g in park_geoms:
        entries.update(sheds.entry_nodes(g, nodes, sindex, C.ENTRY_DIST_M["walk"]))
    return nx.multi_source_dijkstra_path_length(G, entries, weight="length")


def main():
    walk_m_per_min = C.WALK_SPEED_MPH * 1609.344 / 60
    parks = gpd.read_file(C.INTERIM / "parks.gpkg")
    is_excl = parks["p_type"].isin(EXCLUDE_P_TYPES) & ~parks["park_name"].isin(KEEP_ANYWAY)
    excluded = parks[is_excl]
    hard_open = parks[~is_excl]
    cff = get_cff_parks()
    other = cff[cff["agncy_name"] != "Hayward Area Recreation and Park District"]
    boundary = gpd.read_file(C.BOUNDARY_SHP).to_crs(C.ANALYSIS_CRS).union_all()
    other = other[other.intersects(boundary.buffer(2 * 1609))]   # within 2 mi of the district

    print("loading walk network...")
    G = ox.load_graphml(C.RAW / "osm" / "walk.graphml")
    nodes = ox.graph_to_gdfs(G, edges=False)
    sindex = nodes.sindex

    park_sets = {
        "any_provider": list(hard_open.geometry) + list(other.geometry),
        "hard_only": list(hard_open.geometry),
        "hard_all": list(parks.geometry),
    }
    blocks = agg.load_blocks()
    blocks = blocks[blocks.representative_point().within(boundary)].reset_index(drop=True)
    pts = blocks.representative_point()
    bnode, bdist = ox.distance.nearest_nodes(G, pts.x.to_numpy(), pts.y.to_numpy(), return_dist=True)

    summary = {"district_population": int(round(blocks["pop"].sum())),
               "excluded_from_access": sorted(excluded["park_name"]),
               "non_hard_holdings_counted": int(len(other)),
               "non_hard_providers": other["agncy_name"].value_counts().to_dict()}
    for name, geoms in park_sets.items():
        d = nearest_park_distance(G, nodes, sindex, geoms)
        walk_min = (np.array([d.get(n, np.inf) for n in bnode]) + bdist) / walk_m_per_min
        # blocks whose center is inside a park are served
        in_park = pts.within(gpd.GeoSeries(geoms, crs=C.ANALYSIS_CRS).union_all())
        walk_min[in_park.to_numpy()] = 0
        blocks[f"walk_min_{name}"] = walk_min
        for m in (10, 20):
            share = float(blocks.loc[walk_min <= m, "pop"].sum() / blocks["pop"].sum())
            summary[f"pct_pop_within_{m}min_walk_{name}"] = round(share, 4)
        if name == "any_provider":
            near = walk_min <= 10
            summary["race_ethnicity"] = {
                g: {"district_share": round(float(blocks[c].sum() / blocks["pop"].sum()), 4),
                    "pct_within_10min_walk": round(float(blocks.loc[near, c].sum() / blocks[c].sum()), 4)}
                for g, c in RACE_GROUPS.items()}
        print(f"  {name:13s}: {summary[f'pct_pop_within_10min_walk_{name}']:.1%} within 10 min, "
              f"{summary[f'pct_pop_within_20min_walk_{name}']:.1%} within 20 min")

    # ---- block-group park need (any_provider, 10-min walk)
    unserved = (blocks["walk_min_any_provider"] > 10).astype(float)
    g = pd.DataFrame({"bg_geoid": blocks["bg_geoid"], "pop": blocks["pop"],
                      "unserved_pop": blocks["pop"] * unserved,
                      "unserved_u18": blocks["pop_u18"] * unserved,
                      "unserved_lowinc_hh": blocks["hh_below_75ami"] * unserved,
                      "unserved_poc": blocks["pop_poc"] * unserved,
                      "unserved_acres": blocks["ALAND20"] * unserved / ACRE,
                      "pop_poc": blocks["pop_poc"], "pop_hisp": blocks["pop_hisp"],
                      "pop_nh_asian": blocks["pop_nh_asian"], "pop_nh_white": blocks["pop_nh_white"],
                      "pop_nh_black": blocks["pop_nh_black"]}).groupby("bg_geoid").sum()
    g["pct_unserved"] = g["unserved_pop"] / g["pop"].replace(0, np.nan)
    for c, s in [("pop_poc", "poc_share"), ("pop_hisp", "hispanic_share"), ("pop_nh_asian", "asian_nh_share"),
                 ("pop_nh_white", "white_nh_share"), ("pop_nh_black", "black_nh_share")]:
        g[s] = g[c] / g["pop"].replace(0, np.nan)
    need = g[g["pct_unserved"] >= UNSERVED_MIN].copy()
    for k in ("unserved_pop", "unserved_u18", "unserved_lowinc_hh", "unserved_poc"):
        need[k + "_pctl"] = (need[k] / need["unserved_acres"].replace(0, np.nan)).rank(pct=True)
    need["park_need_score"] = need[[c for c in need if c.endswith("_pctl")]].mean(axis=1)
    need["park_need"] = pd.qcut(need["park_need_score"], 3, labels=["Moderate", "High", "Very high"])
    g = g.join(need[["park_need_score", "park_need"]])
    g["park_need"] = g["park_need"].cat.add_categories(LABEL_SERVED).fillna(LABEL_SERVED)
    bgs = blocks.dissolve(by="bg_geoid")[["geometry"]].join(g).reset_index()
    bgs.to_file(C.OUTPUTS / "park_need_blockgroups.gpkg", driver="GPKG")
    summary["park_need_block_groups"] = bgs["park_need"].value_counts().to_dict()
    summary["park_need_unserved_pop"] = bgs.groupby("park_need", observed=True)["unserved_pop"].sum().round(0).to_dict()

    keep = ["GEOID20", "bg_geoid", "pop"] + [c for c in blocks if c.startswith("walk_min_")] + ["geometry"]
    blocks[keep].to_file(C.OUTPUTS / "block_access.gpkg", driver="GPKG")
    (C.OUTPUTS / "district_access_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k != "non_hard_providers"}, indent=2, default=str))


if __name__ == "__main__":
    main()
