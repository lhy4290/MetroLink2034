"""Assemble the study network from frozen data: zones, bus stops, stations, walking distances and trips."""
import json
from collections import defaultdict
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import MultiPoint

from metrolink.routing import MAX_SNAP_M, STATION_RADIUS_M, TRANSFER_WALK_M, Router, WalkNetwork, build_trips
from metrolink.transform import CORRIDORS, OUT, PILOT_TOWNS, TO_M, raw

# Straight-line speed between stops, km/h. Quartiles of predicted running times on 13 pilot buses,
# Tuesday 2026-12-29 14:48 (D009); see `calibrated_speeds`. Low and high are for sensitivity.
BUS_SPEED_KMH = {"low": 19.0, "base": 24.0, "high": 26.0}


def read_json(data_id, name, version=None):
    return json.loads((raw(data_id, version) / name).read_text(encoding="utf-8"))


def lonlat_xy(points):
    """EPSG:3826 coordinates of (lat, lon) pairs."""
    return [TO_M.transform(lon, lat) for lat, lon in points]


def stop_positions(stop_of_route):
    return {s["StopUID"]: TO_M.transform(s["StopPosition"]["PositionLon"], s["StopPosition"]["PositionLat"])
            for r in stop_of_route for s in r["Stops"]}


def calibrated_speeds(eta, stop_of_route, min_steps=8):
    """Straight-line km/h of each bus over consecutive stops with predicted arrivals."""
    order = {(r["SubRouteUID"], r["Direction"], s["StopSequence"]): s["StopUID"] for r in stop_of_route for s in r["Stops"]}
    xy = stop_positions(stop_of_route)
    seen = defaultdict(lambda: defaultdict(list))
    for e in eta:
        for q in e.get("Estimates") or []:
            if q.get("PlateNumb") and q.get("EstimateTime") is not None:
                seen[e["SubRouteUID"], e["Direction"], q["PlateNumb"]][e["StopSequence"]].append(q["EstimateTime"])
    rows = []
    for (route, direction, _), at in seen.items():
        at = {s: t[0] for s, t in at.items() if len(t) == 1 and (route, direction, s) in order}
        steps = [(s, s + 1) for s in at if s + 1 in at]
        metres = sum(np.hypot(*np.subtract(xy[order[route, direction, a]], xy[order[route, direction, b]])) for a, b in steps)
        seconds = sum(at[b] - at[a] for a, b in steps)
        if len(steps) >= min_steps and seconds > 0:
            rows.append((route, direction, len(steps), metres / seconds * 3.6))
    return pd.DataFrame(rows, columns=["route", "direction", "steps", "kmh"])


def stations_current(names=("krtc_station.json", "klrt_station.json")):
    """Operating metro and light-rail stations. Taiwan Railway stations are not part of the study network."""
    rows = [(s["StationID"], *TO_M.transform(s["StationPosition"]["PositionLon"], s["StationPosition"]["PositionLat"]))
            for n in names for s in read_json("D001", n)]
    return pd.DataFrame(rows, columns=["station_id", "x", "y"]).assign(status="operating")


@dataclass
class Network:
    zones: pd.DataFrame
    stations: pd.DataFrame
    stop_index: dict
    stop_xy: np.ndarray
    walk: WalkNetwork
    timetable: list
    stop_of_route: list
    zone_station: np.ndarray
    zone_stop: np.ndarray
    stop_station: np.ndarray
    stop_stop: np.ndarray

    def router(self, trips, walk_speed, open_stations):
        """`open_stations`: station ids open in the scenario."""
        cols = np.flatnonzero(self.stations.station_id.isin(open_stations))
        if len(cols) != len(set(open_stations)):
            raise ValueError("unknown station in scenario")
        return Router(self.zone_station, self.zone_stop, self.stop_station, self.stop_stop, trips, walk_speed, cols)


