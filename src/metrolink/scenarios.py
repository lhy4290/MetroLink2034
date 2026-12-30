"""Rail and bus states of the approved scenarios (DEC006) and the checks that they really differ.

Run as a script to write docs/evidence/P03_scenario_checks.json. The numbers there test the set-up on the
current data; they are not research results.
"""
import argparse
import json
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from metrolink import network, runtimes
from metrolink.registry import ROOT
from metrolink.routing import Trip, summarise
from metrolink.transform import CORRIDORS

WALK_M_S = 1.0
WINDOWS = {"am": (7 * 3600, 9 * 3600), "pm": (13 * 3600, 15 * 3600)}
STEP_S = 15 * 60
THRESHOLD_S = 15 * 60


@dataclass(frozen=True)
class Scenario:
    rk_end: int             # last open station of the Gangshan-Luzhu line: 1, 6 or 8
    yellow: bool
    linyuan: bool
    headway: float = 1.0    # stretch of existing bus headways


SCENARIOS = {
    "N0": Scenario(1, False, False), "N1": Scenario(8, True, True), "N2": Scenario(8, False, True),
    "N3": Scenario(6, True, True), "N4": Scenario(8, True, False), "H01": Scenario(1, True, True),
    "H02": Scenario(8, True, True, 1.25), "H03": Scenario(8, False, False), "H05": Scenario(6, False, False)}
# H04 has the network of N1 and changes one corridor's population weight at a time.
H04_WEIGHTS = [{c: f} for c in CORRIDORS for f in (0.9, 1.1)]


def open_stations(stations, s):
    """Station ids open in scenario `s`: everything operating today plus the lines it opens."""
    future = {f"RK{i}" for i in range(2, s.rk_end + 1)}
    ids = stations.station_id[stations.status == "future"]
    if s.yellow:
        future |= set(ids[ids.str.startswith("Y")])
    if s.linyuan:
        future |= set(ids[ids.str.startswith("RL")])
    if not future <= set(ids):
        raise ValueError(f"stations not located: {sorted(future - set(ids))}")
    return sorted(set(stations.station_id[stations.status == "operating"]) | future)


def stretch_headways(trips, factor):
    """First trip of each route-direction fixed, later gaps multiplied, trips after the original last one dropped."""
    groups = defaultdict(list)
    for t in trips:
        groups[t.route, t.stops.tobytes()].append(t)
    out = []
    for g in groups.values():
        g = sorted(g, key=lambda t: t.times[0])
        first, last = g[0].times[0], g[-1].times[0]
        for t in g:
            start = first + (t.times[0] - first) * factor
            if start <= last:
                out.append(Trip(t.route, t.stops, t.times - t.times[0] + start))
    return out


def departures(window):
    lo, hi = WINDOWS[window]
    return np.arange(lo, hi, STEP_S)


def window_times(router):
    """{window: zones x departures seconds}."""
    return {w: np.column_stack([router.travel_seconds(d) for d in departures(w)]) for w in WINDOWS}


def gap(times, population):
    """People whose median travel time over a window exceeds the threshold (unreachable included)."""
    return int(population[summarise(times)[0] > THRESHOLD_S].sum())


def model_coverage(net, trips, s):
    """People counted as covered in scenario `s` by M0 (straight line), M1 (street walking) and M2 (walking + bus)."""
    people = (net.zones["under65"] + net.zones["65plus"]).to_numpy()
    ids = open_stations(net.stations, s)
    st = net.stations[net.stations.station_id.isin(ids)][["x", "y"]].to_numpy()
    line = cKDTree(st).query(net.zones[["x_3826", "y_3826"]])[0]
    router = net.router(trips, WALK_M_S, ids)
    out = {"M0_500m": line <= 500, "M0_equal_time": line <= WALK_M_S * THRESHOLD_S, "M1": router.direct <= THRESHOLD_S}
    out |= {f"M2_{w}": summarise(t)[0] <= THRESHOLD_S for w, t in window_times(router).items()}
    if (out["M1"] & ~out["M2_am"]).any() or (out["M1"] & ~out["M0_equal_time"]).any():
        raise ValueError("M1 must lie between M0 at equal time and M2")
    return {k: int(people[v].sum()) for k, v in out.items()}


def checks(net, trips):
    zones, town_corridor = net.zones, net.zones.corridor.to_numpy()
    people = (zones["under65"] + zones["65plus"]).to_numpy()
    median, out = {}, {"stations_open": {}, "median_over_15min_people": {}, "unreachable_people": {}}
    for k, s in SCENARIOS.items():
        ids = open_stations(net.stations, s)
        t = window_times(net.router(stretch_headways(trips, s.headway) if s.headway != 1 else trips, WALK_M_S, ids))
        median[k] = {w: summarise(x)[0] for w, x in t.items()}
        out["stations_open"][k] = len(ids)
        out["median_over_15min_people"][k] = {w: {c: gap(x[town_corridor == c], people[town_corridor == c]) for c in CORRIDORS} for w, x in t.items()}
        out["unreachable_people"][k] = {w: int(people[np.isinf(m)].sum()) for w, m in median[k].items()}
    same = lambda a, b: np.isclose(a, b, atol=0.5) | (np.isinf(a) & np.isinf(b))
    # Zones whose median differs from N1 in either window, per corridor: which line matters where.
    out["zones_changed_from_N1"] = {k: {c: int(sum((~(same(m["am"], median["N1"]["am"]) & same(m["pm"], median["N1"]["pm"])))[town_corridor == c]))
                                        for c in CORRIDORS} for k, m in median.items() if k != "N1"}
    # More open stations can only shorten trips. H02 is left out: moved departures can also help some zones.
    same_bus = [k for k in SCENARIOS if k != "H02"]
    order = [("N0", k) for k in same_bus if k != "N0"] + [(k, "N1") for k in same_bus if k != "N1"]
    out["monotonicity_violations"] = {f"{a}->{b}": int(sum((median[b][w] > median[a][w] + 0.5).sum() for w in WINDOWS)) for a, b in order}
    # If corridors are independent, a joint delay equals the per-zone maximum of the single delays.
    joint = {"H03": ("N2", "N4"), "H05": ("N2", "N3", "N4")}
    out["zones_where_joint_delay_differs_from_single_delays"] = {
        h: int(sum((~same(median[h][w], np.max([median[p][w] for p in parts], axis=0))).sum() for w in WINDOWS)) for h, parts in joint.items()}
    return out


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--runtimes", nargs="+", required=True, help="D011 dataset_versions")
    args = a.parse_args()
    net = network.study()
    trips, faster, slower = runtimes.official_trips(net, args.runtimes, (1.0, 0.9, 1.1))
    lacking = network.insufficient_data(net, network.read_json("D002", "stop_of_route.json"))
    result = {"status": "set-up checks, not research results", "walk_m_s": WALK_M_S, "zones": len(net.zones), **checks(net, trips),
              "people_within_15min_by_model": {
                  f"{k}|running time x{f}": model_coverage(net, t, SCENARIOS[k])
                  for k in ("N0", "N1") for f, t in ((0.9, faster), (1.0, trips), (1.1, slower))},
              "insufficient_data_zones_and_people": [int(lacking.sum()), int((net.zones["under65"] + net.zones["65plus"])[lacking].sum())]}
    path = ROOT / "docs" / "evidence" / "P03_scenario_checks.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, ensure_ascii=False, indent=1))
