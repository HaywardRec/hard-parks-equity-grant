"""Helpers shared by pipeline steps."""
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pygris

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config as C

BLOCKS_PATH = C.RAW / "census" / "blocks_2020.gpkg"


def counties_intersecting(geom):
    """County FIPS codes (CA) intersecting a geometry in ANALYSIS_CRS."""
    cty = pygris.counties(state="CA", cb=True, year=2020, cache=True).to_crs(C.ANALYSIS_CRS)
    hit = cty[cty.intersects(geom)]
    return sorted(hit["COUNTYFP"].tolist()), hit["NAME"].tolist()


def get_blocks(county_fips):
    """2020 Census blocks (TIGER tabblock20, with POP20) for the given counties, cached."""
    BLOCKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    have = None
    if BLOCKS_PATH.exists():
        have = gpd.read_file(BLOCKS_PATH)
        if set(county_fips) <= set(have["COUNTYFP20"].unique()):
            return have
    parts = [have] if have is not None else []
    done = set(have["COUNTYFP20"].unique()) if have is not None else set()
    for c in county_fips:
        if c in done:
            continue
        print(f"  downloading 2020 blocks for county {c}...")
        g = pygris.blocks(state="06", county=c, year=2020, cache=True).to_crs(C.ANALYSIS_CRS)
        g = g[["GEOID20", "COUNTYFP20", "POP20", "HOUSING20", "ALAND20", "geometry"]]
        g["bg_geoid"] = g["GEOID20"].str[:12]
        parts.append(g)
    b = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs=C.ANALYSIS_CRS)
    b.to_file(BLOCKS_PATH, driver="GPKG")
    print(f"blocks: {len(b):,} ({int(b.POP20.sum()):,} people)")
    return b


def get_cff_parks():
    """Community FactFinder park holdings near HARD (all agencies/access types), cached."""
    if C.CFF_PARKS_REGION.exists():
        return gpd.read_file(C.CFF_PARKS_REGION)
    parks = gpd.read_file(C.PARKS_SHP).to_crs(C.ANALYSIS_CRS)
    area = parks.union_all().convex_hull.buffer(C.GRAPH_BUFFER_M["drive"] + 5_000)
    area_cff = gpd.GeoSeries([area], crs=C.ANALYSIS_CRS).to_crs(3310).iloc[0]
    cff = gpd.read_file(C.CFF_PARKS_SHP, engine="pyogrio", bbox=area_cff.bounds,
                        columns=["unit_id", "unit_name", "agncy_name", "agncy_lev",
                                 "access_typ", "spec_use", "city", "county", "acres"])
    cff["geometry"] = cff.geometry.make_valid()
    cff = cff.to_crs(C.ANALYSIS_CRS)
    cff = cff[cff.intersects(area)].reset_index(drop=True)
    cff.to_file(C.CFF_PARKS_REGION, driver="GPKG")
    print(f"CFF park holdings in study region: {len(cff):,}")
    return cff
