"""Official stop-to-stop running times, taken from the TDX trip planner for one morning and one afternoon trip.

The published timetable gives only the first-stop departure. The planner returns the scheduled time at every
stop of the trips it recommends. It often recommends another route than the one asked for and uses older stop
names, so stops are matched by position and every bus covering a road section informs that section.
"""
import argparse
import json

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from metrolink import network
from metrolink.snapshot import TDX_API, fetch
from metrolink.transform import raw

DAY = "2027-01-02"        # a Saturday, like the frozen timetable
PAUSE_S = 12.5            # the planner allows five requests per minute
MATCH_M = 60.0            # same stop if the positions are this close
MAX_BETWEEN = 2           # extra stops another route may serve inside one section
PERIODS = {"am": 7.5 * 3600, "pm": 13.5 * 3600}


def seconds(hhmm):
    h, m = hhmm.split(":")[:2]
    return int(h) * 3600 + int(m) * 60


def planner_url(origin, destination, depart, top=5):
    """`origin` and `destination` are (lat, lon); `depart` is seconds after midnight."""
    (lat1, lon1), (lat2, lon2) = origin, destination
    h, m = divmod(int(depart) // 60, 60)
    return (f"{TDX_API}maas/routing?origin={lat1:.6f},{lon1:.6f}&destination={lat2:.6f},{lon2:.6f}&gc=1&top={top}"
            f"&transit=5&transfer_time=0,60&depart={DAY}T{h:02d}:{m:02d}:00"
            "&first_mile_mode=0&first_mile_time=30&last_mile_mode=0&last_mile_time=30")


def routes_with_trips(stop_of_route, timetable):
    """(key, name, ordered stops, first-stop departures) for every timetabled route-direction."""
    seq = {(r["SubRouteUID"], r["Direction"]): r for r in stop_of_route}
    for t in timetable:
        key = (t["SubRouteUID"], t["Direction"])
        if key in seq and t["Timetables"]:
            yield (key, seq[key]["SubRouteName"]["Zh_tw"], sorted(seq[key]["Stops"], key=lambda s: s["StopSequence"]),
                   sorted(seconds(x["StopTimes"][0]["DepartureTime"]) for x in t["Timetables"]))


def stops_xy(stops):
    return np.array(network.lonlat_xy([(s["StopPosition"]["PositionLat"], s["StopPosition"]["PositionLon"]) for s in stops]))


def selection(stop_of_route, timetable, known=None, share=0.8):
    """Route-directions worth a query: longest first, skipping those whose steps are mostly already covered.

    `known` is a `step_times` result; a route selected here is assumed to be covered in full.
    """
    chosen, legs = [], []
    routes = sorted(routes_with_trips(stop_of_route, timetable), key=lambda r: (-len(r[2]), r[0]))
    for key, _, stops, _ in routes:
        xy = stops_xy(stops)
        have = np.isfinite(np.vstack(list(known[key].values()))).any(axis=0) if known else np.zeros(len(xy) - 1, bool)
        covered = [h or any(section_seconds(q, np.arange(len(q)), a, b) is not None for q in legs)
                   for h, a, b in zip(have, xy, xy[1:])]
        if np.mean(covered) < share:
            chosen.append(key)
            legs.append(xy)
    return set(chosen)


def queries(stop_of_route, timetable, keys=None):
    """One morning and one afternoon trip per route-direction. Loops, which end near their start, are cut in two."""
    out = {}
    for (route, direction), _, stops, trips in routes_with_trips(stop_of_route, timetable):
        if keys is not None and (route, direction) not in keys:
            continue
        ends = stops_xy([stops[0], stops[-1]])
        parts = 2 if np.hypot(*(ends[0] - ends[1])) < 1500 else 1
        cuts = np.linspace(0, len(stops) - 1, parts + 1).round().astype(int)
        for period, centre in PERIODS.items():
            dep = min(trips, key=lambda x: abs(x - centre))
            at = lambda i: (stops[i]["StopPosition"]["PositionLat"], stops[i]["StopPosition"]["PositionLon"])
            for n, (a, b) in enumerate(zip(cuts, cuts[1:])):
                # Later pieces start when the bus could first be there (40 km/h in a straight line).
                far = np.hypot(*np.diff(np.array(network.lonlat_xy([at(i) for i in range(a + 1)])), axis=0).T).sum() if a else 0
                out[f"{route}_{direction}_{period}_{n}.json"] = planner_url(at(a), at(b), dep + far / (40 / 3.6) - 300)
    return out


def bus_legs(response):
    """(route name, stop positions in EPSG:3826, seconds after midnight) for every bus leg."""
    for r in (response.get("data") or {}).get("routes") or []:
        for s in r["sections"]:
            if s["type"] == "transit" and s["transport"].get("mode") == "Bus":
                points = [s["departure"], *(x["departure"] for x in s.get("intermediateStops") or []), s["arrival"]]
                yield (s["transport"].get("shortName"),
                       np.array(network.lonlat_xy([(p["place"]["location"]["lat"], p["place"]["location"]["lng"]) for p in points])),
                       np.array([(pd.Timestamp(p["time"]) - pd.Timestamp(DAY)).total_seconds() for p in points]))


def section_seconds(leg_xy, leg_t, a, b):
    """Running time from point `a` to point `b` on one leg, or None if it does not serve them in that order, close together."""
    at_a = np.flatnonzero(np.hypot(*(leg_xy - a).T) <= MATCH_M)
    at_b = np.flatnonzero(np.hypot(*(leg_xy - b).T) <= MATCH_M)
    pairs = [(j - i, i, j) for i in at_a for j in at_b if 0 < j - i <= MAX_BETWEEN + 1]
    if not pairs:
        return None
    _, i, j = min(pairs)
    return float(leg_t[j] - leg_t[i])


def step_times(stop_of_route, timetable, responses):
    """{(route, direction): {period: seconds for each stop-to-stop step, nan where unknown}}.

    `responses` maps "<route>_<direction>_<period>_<n>.json" to planner responses. Each value is the median
    over distinct buses, so a trip returned by several queries counts once.
    """
    legs = {p: {} for p in PERIODS}
    for file, j in responses.items():
        for name, xy, t in bus_legs(j):
            legs[file.split("_")[2]][name, t[0], tuple(xy[0].round())] = (xy, t)
    # Index of all leg stops, so that each step is compared only with buses calling near its first stop.
    index = {}
    for period, found in legs.items():
        found = list(found.values())
        owner = np.repeat(np.arange(len(found)), [len(t) for _, t in found])
        index[period] = found, owner, cKDTree(np.vstack([xy for xy, _ in found])) if found else None
    out = {}
    for key, _, stops, _ in routes_with_trips(stop_of_route, timetable):
        xy = stops_xy(stops)
        out[key] = {}
        for period, (found, owner, tree) in index.items():
            steps = []
            for a, b in zip(xy, xy[1:]):
                near = np.unique(owner[tree.query_ball_point(a, MATCH_M)]) if found else []
                values = [v for v in (section_seconds(*found[i], a, b) for i in near) if v is not None]
                steps.append(np.median(values) if values else np.nan)
            out[key][period] = np.array(steps)
    return out


def route_speeds(stop_of_route, timetable, steps, min_share=0.3):
    """{(route, direction): km/h} for steps without a time: the route's own known steps, else all known steps."""
    metres, secs, share = {}, {}, {}
    for key, _, stops, _ in routes_with_trips(stop_of_route, timetable):
        d = np.hypot(*np.diff(stops_xy(stops), axis=0).T)
        am, pm = steps[key]["am"], steps[key]["pm"]
        t = np.where(np.isfinite(am), am, pm)
        ok = np.isfinite(t)
        metres[key], secs[key], share[key] = d[ok].sum(), t[ok].sum(), ok.mean()
    overall = sum(metres.values()) / sum(secs.values()) * 3.6
    return {k: metres[k] / secs[k] * 3.6 if share[k] >= min_share and secs[k] > 0 else overall for k in metres}


def official_trips(net, versions, scales=(1.0,)):
    """Trips of `net` timed with the running times in the named D011 dataset versions; one list per scale."""
    steps = step_times(net.stop_of_route, net.timetable, load(versions))
    speeds = route_speeds(net.stop_of_route, net.timetable, steps)
    return [network.trips_for(net, steps, speeds, s) for s in scales]


def load(versions):
    """{file name: response} of the named D011 dataset versions."""
    return {p.name: json.loads(p.read_text(encoding="utf-8")) for v in versions
            for p in raw("D011", v).glob("*_*_*.json")}


if __name__ == "__main__":
    a = argparse.ArgumentParser(description="Download planner responses for running times (D011).")
    a.add_argument("--known", nargs="*", default=[], help="D011 dataset_versions already held; covered routes are skipped")
    a.add_argument("--periods", nargs="+", choices=PERIODS, default=list(PERIODS))
    args = a.parse_args()
    routes = network.routes_serving(network.STUDY_TOWNS)
    keys = selection(*routes, step_times(*routes, load(args.known)) if args.known else None)
    q = {name: url for name, url in queries(*routes, keys).items() if name.split("_")[2] in args.periods}
    print(len(q), "queries", flush=True)
    path, m = fetch("D011", q, pause=PAUSE_S)
    print(path.parent.name, "complete" if m["complete"] else [f["file"] for f in m["files"] if "error" in f])
