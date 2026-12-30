"""P02 feasibility checks on raw snapshots; writes docs/evidence/P02_feasibility.json."""
import json
from collections import Counter
from datetime import date

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from shapely.geometry import Point

from metrolink.registry import ROOT
from metrolink.routing import EXCLUDED
from metrolink.transform import CORRIDORS, OUT, PILOT_TOWNS, TO_M, raw

# Versions this phase was accepted with; later versions of the same data belong to P03.
VERSIONS = {"D003": "D003_v0.1.0", "D004": "D004_v0.1.0"}


def load(data_id, name):
    return json.loads((raw(data_id, VERSIONS.get(data_id)) / name).read_text(encoding="utf-8"))


def pilot_zones():
    z = gpd.read_file("zip://" + str(raw("D006") / "msa_boundary_kaohsiung.zip"))
    return z[z.TOWN.isin(PILOT_TOWNS)]


def timetable_coverage(routes, timetable, inside):
    """Share of pilot route-directions with a timetable, and what that timetable contains."""
    key = lambda x: (x["SubRouteUID"], x["Direction"])
    pilot = {key(r) for r in routes if any(inside(s["StopPosition"]) for s in r["Stops"])}
    have = {key(t) for t in timetable}
    trips = [t for x in timetable for t in x["Timetables"]]
    dates = sorted({x["BusDate"][:10] for x in timetable})
    return {
        "city_route_directions": len({key(r) for r in routes}),
        "city_with_timetable": len({key(r) for r in routes} & have),
        "pilot_route_directions": len(pilot),
        "pilot_with_timetable": len(pilot & have),
        "service_dates": dates,
        "weekday_dates": [d for d in dates if date.fromisoformat(d).weekday() < 5],
        "trips": len(trips),
        "stops_per_trip": dict(Counter(len(t["StopTimes"]) for t in trips)),
    }


def excluded_route_impact(routes, timetable, zones, inside, radii=(400, 500, 800)):
    """Who is near a stop only on routes without a timetable (straight-line distance).

    Those zones have unknown service, so they must not be counted as service gaps.
    """
    key = lambda x: (x["SubRouteUID"], x["Direction"])
    trips = {key(t): [x["StopTimes"][0]["DepartureTime"] for x in t["Timetables"]] for t in timetable if t["Timetables"]}
    kept, dropped, pilot = [], [], set()
    for r in routes:
        pts = [TO_M.transform(s["StopPosition"]["PositionLon"], s["StopPosition"]["PositionLat"]) for s in r["Stops"]]
        (kept if key(r) in trips else dropped).extend(pts)
        if any(inside(s["StopPosition"]) for s in r["Stops"]):
            pilot.add(key(r))
    xy = zones[["x_3826", "y_3826"]].to_numpy()
    d_kept, d_drop = (cKDTree(p).query(xy)[0] if p else np.full(len(xy), np.inf) for p in (kept, dropped))
    old, pop = zones["65plus"], zones["under65"] + zones["65plus"]
    result = {"population": int(pop.sum()), "population_65plus": int(old.sum())}
    for radius in radii:
        only = (d_kept > radius) & (d_drop <= radius)
        neither = (d_kept > radius) & (d_drop > radius)
        result[f"{radius}m"] = {
            "only_excluded_zones": int(only.sum()), "only_excluded_population": int(pop[only].sum()),
            "only_excluded_65plus": int(old[only].sum()), "no_stop_population": int(pop[neither].sum()),
        }
    have = [trips[k] for k in sorted(pilot & set(trips))]
    count = lambda lo, hi: [sum(lo <= x[:5] < hi for x in v) for v in have]
    windows = {"07-09": count("07:00", "09:00"), "13-15": count("13:00", "15:00")}
    result["pilot_first_stop_departures"] = {
        "route_directions": len(have), "median_per_day": float(np.median([len(v) for v in have])) if have else None,
        **{w: {"total": sum(c), "route_directions_with_any": sum(x > 0 for x in c)} for w, c in windows.items()},
    }
    return result


def corridor_summary(boundaries, population, routes, timetable):
    """Population and timetable coverage per corridor. Routes may serve several corridors."""
    key = lambda x: (x["SubRouteUID"], x["Direction"])
    have = {key(t) for t in timetable if t["Timetables"]}
    pts = pd.DataFrame([(key(r), *TO_M.transform(s["StopPosition"]["PositionLon"], s["StopPosition"]["PositionLat"]))
                        for r in routes for s in r["Stops"]], columns=["key", "x", "y"])
    pts = gpd.GeoDataFrame(pts, geometry=gpd.points_from_xy(pts.x, pts.y))
    result = {}
    for name, towns in CORRIDORS.items():
        z = boundaries[boundaries.TOWN.isin(towns)]
        p = population[population.zone_id.isin(z.CODEBASE)]
        dirs = set(pts[pts.within(z.union_all())].key)
        result[name] = {"towns": list(towns), "zones": len(p), "population": int((p["under65"] + p["65plus"]).sum()),
                        "65plus": int(p["65plus"].sum()), "route_directions": len(dirs), "with_timetable": len(dirs & have)}
    return result


def walk_network(elements, zones):
    nodes = {e["id"]: TO_M.transform(e["lon"], e["lat"]) for e in elements if e["type"] == "node"}
    g = nx.Graph()
    for w in elements:
        t = w.get("tags", {})
        if w["type"] != "way" or t.get("highway") in EXCLUDED or t.get("foot") == "no":
            continue
        if t.get("access") in ("private", "no") and t.get("foot") not in ("yes", "designated", "permissive"):
            continue
        nx.add_path(g, w["nodes"])
    main = list(max(nx.connected_components(g), key=len))
    rp = zones.representative_point()
    dist = cKDTree([nodes[i] for i in main]).query(np.c_[rp.x, rp.y])[0]
    return {
        "nodes": len(g),
        "components": nx.number_connected_components(g),
        "main_component_share": round(len(main) / len(g), 4),
        "zones": len(dist),
        "zone_to_main_m": {"median": round(float(np.median(dist))), "p95": round(float(np.percentile(dist, 95))),
                           "max": round(float(dist.max()))},
        "zones_over_250m": int((dist > 250).sum()),
    }


def main():
    zones = pilot_zones()
    area = zones.union_all()
    inside = lambda p: area.contains(Point(TO_M.transform(p["PositionLon"], p["PositionLat"])))
    result = {
        "snapshots": {d: raw(d).name for d in ("D001", "D002", "D004", "D006")},
        "timetable": timetable_coverage(load("D002", "stop_of_route.json"), load("D002", "daily_timetable.json"), inside),
        "excluded_routes": excluded_route_impact(
            load("D002", "stop_of_route.json"), load("D002", "daily_timetable.json"),
            pd.read_csv(OUT / "D006_pilot_zones.csv"), inside),
        "corridors": corridor_summary(
            gpd.read_file("zip://" + str(raw("D006") / "msa_boundary_kaohsiung.zip")),
            pd.read_csv(OUT / "D005_population_kaohsiung.csv"),
            load("D002", "stop_of_route.json"), load("D002", "daily_timetable.json")),
        "schedule_endpoint_rows": len(load("D002", "schedule.json")),
        "operating_stations": {"KRTC": len(load("D001", "krtc_station.json")), "KLRT": len(load("D001", "klrt_station.json"))},
        "walk_network": walk_network(load("D004", "osm_highways.json")["elements"], zones),
    }
    out = ROOT / "docs" / "evidence" / "P02_feasibility.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
