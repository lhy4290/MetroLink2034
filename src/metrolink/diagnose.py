"""Why model and planner differ (added after the formal OD result was seen; does not replace it).

Same bus: every bus leg in the D010 responses on a modelled route is compared with the model trip of that route
nearest in time at the boarding stop. Walking: pedestrian legs from the origin to a stop are compared with the
model's street distance.
"""
import argparse
import json

import numpy as np

from metrolink import network, runtimes
from metrolink.registry import ROOT
from metrolink.runtimes import MATCH_M, bus_legs
from metrolink.transform import raw


def same_bus(trips, stop_xy, legs):
    """(boarding time, riding time) differences in minutes, model minus planner, per distinct leg; and legs not found."""
    by_route = {}
    for t in trips:
        by_route.setdefault(t.route, []).append(t)
    out, missing = [], 0
    for name, xy, t in legs:
        found = []
        for trip in by_route[name]:
            p = stop_xy[trip.stops]
            on = np.flatnonzero(np.hypot(*(p - xy[0]).T) <= MATCH_M)
            off = np.flatnonzero(np.hypot(*(p - xy[-1]).T) <= MATCH_M)
            found += [(trip.times[a] - t[0], (trip.times[b] - trip.times[a]) - (t[-1] - t[0])) for a in on for b in off if b > a]
        if found:
            out.append(min(found, key=lambda f: abs(f[0])))
        else:
            missing += 1
    return np.array(out) / 60, missing


def access_walks(net, responses):
    """(planner metres, model metres) of distinct walks from an origin zone to its boarding stop."""
    row, seen = {z: i for i, z in enumerate(net.zones.zone_id)}, {}
    for file, j in responses.items():
        for r in (j.get("data") or {}).get("routes") or []:
            s = r["sections"][0]
            if s["type"] != "pedestrian" or not s["arrival"]["place"].get("name"):
                continue
            loc = s["arrival"]["place"]["location"]
            xy = np.array(network.lonlat_xy([(loc["lat"], loc["lng"])]))
            zone = file.split("_")[0]
            z = net.zones.loc[[row[zone]], ["x_3826", "y_3826"]].to_numpy(float)
            seen[zone, tuple(xy[0].round())] = (s["travelSummary"]["length"], net.walk.distances(z, xy)[0, 0])
    return np.array(list(seen.values()))


def spread(x):
    return {"n": len(x), "median": round(float(np.median(x)), 2), "median_abs": round(float(np.median(np.abs(x))), 2),
            "p90_abs": round(float(np.percentile(np.abs(x), 90)), 2)}


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--reference", required=True)
    a.add_argument("--runtimes", nargs="+", required=True)
    a.add_argument("--out", default="P03_od_diagnosis.json")
    args = a.parse_args()
    net = network.study()
    trips, = runtimes.official_trips(net, args.runtimes)
    responses = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in raw("D010", args.reference).glob("*_*_*.json")}
    modelled = {t.route for t in trips}
    legs = {(n, t[0], tuple(xy[0].round())): (n, xy, t) for j in responses.values() for n, xy, t in bus_legs(j)}
    ours = [v for v in legs.values() if v[0] in modelled]
    diff, missing = same_bus(trips, net.stop_xy, ours)
    walks = access_walks(net, responses)
    ok = np.isfinite(walks[:, 1])
    result = {"status": "diagnostic added after the formal result", "bus_legs": len(legs), "on_modelled_routes": len(ours),
              "stops_not_matched": missing, "boarding_time_diff_min": spread(diff[:, 0]), "riding_time_diff_min": spread(diff[:, 1]),
              "boarding_within_5_min": int((np.abs(diff[:, 0]) <= 5).sum()), "walks_unreachable_in_model": int((~ok).sum()),
              "walk_diff_m": spread(walks[ok, 1] - walks[ok, 0]), "walk_total_ratio": round(float(walks[ok, 1].sum() / walks[ok, 0].sum()), 3)}
    path = ROOT / "docs" / "evidence" / args.out
    path.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=1))
