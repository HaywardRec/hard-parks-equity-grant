"""Step 1: build network-based walk and drive sheds for every HARD park.

Uses OpenStreetMap streets via osmnx (free). For each park:
  1. entry points = street nodes within ENTRY_DIST_M of the park boundary
  2. shortest-path search out along the network until the time budget runs out
  3. WALK: shed polygon = reached streets buffered by SHED_BUFFER_M, unioned with
     the park itself, small interior holes filled
     DRIVE: each 2020 Census block is snapped to its nearest drivable street node;
     the shed is the union of blocks whose node can reach the park in time
     (much faster for large drive areas, and matches how people drive from home)

Outputs
  data/raw/osm/{walk,drive}.graphml      cached street networks
  data/interim/parks.gpkg                 131 dissolved park polygons
  data/interim/sheds.gpkg                 one layer per shed (walk10, walk20, drive10, drive20)
"""
import sys
import time
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
import shapely
from shapely.geometry import Polygon, MultiPolygon
from shapely.ops import substring

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C
from common import counties_intersecting, get_blocks

ox.settings.use_cache = True
ox.settings.cache_folder = str(C.RAW / "osm" / "cache")
ox.settings.log_console = False
ox.settings.requests_timeout = 600


def load_parks():
    """Park inventory from step 0 (one row per park, amenity acres included)."""
    parks = gpd.read_file(C.PARKS_SHP).to_crs(C.ANALYSIS_CRS)
    parks.to_file(C.INTERIM / "parks.gpkg", layer="parks", driver="GPKG")
    print(f"parks: {len(parks)}")
    return parks


def get_graph(mode, parks):
    path = C.RAW / "osm" / f"{mode}.graphml"
    if path.exists():
        print(f"loading cached {mode} graph")
        return ox.load_graphml(path)
    area = parks.union_all().convex_hull.buffer(C.GRAPH_BUFFER_M[mode])
    area_wgs = gpd.GeoSeries([area], crs=C.ANALYSIS_CRS).to_crs(4326).iloc[0]
    print(f"downloading {mode} network from OSM (first run only, can take several minutes)...")
    t = time.time()
    G = ox.graph_from_polygon(area_wgs, network_type=mode, simplify=True, retain_all=False)
    if mode == "drive":
        G = ox.add_edge_speeds(G)
        G = ox.add_edge_travel_times(G)
    G = ox.project_graph(G, to_crs=f"EPSG:{C.ANALYSIS_CRS}")
    ox.save_graphml(G, path)
    print(f"  {mode}: {len(G.nodes):,} nodes, {len(G.edges):,} edges ({time.time()-t:.0f}s)")
    return G


def prepare(mode, G):
    """Return (search graph, weight attr, budget per minute, nodes gdf, edges gdf)."""
    nodes, edges = ox.graph_to_gdfs(G)
    edges = edges.reset_index()
    if mode == "walk":
        weight = "length"                                   # meters
        per_min = C.WALK_SPEED_MPH * 1609.344 / 60          # meters per minute
        H = G
    else:
        weight = "tt"
        for u, v, k, d in G.edges(keys=True, data=True):
            d["tt"] = float(d["travel_time"]) / C.DRIVE_SPEED_FACTOR
        edges["tt"] = edges["travel_time"].astype(float) / C.DRIVE_SPEED_FACTOR
        per_min = 60.0                                      # seconds per minute
        H = G.reverse(copy=False)  # search *toward* the park: who can drive TO it
    edges["w"] = edges["length"].astype(float) if mode == "walk" else edges["tt"]
    return H, weight, per_min, nodes, edges


def entry_nodes(park_geom, nodes, sindex, dist):
    idx = sindex.query(park_geom.buffer(dist), predicate="intersects")
    if len(idx) == 0:   # fall back to the single nearest node
        idx = [sindex.nearest(park_geom.boundary)[1][0]]
    return list(nodes.index[idx])


def fill_holes(geom, max_area):
    def _fill(p):
        keep = [r for r in p.interiors if Polygon(r).area > max_area]
        return Polygon(p.exterior, keep)
    if isinstance(geom, Polygon):
        return _fill(geom)
    if isinstance(geom, MultiPolygon):
        return MultiPolygon([_fill(p) for p in geom.geoms])
    return geom