def assemble(zones, stations, elements, stop_of_route, timetable):
    """Walking distances for all zones and stations and for stops of timetabled routes that touch the network."""
    walk = WalkNetwork(elements)
    have = {(t["SubRouteUID"], t["Direction"]) for t in timetable}
    routes = [r for r in stop_of_route if (r["SubRouteUID"], r["Direction"]) in have
              and walk.tree.query(np.array(list(stop_positions([r]).values())))[0].min() <= MAX_SNAP_M]
    kept = {(r["SubRouteUID"], r["Direction"]) for r in routes}
    timetable = [t for t in timetable if (t["SubRouteUID"], t["Direction"]) in kept]
    xy = stop_positions(routes)
    index = {u: i for i, u in enumerate(sorted(xy))}
    stop_xy = np.array([xy[u] for u in sorted(xy)])
    z, s = zones[["x_3826", "y_3826"]].to_numpy(float), stations[["x", "y"]].to_numpy(float)
    return Network(zones, stations, index, stop_xy, walk, timetable, routes,
                   walk.distances(z, s, target_radius=STATION_RADIUS_M), walk.distances(z, stop_xy),
                   walk.distances(stop_xy, s, max_snap=MAX_SNAP_M, target_radius=STATION_RADIUS_M),
                   walk.distances(stop_xy, stop_xy, limit=TRANSFER_WALK_M, max_snap=MAX_SNAP_M))


STUDY_TOWNS = tuple(t for towns in CORRIDORS.values() for t in towns)


def routes_serving(towns):
    """(stop_of_route, timetable) limited to timetabled route-directions with a stop inside `towns`."""
    boundary = gpd.read_file("zip://" + str(raw("D006") / "msa_boundary_kaohsiung.zip"))
    area = boundary[boundary.TOWN.isin(towns)].union_all()
    timetable = [t for t in read_json("D002", "daily_timetable.json") if t["Timetables"]]
    have = {(t["SubRouteUID"], t["Direction"]) for t in timetable}
    routes = [r for r in read_json("D002", "stop_of_route.json") if (r["SubRouteUID"], r["Direction"]) in have
              and area.intersects(MultiPoint(list(stop_positions([r]).values())))]
    kept = {(r["SubRouteUID"], r["Direction"]) for r in routes}
    return routes, [t for t in timetable if (t["SubRouteUID"], t["Direction"]) in kept]


def pilot():
    """Network for the three pilot districts."""
    zones = pd.read_csv(OUT / "D006_pilot_zones.csv")
    future = pd.read_csv(OUT / "D003_future_stations_rk.csv").rename(columns={"x_3826": "x", "y_3826": "y"})
    stations = pd.concat([stations_current(), future[["station_id", "x", "y"]].assign(status="future")], ignore_index=True)
    return assemble(zones, stations, read_json("D004", "osm_highways.json", "D004_v0.1.0")["elements"],
                    read_json("D002", "stop_of_route.json"), read_json("D002", "daily_timetable.json"))


def insufficient_data(net, stop_of_route, reach_m=500):
    """Zones (bool) that can walk within `reach_m` only to stops of routes without a timetable (DEC004)."""
    kept = {(r["SubRouteUID"], r["Direction"]) for r in net.stop_of_route}
    others = [r for r in stop_of_route if (r["SubRouteUID"], r["Direction"]) not in kept]
    xy = {u: p for u, p in stop_positions(others).items() if u not in net.stop_index}
    points = np.array(list(xy.values()))
    points = points[net.walk.tree.query(points)[0] <= MAX_SNAP_M]
    near = net.walk.distances(net.zones[["x_3826", "y_3826"]].to_numpy(float), points, limit=reach_m)
    return np.isfinite(near).any(axis=1) & ~(net.zone_stop <= reach_m).any(axis=1)


def merge_elements(*parts):
    """Union of OSM extracts; an element present in several extracts is kept once."""
    return list({(e["type"], e["id"]): e for part in parts for e in part}.values())


def study():
    """Network for the nine districts of the three corridors, with all planned stations."""
    zones = pd.read_csv(OUT / "D006_study_zones.csv")
    planned = pd.concat([pd.read_csv(OUT / f"D003_future_stations_{k}.csv") for k in ("rk", "y_rl")])
    planned = planned.rename(columns={"x_3826": "x", "y_3826": "y"})[["station_id", "x", "y"]].assign(status="future")
    stop_of_route, timetable = routes_serving(STUDY_TOWNS)
    return assemble(zones, pd.concat([stations_current(), planned], ignore_index=True),
                    merge_elements(read_json("D004", "osm_highways.json", "D004_v0.1.0")["elements"],
                                   read_json("D004", "osm_highways_south.json", "D004_v0.2.0")["elements"]),
                    stop_of_route, timetable)


def trips_for(net, steps=None, speed=BUS_SPEED_KMH["base"], scale=1.0):
    """`steps` and `speed` as in `build_trips`; without them every step uses the real-time calibrated speed."""
    return build_trips(net.stop_of_route, net.timetable, speed, net.stop_index, net.stop_xy, steps, scale)
