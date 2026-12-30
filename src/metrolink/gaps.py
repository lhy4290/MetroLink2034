"""Service gaps of the frozen scenarios: E01 (how models differ) and E02 (which gaps persist).

`compute` makes the travel times of each scenario x setting once; everything else is derived from them.
"""
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from metrolink import network, runtimes
from metrolink.routing import MAX_SNAP_M, STATION_RADIUS_M, Router, summarise
from metrolink.scenarios import SCENARIOS, open_stations, window_times

GROUPS = ("under65", "65plus")
_shared = None


def _init(shared):
    global _shared
    _shared = shared


def _one(job):
    """(key, {"direct", "am", "pm"} seconds) for one scenario and setting."""
    scenario, setting, shift, speed, scale = job
    s = _shared
    cols = np.flatnonzero(s["ids"].isin(open_stations(s["stations"], SCENARIOS[scenario])))
    zone_station, stop_station = s["walks"][shift]
    r = Router(zone_station, s["zone_stop"], stop_station, s["stop_stop"], s["trips"][scale], speed, cols)
    return (scenario, setting), {"direct": r.direct, **window_times(r)}


def station_walks(net, shifts):
    """Per shift of the future stations: (zone, stop) walking metres; station positions; stations too far from any street."""
    future = (net.stations.status == "future").to_numpy()
    base = net.stations[["x", "y"]].to_numpy(float)
    position = {d: base + np.outer(future, d) for d in shifts}
    walks, off = {(0, 0): (net.zone_station, net.stop_station)}, {}
    moved = sorted(d for d in shifts if d != (0, 0))
    if moved:
        points = np.vstack([position[d][future] for d in moved])
        zones = net.walk.distances(net.zones[["x_3826", "y_3826"]].to_numpy(float), points, target_radius=STATION_RADIUS_M)
        stops = net.walk.distances(net.stop_xy, points, max_snap=MAX_SNAP_M, target_radius=STATION_RADIUS_M)
        n = future.sum()
        for i, d in enumerate(moved):
            pair = []
            for old, new in ((net.zone_station, zones), (net.stop_station, stops)):
                m = old.copy()
                m[:, future] = new[:, i * n:(i + 1) * n]
                pair.append(m)
            walks[d] = tuple(pair)
            far = net.walk.tree.query(position[d][future])[0] > MAX_SNAP_M
            off[str(d)] = net.stations.station_id[future][far].tolist()
    return walks, position, off


def compute(net, trips, scenarios, settings, workers=4):
    """{(scenario, setting): times}, station positions per setting, and shifted stations too far from any street.

    `trips` is {running-time scale: trips}; `settings` is {name: {"walk_m_s", "running_time", "shift_m"}}.
    """
    walks, position, off = station_walks(net, {tuple(s.get("shift_m", (0, 0))) for s in settings.values()})
    shared = {"ids": net.stations.station_id, "stations": net.stations, "zone_stop": net.zone_stop,
              "stop_stop": net.stop_stop, "walks": walks, "trips": trips}
    jobs = [(sc, name, tuple(s.get("shift_m", (0, 0))), s.get("walk_m_s", 1.0), s.get("running_time", 1.0))
            for name, s in settings.items() for sc in scenarios if not (sc == "N0" and "shift_m" in s)]
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(shared,)) as pool:
        times = dict(pool.map(_one, jobs))
    for name, s in settings.items():          # today's stations do not move
        if "N0" in scenarios and "shift_m" in s:
            times["N0", name] = times["N0", "base"]
    return times, {name: position[tuple(s.get("shift_m", (0, 0)))] for name, s in settings.items()}, off


def reached(times, threshold_s):
    """{model: zones within the threshold}: M1, M2 per window, and M2 at the worst departure of the window."""
    out = {"M1": times["direct"] <= threshold_s}
    for w in ("am", "pm"):
        median, _ = summarise(times[w])
        out[f"M2_{w}"], out[f"M2_{w}_worst"] = median <= threshold_s, times[w].max(axis=1) <= threshold_s
    return out


def straight_line(zones, stations_xy, metres):
    return cKDTree(stations_xy).query(zones[["x_3826", "y_3826"]])[0] <= metres


def people(zones):
    """{group: persons per zone}, with "all" as their sum."""
    out = {g: zones[g].to_numpy() for g in GROUPS}
    return {**out, "all": sum(out.values())}


def areas(zones):
    return {"all": np.ones(len(zones), bool), **{c: (zones.corridor == c).to_numpy() for c in zones.corridor.unique()}}


def count(mask, zones, **labels):
    """Long-format rows: people in `mask` by group and area, with the fixed population beside them."""
    return [{**labels, "area": a, "group": g, "people": int(p[mask & inside].sum()), "population": int(p[inside].sum())}
            for a, inside in areas(zones).items() for g, p in people(zones).items()]


def overlap(a, b, weight):
    """2 x 2 table of two reached sets and their Jaccard index, weighted by `weight`."""
    both, only_a, only_b = (float(weight[m].sum()) for m in (a & b, a & ~b, b & ~a))
    union = both + only_a + only_b
    return {"both": both, "only_first": only_a, "only_second": only_b, "neither": float(weight.sum()) - union,
            "jaccard": both / union if union else float("nan")}


def transition(before, after):
    return {"still_gap": ~before & ~after, "newly_reached": ~before & after,
            "still_reached": before & after, "worsened": before & ~after}