def build_shed(park_geom, sources, H, weight, cutoff, edges, mode):
    dist = nx.multi_source_dijkstra_path_length(H, sources, cutoff=cutoff, weight=weight)
    reached = np.fromiter(dist.keys(), dtype=edges["u"].dtype)
    u_in = edges["u"].isin(reached).to_numpy()
    v_in = edges["v"].isin(reached).to_numpy()
    full = edges.loc[u_in & v_in, "geometry"].to_list()

    partial = []
    if mode == "walk":
        # edges that leave the reached area: include the walkable portion
        for row in edges.loc[u_in & ~v_in, ["u", "w", "geometry"]].itertuples(index=False):
            rem = cutoff - dist[row.u]
            if rem > 0 and row.w > 0:
                partial.append(substring(row.geometry, 0, min(rem / row.w, 1.0), normalized=True))

    lines = shapely.MultiLineString([g for g in full + partial if g is not None and not g.is_empty])
    shed = shapely.buffer(lines, C.SHED_BUFFER_M[mode], quad_segs=4)
    shed = shapely.union(shed, park_geom)
    shed = fill_holes(shed, C.SHED_HOLE_FILL_M2[mode])
    return shed, len(reached)


def build_drive_sheds(parks, G, H, weight, per_min, names, entries, out):
    area = parks.union_all().convex_hull.buffer(C.GRAPH_BUFFER_M["drive"])
    fips, cnames = counties_intersecting(area)
    print(f"drive extent counties: {', '.join(cnames)}")
    blocks = get_blocks(fips)
    blocks = blocks[blocks.intersects(area)].reset_index(drop=True)
    pts = blocks.representative_point()
    blocks["node"] = ox.distance.nearest_nodes(G, pts.x.to_numpy(), pts.y.to_numpy())
    print(f"  {len(blocks):,} blocks snapped to drive network")
    bgeoms = blocks.geometry.to_numpy()
    bnode = blocks["node"].to_numpy()
    for name in names:
        minutes = C.SHEDS[name][1]
        cutoff = minutes * per_min
        t = time.time()
        rows = []
        for r in parks.itertuples():
            dist = nx.multi_source_dijkstra_path_length(H, entries[r.park_name], cutoff=cutoff, weight=weight)
            hit = np.isin(bnode, np.fromiter(dist.keys(), dtype=bnode.dtype))
            geom = shapely.coverage_union_all(bgeoms[hit]) if hit.any() else shapely.Polygon()
            geom = shapely.make_valid(fill_holes(shapely.union(shapely.make_valid(geom), r.geometry),
                                                 C.SHED_HOLE_FILL_M2["drive"]))
            rows.append({"park_name": r.park_name, "p_type": r.p_type, "shed": name,
                         "mode": "drive", "minutes": minutes,
                         "entry_nodes": len(entries[r.park_name]),
                         "nodes_reached": len(dist), "geometry": geom})
        gdf = gpd.GeoDataFrame(rows, crs=C.ANALYSIS_CRS)
        gdf["shed_acres"] = gdf.area / 4046.856
        edge_hits = gdf.intersects(area.exterior.buffer(500)).sum()
        gdf.to_file(out, layer=name, driver="GPKG")
        print(f"  {name}: {len(gdf)} sheds, median {gdf.shed_acres.median():,.0f} ac "
              f"(min {gdf.shed_acres.min():,.0f}, max {gdf.shed_acres.max():,.0f}) "
              f"[{time.time()-t:.0f}s]; sheds reaching network edge: {edge_hits}")


def main(only=None):
    parks = load_parks()
    out = C.INTERIM / "sheds.gpkg"
    for mode in ("walk", "drive"):
        names = [n for n, (m, _) in C.SHEDS.items() if m == mode and (only is None or n in only)]
        if not names:
            continue
        G = get_graph(mode, parks)
        H, weight, per_min, nodes, edges = prepare(mode, G)
        sindex = nodes.sindex
        entries = {r.park_name: entry_nodes(r.geometry, nodes, sindex, C.ENTRY_DIST_M[mode])
                   for r in parks.itertuples()}
        if mode == "drive":
            build_drive_sheds(parks, G, H, weight, per_min, names, entries, out)
            continue
        for name in names:
            minutes = C.SHEDS[name][1]
            cutoff = minutes * per_min
            t = time.time()
            rows = []
            for r in parks.itertuples():
                geom, n_reached = build_shed(r.geometry, entries[r.park_name], H, weight,
                                             cutoff, edges, mode)
                rows.append({"park_name": r.park_name, "p_type": r.p_type, "shed": name,
                             "mode": mode, "minutes": minutes,
                             "entry_nodes": len(entries[r.park_name]),
                             "nodes_reached": n_reached, "geometry": geom})
            gdf = gpd.GeoDataFrame(rows, crs=C.ANALYSIS_CRS)
            gdf["shed_acres"] = gdf.area / 4046.856
            gdf.to_file(out, layer=name, driver="GPKG")
            print(f"  {name}: {len(gdf)} sheds, median {gdf.shed_acres.median():,.0f} ac "
                  f"(min {gdf.shed_acres.min():,.0f}, max {gdf.shed_acres.max():,.0f}) "
                  f"[{time.time()-t:.0f}s]")
    print(f"wrote {out}")


if __name__ == "__main__":
    main(only=sys.argv[1:] or None)