def persistence(reached_by):
    """Classes over scenarios that repeated equivalent scenarios cannot change, and the share of scenarios with a gap."""
    gap = ~np.array(list(reached_by.values()))
    return {"always_gap": gap.all(axis=0), "sometimes_gap": gap.any(axis=0) & ~gap.all(axis=0), "never_gap": ~gap.any(axis=0)}, gap.mean(axis=0)


def gap_depth(t, threshold_s, weight):
    """Weighted mean of (T - threshold) / threshold over zones that miss it but can reach a station."""
    m = np.isfinite(t) & (t > threshold_s)
    return float(np.average((t[m] - threshold_s) / threshold_s, weights=weight[m])) if weight[m].sum() else float("nan")


def e01(net, times, positions, config, open_ids):
    """(coverage rows, overlap rows)."""
    z, cover, tables = net.zones, [], []
    tau0 = config["main"]["threshold_min"]
    for (sc, name), t in times.items():
        speed = config["settings"][name].get("walk_m_s", 1.0)
        st = positions[name][net.stations.station_id.isin(open_ids[sc])]
        for tau in config["thresholds_min"] if name == "base" else [tau0]:
            sets = {"M0_equal_time": straight_line(z, st, speed * tau * 60), **reached(t, tau * 60)}
            if tau == tau0:
                sets["M0_500m"] = straight_line(z, st, 500)
            for m, mask in sets.items():
                cover += count(mask, z, scenario=sc, setting=name, threshold_min=tau, model=m)
            if name == "base" and tau == tau0:
                for a, b in (("M0_500m", "M1"), ("M0_equal_time", "M1"), ("M1", "M2_am"), ("M1", "M2_pm")):
                    for unit, w in (("people", people(z)["all"]), ("zones", np.ones(len(z)))):
                        tables += [{"scenario": sc, "first": a, "second": b, "unit": unit, "area": k, **overlap(a_[i], b_[i], w[i])}
                                   for a_, b_ in [(sets[a], sets[b])] for k, i in areas(z).items()]
    # M3: each group at its own assumed speed, taken from the matching one-speed results.
    by_speed = {s.get("walk_m_s", 1.0): n for n, s in config["settings"].items() if set(s) <= {"walk_m_s"}}
    assumed = {"under65": 1.0, "65plus": 0.8}
    rows = {(r["scenario"], r["setting"], r["model"], r["area"], r["group"]): r for r in cover if r["threshold_min"] == tau0}
    for sc in config["scenarios"]:
        for m in ("M1", "M2_am", "M2_pm"):
            for a in areas(z):
                part = [rows[sc, by_speed[v], m, a, g] for g, v in assumed.items()]
                for g, p in [*zip(assumed, ([part[0]], [part[1]])), ("all", part)]:
                    cover.append({"scenario": sc, "setting": "base", "threshold_min": tau0, "model": m.replace("M1", "M3_walk").replace("M2", "M3_bus"),
                                  "area": a, "group": g, "people": sum(r["people"] for r in p), "population": sum(r["population"] for r in p)})
    return cover, tables


def e02(net, times, config, lacking):
    """(class rows, zone classes at the main setting, gap depth and unreachable rows)."""
    z, rows, zone, depth = net.zones, [], z_frame(net.zones), []
    tau0 = config["main"]["threshold_min"]
    over = config["persistence_over"]
    for name in config["settings"]:
        for tau in config["thresholds_min"] if name == "base" else [tau0]:
            r = {sc: reached(times[sc, name], tau * 60) for sc in config["scenarios"]}
            for m in ("M1", "M2_am", "M2_pm"):
                classes, share = persistence({sc: r[sc][m] for sc in over})
                if not (classes["always_gap"] == ~r["N1"][m]).all():
                    raise ValueError("a scenario with fewer stations reaches a zone that N1 does not")
                lost = {f"lost_if_{sc}": r["N1"][m] & ~r[sc][m] for sc in over if sc != "N1"}
                steps = {f"N0_N1_{k}": v for k, v in transition(r["N0"][m], r["N1"][m]).items()}
                for k, mask in {**classes, **lost, **steps}.items():
                    rows += count(mask, z, setting=name, threshold_min=tau, model=m, category=k, subset="all")
                    if name == "base" and tau == tau0:
                        rows += count(mask & lacking, z, setting=name, threshold_min=tau, model=m, category=k, subset="insufficient_data")
                if name == "base" and tau == tau0:
                    zone[f"{m}_class"] = np.select(list(classes.values()), list(classes), "")
                    zone[f"{m}_gap_share"] = share
    w = people(z)["all"]
    for sc in config["scenarios"]:
        for k, t in (("M1", times[sc, "base"]["direct"]), *((f"M2_{x}", summarise(times[sc, "base"][x])[0]) for x in ("am", "pm"))):
            depth.append({"scenario": sc, "model": k, "mean_gap_depth": gap_depth(t, tau0 * 60, w), "unreachable_people": int(w[np.isinf(t)].sum())})
    zone["insufficient_data"] = lacking
    return rows, zone, depth


def z_frame(zones):
    return zones[["zone_id", "town", "corridor"]].copy()


def prepare(config):
    """Network, trips per running-time scale, and zones with insufficient data."""
    net = network.study()
    scales = sorted({s.get("running_time", 1.0) for s in config["settings"].values()})
    versions = [v for v in config["input_versions"] if v.startswith("D011")]
    trips = dict(zip(scales, runtimes.official_trips(net, versions, scales)))
    return net, trips, network.insufficient_data(net, network.read_json("D002", "stop_of_route.json"))
