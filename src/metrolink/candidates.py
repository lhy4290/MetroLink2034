"""Candidate feeder services (P05): denser present routes (I1), extended routes (I2) and new short feeders (I3).

`python -m metrolink.candidates` writes data/processed/P05_candidates.json: routes, times, costs and exclusion groups.
No benefit is computed here. Rules: configs/P05_candidate_rules_v1.0.0.json, committed before the first run.
"""
import json
import math
import re
from collections import Counter, defaultdict

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

from metrolink import network, runtimes
from metrolink.registry import ROOT
from metrolink.routing import MAX_SNAP_M
from metrolink.scenarios import SCENARIOS, WINDOWS, open_stations
from metrolink.transform import TO_M

RULES = ROOT / "configs/P05_candidate_rules_v1.0.0.json"
OUT = ROOT / "data/processed/P05_candidates.json"
TRAIN = ("N1", "N2", "N3", "N4")
RUNTIME_VERSIONS = ("D011_v0.1.0", "D011_v0.2.0")
BASE_RUN = "E02_20261229T170032"


def bus_street(tags, classes):
    """0 = closed to buses, 1 = both ways, 2 = only as drawn, 3 = only against the drawing direction."""
    kind = tags.get("highway", "").removesuffix("_link")
    if kind not in classes:
        return 0
    if (tags.get("access") in ("no", "private") or tags.get("motor_vehicle") in ("no", "private")) and \
            not {tags.get("bus"), tags.get("psv")} & {"yes", "designated"}:
        return 0
    if tags.get("oneway:bus") == "no" or tags.get("oneway:psv") == "no":
        return 1
    if tags.get("oneway") == "-1":
        return 3
    if tags.get("oneway") in ("yes", "true", "1") or (tags.get("junction") in ("roundabout", "circular") and tags.get("oneway") != "no"):
        return 2
    return 1


class DriveNetwork:
    """Directed street network for buses: the largest strongly connected part, metres (EPSG:3826)."""

    def __init__(self, elements, rule):
        ids, xy = {}, []
        for e in elements:
            if e["type"] == "node":
                ids[e["id"]] = len(xy)
                xy.append(TO_M.transform(e["lon"], e["lat"]))
        xy = np.array(xy)
        edges = {}                                    # (from, to): minor street?
        for w in elements:
            way = bus_street(w.get("tags", {}), rule["classes"]) if w["type"] == "way" else 0
            if not way:
                continue
            minor = w["tags"]["highway"] in rule["minor_classes"]
            for a, b in zip(w["nodes"], w["nodes"][1:]):
                a, b = ids[a], ids[b]
                for u, v, ok in ((a, b, way != 3), (b, a, way != 2)):
                    if ok and u != v:
                        edges[u, v] = edges.get((u, v), True) and minor
        uv, minor = np.array(list(edges)), np.array(list(edges.values()))
        metres = np.maximum(np.hypot(*(xy[uv[:, 0]] - xy[uv[:, 1]]).T), 0.01)
        g = csr_matrix((metres, uv.T), shape=(len(xy),) * 2)
        used = np.unique(uv)
        labels = connected_components(g, directed=True, connection="strong")[1]
        keep = used[labels[used] == np.bincount(labels[used]).argmax()]
        new = np.full(len(xy), -1)
        new[keep] = np.arange(len(keep))
        ok = (new[uv] >= 0).all(axis=1)
        u, v, m = new[uv[ok, 0]], new[uv[ok, 1]], metres[ok]
        shape = (len(keep),) * 2
        self.metres = csr_matrix((m, (u, v)), shape=shape)
        self.cost = csr_matrix((m * np.where(minor[ok], rule["minor_penalty"], 1.0), (u, v)), shape=shape)
        self.tree = cKDTree(xy[keep])

    def snap(self, points):
        """Nearest node of each point, -1 when further than a bus stop may be from the street."""
        d, n = self.tree.query(points)
        return np.where(d <= MAX_SNAP_M, n, -1)

    def leg(self, nodes):
        """(cumulative metres, metres on minor streets) along a node path."""
        nodes = np.asarray(nodes)
        if len(nodes) < 2:
            return np.zeros(len(nodes)), 0.0
        m = np.asarray(self.metres[nodes[:-1], nodes[1:]]).ravel()
        c = np.asarray(self.cost[nodes[:-1], nodes[1:]]).ravel()
        return np.concatenate([[0.0], np.cumsum(m)]), float(m[c > m * 1.001].sum())


class Paths:
    """Street paths between a few hubs (stations) and everywhere, in both directions."""

    def __init__(self, drive, hubs, limit):
        self.drive, self.row = drive, {h: i for i, h in enumerate(hubs)}
        self.out, self.out_pred = dijkstra(drive.cost, indices=hubs, limit=limit, return_predecessors=True)
        self.back, self.back_pred = dijkstra(drive.cost.T.tocsr(), indices=hubs, limit=limit, return_predecessors=True)

    def to_hub(self, node, hub):
        """Nodes from `node` to `hub`, or None if out of reach."""
        i = self.row[hub]
        if not np.isfinite(self.back[i, node]):
            return None
        path = [node]
        while path[-1] != hub:
            path.append(self.back_pred[i, path[-1]])
        return path

    def from_hub(self, hub, node):
        i = self.row[hub]
        if not np.isfinite(self.out[i, node]):
            return None
        path = [node]
        while path[-1] != hub:
            path.append(self.out_pred[i, path[-1]])
        return path[::-1]


def vehicles(ride_s, headway_s, rule):
    """Buses for one direction pair: riding both ways plus layover, rounded up."""
    return math.ceil((ride_s + max(rule["layover_min_s"], rule["layover_share"] * ride_s)) / headway_s - 1e-9)


def extension_vehicles(extra_ride_s, headway_s):
    return max(1, math.ceil(extra_ride_s / headway_s - 1e-9))


def stops_along(path_xy, metres, stop_xy, first, near_m, spacing_m):
    """[(metres from start, stop)] of stops beside the path, `first` at its start, none within `spacing_m` of the end."""
    off, at = cKDTree(path_xy).query(stop_xy, distance_upper_bound=near_m)
    chosen = [(0.0, first)]
    for m, j in sorted((metres[at[j]], j) for j in np.flatnonzero(np.isfinite(off))):
        if m - chosen[-1][0] >= spacing_m and metres[-1] - m >= spacing_m:
            chosen.append((float(m), int(j)))
    return chosen


def group_of(station_id):
    if re.fullmatch(r"RK[2-6]", station_id):
        return "RK2-6"
    if station_id in ("RK7", "RK8"):
        return "RK7-8"
    return "Y" if re.fullmatch(r"Y\d+", station_id) else "RL" if re.fullmatch(r"RL\d+", station_id) else "operating"


def street_speed(drive, routes, timetable, steps, kept):
    """(m/s along streets over all steps with an official time, share of those steps used)."""
    pairs, secs, line = [], [], []
    for key, _, stops, _ in runtimes.routes_with_trips(routes, timetable):
        xy = runtimes.stops_xy(stops)
        t = np.where(np.isfinite(steps[key]["am"]), steps[key]["am"], steps[key]["pm"])
        n = drive.snap(xy)
        for i in np.flatnonzero(np.isfinite(t) & (n[:-1] >= 0) & (n[1:] >= 0) & (n[:-1] != n[1:]) & (t > 0)):
            pairs.append((n[i], n[i + 1])); secs.append(t[i]); line.append(np.hypot(*(xy[i + 1] - xy[i])))
    pairs, secs, line = np.array(pairs), np.array(secs), np.array(line)
    metres = np.full(len(pairs), np.inf)
    starts, inverse = np.unique(pairs[:, 0], return_inverse=True)
    for lo in range(0, len(starts), 200):
        d = dijkstra(drive.metres, indices=starts[lo:lo + 200], limit=8000)
        rows = np.flatnonzero((inverse >= lo) & (inverse < lo + 200))
        metres[rows] = d[inverse[rows] - lo, pairs[rows, 1]]
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = metres / line
    ok = (ratio >= kept[0]) & (ratio <= kept[1])
    return metres[ok].sum() / secs[ok].sum(), ok.mean()


def generate(net, rules, log=print):
    zones = net.zones
    people = (zones.under65 + zones["65plus"]).to_numpy(float)
    zone_xy = zones[["x_3826", "y_3826"]].to_numpy(float)
    corridor = zones.corridor.to_numpy()
    with np.load(ROOT / "runs" / BASE_RUN / "outputs/times_seconds.npz") as f:
        gap = people * np.mean([np.median(f[f"{s}|base|{w}"], axis=1) > 900 for s in TRAIN for w in ("am", "pm")], axis=0)

    # Every physical stop near a study zone, whether or not its routes have a timetable.
    where = network.stop_positions(network.read_json("D002", "stop_of_route.json"))
    uid = np.array(sorted(where))
    xy = np.array([where[u] for u in uid])
    d, nearest_zone = cKDTree(zone_xy).query(xy)
    keep = (net.walk.tree.query(xy)[0] <= MAX_SNAP_M) & (d <= 3000)
    uid, xy, stop_corridor = uid[keep], xy[keep], corridor[nearest_zone[keep]]
    index = {u: i for i, u in enumerate(uid)}
    walk = net.walk.distances(zone_xy, xy, limit=rules["I3"]["anchor_walk_m"])
    near = np.isfinite(walk)

    parts = [network.read_json("D004", f, v)["elements"] for f, v in (("osm_highways.json", "D004_v0.1.0"), ("osm_highways_south.json", "D004_v0.2.0"))]
    drive = DriveNetwork(network.merge_elements(*parts), rules["street"])
    steps = runtimes.step_times(net.stop_of_route, net.timetable, runtimes.load(RUNTIME_VERSIONS))
    speed, used = street_speed(drive, net.stop_of_route, net.timetable, steps, rules["street_ratio_kept"])
    log(f"street speed {speed * 3.6:.1f} km/h from {used:.0%} of timed steps")

    ids = net.stations.station_id.to_numpy()
    station_node, stop_node = drive.snap(net.stations[["x", "y"]].to_numpy(float)), drive.snap(xy)
    opened = {s: set(open_stations(net.stations, SCENARIOS[s])) for s in TRAIN}
    hubs = sorted({n for n, i in zip(station_node, ids) if n >= 0 and i in opened["N1"]})
    far = rules["I3"]["drive_m"][1] * rules["street"]["minor_penalty"]
    paths = Paths(drive, hubs, far)
    node = {i: n for i, n in zip(ids, station_node) if n >= 0 and i in opened["N1"]}
    # Order stations per stop by cost of the path to them; lengths are measured on the chosen path.
    names = np.array(list(node))
    to_station = np.vstack([paths.back[paths.row[node[s]]] for s in names])[:, stop_node]
    to_station[:, stop_node < 0] = np.inf
    log(f"{len(uid)} stops, {len(names)} stations on the street network")

    def nearest(stop, scenario):
        ok = np.array([s in opened[scenario] for s in names])
        c = np.where(ok, to_station[:, stop], np.inf)
        return str(names[c.argmin()]) if np.isfinite(c.min()) else None

    def feeder(stop, station, rule_m):
        there, home = paths.to_hub(stop_node[stop], node[station]), paths.from_hub(node[station], stop_node[stop])
        if there is None or home is None:
            return None
        m, minor = drive.leg(there)
        back, minor_back = drive.leg(home)
        if not rule_m[0] <= m[-1] <= rule_m[1] or (minor + minor_back) / (m[-1] + back[-1]) > rules["street"]["max_minor_share"]:
            return None
        s = stops_along(drive.tree.data[there], m, xy, stop, rules["I3"]["stop_near_path_m"], rules["I3"]["min_spacing_m"])
        return {"stops": [str(uid[j]) for _, j in s], "at_s": [x / speed for x, _ in s] + [m[-1] / speed], "back_s": back[-1] / speed,
                "drive_m": round(float(m[-1])), "back_m": round(float(back[-1])), "minor_share": round(float((minor + minor_back) / (m[-1] + back[-1])), 3)}

    near_station = np.array([nearest(j, "N1") if stop_node[j] >= 0 else None for j in range(len(uid))], dtype=object)
    group = np.array([group_of(s) if s else "" for s in near_station])
    lines, dropped = [], Counter()

    # I3: anchors where most people without 15-minute access can walk to the stop.
    R, w = rules["I3"], gap.copy()
    closed = {s: [t for t in TRAIN if s not in opened[t]] for s in names}

    def add_anchor(candidates, minimum=1.0):
        """Best buildable anchor among `candidates`; adds its line and the back-up lines. False when none is left."""
        nonlocal w
        score = np.where(candidates, w @ near, 0.0)
        while score.max() >= minimum:
            a = int(score.argmax())
            f = feeder(a, near_station[a], R["drive_m"])
            if f is None:
                dropped["I3 anchor: length, minor streets or no way back"] += 1
                blocked[a] = True
                score[a] = 0
                continue
            blocked[a] = True
            w = np.where(near[:, a], 0, w)
            ends = {near_station[a]: f}
            for t in closed[near_station[a]]:
                s = nearest(a, t)
                if s and s not in ends and (g := feeder(a, s, R["drive_m"])):
                    ends[s] = g
            for n, (s, g) in enumerate(ends.items()):
                lines.append({"type": "I3", "line_group": "", "station_id": s, "station_group": group_of(s), "corridor": str(stop_corridor[a]),
                              "anchor_group": group_of(near_station[a]), "backup": n > 0, "patterns": [{"stops": g.pop("stops"), "at_s": g.pop("at_s"), "to_station": True}], **g})
            return True
        return False

    blocked = stop_node < 0
    count = Counter()
    for s in names:
        if s in closed and closed[s] and add_anchor((near_station == s) & ~blocked, R["min_people_first_round"]):
            count[group_of(s)] += 1
    for g, n in R["lines_per_group"].items():
        while count[g] < n and add_anchor((group == g) & ~blocked):
            count[g] += 1
    log("I3 anchors", dict(count))

    # Present routes: offsets of each route-direction from its own trips.
    routes = {}
    speeds = runtimes.route_speeds(net.stop_of_route, net.timetable, steps)
    seq = {(r["SubRouteUID"], r["Direction"]): r for r in net.stop_of_route}
    for t in net.timetable:
        key = (t["SubRouteUID"], t["Direction"])
        own = network.build_trips([seq[key]], [t], speeds, net.stop_index, net.stop_xy, {key: steps[key]})
        r = routes.setdefault(key, {"trips": []})
        r["trips"] += own
    order = [None] * len(net.stop_index)
    for u, i in net.stop_index.items():
        order[i] = u
    for key, r in routes.items():
        r["uid"] = [order[i] for i in r["trips"][0].stops]
        r["at"] = {w: (min(r["trips"], key=lambda t: abs(t.times[0] - mid))) for w, mid in (("am", 8 * 3600), ("pm", 14 * 3600))}
        r["at"] = {w: t.times - t.times[0] for w, t in r["at"].items()}
        p = np.array([net.stop_xy[i] for i in r["trips"][0].stops])
        n = drive.snap(p)
        r["metres"] = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))]) * 1.25      # only to cut sections
        r["node"] = n
    station_col = {s: i for i, s in enumerate(ids)}
    served = lambda uids: near[:, [index[u] for u in uids if u in index]].any(axis=1)

    # I1: short workings towards a station, and whole routes.
    R1 = rules["I1"]
    sections = []
    for key, r in routes.items():
        egress = net.stop_station[r["trips"][0].stops]
        for s in names:
            e = egress[:, station_col[s]]
            end = int(e.argmin())
            begin = int(np.searchsorted(r["metres"], r["metres"][end] - R1["section_drive_m"]))
            if e[end] <= R1["station_stop_m"] and end - begin >= 2:
                sections.append((key, str(s), begin, end))
    masks = {x: served(routes[x[0]]["uid"][x[2]:x[3] + 1]) for x in sections}
    taken_routes = set()

    def add_route(kind, x):
        key, s, begin, end = x
        r = routes[key]
        cut = lambda w: (r["at"][w][begin:end + 1] - r["at"][w][begin]).tolist()
        pattern = {"stops": r["uid"][begin:end + 1], "at_s": cut("am"), "at_pm_s": cut("pm"), "to_station": False}
        pats = [pattern]
        back = max(pattern["at_s"][-1], pattern["at_pm_s"][-1])
        other = routes.get((key[0], 1 - key[1])) if kind == "I1_full" and key[1] in (0, 1) else None
        if other:
            pats.append({"stops": other["uid"], "at_s": other["at"]["am"].tolist(), "at_pm_s": other["at"]["pm"].tolist(), "to_station": False})
            back = max(pats[1]["at_s"][-1], pats[1]["at_pm_s"][-1])
        lines.append({"type": kind, "line_group": key[0], "route": seq[key]["SubRouteName"]["Zh_tw"], "direction": key[1], "station_id": s,
                      "station_group": group_of(s), "corridor": Counter(stop_corridor[index[u]] for u in pattern["stops"] if u in index).most_common(1)[0][0],
                      "backup": False, "patterns": pats, "back_s": back})
        taken_routes.add(key[0])

    for g in R["lines_per_group"]:
        w = gap.copy()
        for kind, n in (("I1_section", R1["sections_per_group"]), ("I1_full", R1["full_per_group"])):
            pool = [x for x in sections if group_of(x[1]) == g]
            w = gap.copy()
            for _ in range(n):
                pool = [x for x in pool if w[masks[x]].sum() > 0]
                if not pool:
                    break
                best = max(pool, key=lambda x: (w[masks[x]].sum(), x))
                if kind == "I1_section":
                    add_route(kind, best)
                else:
                    add_route(kind, (best[0], best[1], 0, len(routes[best[0]]["uid"]) - 1))
                w = np.where(masks[best], 0, w)
                pool.remove(best)

    # I2: the last stop is extended to its nearest station; present departures and headway are kept.
    R2, options2 = rules["I2"], defaultdict(list)
    for key, r in routes.items():
        last = r["trips"][0].stops[-1]
        u = order[last]
        starts = np.array([t.times[0] for t in r["trips"]])
        per_window = [int(((starts >= lo) & (starts < hi)).sum()) for lo, hi in WINDOWS.values()]
        if u not in index or stop_node[index[u]] < 0 or min(per_window) < R2["min_trips_per_window"]:
            dropped["I2: last stop off the network or too few trips"] += 1
            continue
        open_cols = [station_col[s] for s in opened["N1"]]
        if net.stop_station[last, open_cols].min() <= R2["end_beyond_station_walk_m"]:
            dropped["I2: already ends at a station"] += 1
            continue
        s = nearest(index[u], "N1")
        f = feeder(index[u], s, R2["drive_m"]) if s else None
        if f is None:
            dropped["I2: no suitable street path"] += 1
            continue
        tail = [x for x, m in zip(r["uid"], r["metres"]) if r["metres"][-1] - m <= R1["section_drive_m"]]
        options2[group_of(s)].append((key, s, f, sum(per_window), served(tail + f["stops"])))
    for g, pool in options2.items():
        w = gap.copy()
        for _ in range(R2["per_group"]):
            pool = [x for x in pool if w[x[4]].sum() > 0]
            if not pool:
                break
            best = max(pool, key=lambda x: (w[x[4]].sum(), x[0]))
            key, s, f, trips, mask = best
            r = routes[key]
            ext = f["at_s"][1:]
            pats = {"stops": r["uid"] + f["stops"][1:], "at_s": r["at"]["am"].tolist() + [r["at"]["am"][-1] + e for e in ext],
                    "at_pm_s": r["at"]["pm"].tolist() + [r["at"]["pm"][-1] + e for e in ext], "to_station": True}
            lines.append({"type": "I2", "line_group": key[0], "route": seq[key]["SubRouteName"]["Zh_tw"], "direction": key[1], "station_id": s,
                          "station_group": group_of(s), "corridor": str(stop_corridor[index[r["uid"][-1]]]), "backup": False, "patterns": [pats],
                          "departures_s": sorted(float(t.times[0]) for t in r["trips"]), "extension_s": f["at_s"][-1], "back_s": f["back_s"],
                          "headway_min": 240 / trips, **{k: f[k] for k in ("drive_m", "back_m", "minor_share")}})
            w = np.where(mask, 0, w)
            pool = [x for x in pool if x is not best]

    # Options: a line at one headway. Same exclusion group = at most one.
    options = []
    for n, l in enumerate(lines):
        l["line_id"] = f"{l['type']}_{n:03d}"
        l["exclusion"] = l["line_group"] or l["line_id"]
        l["scenarios"] = [t for t in TRAIN if l["station_id"] in opened[t]]
        for h in [l["headway_min"]] if l["type"] == "I2" else rules["headways_min"]:
            options.append({"option_id": f"{l['line_id']}_{h:g}", "line": n, "headway_min": h, **cost(l["type"], there_s(l), l["back_s"], h, rules)})
    full = sum(o["vehicle_hours"] for o in options if lines[o["line"]]["type"] == "I3" and o["headway_min"] == 10)
    budgets = {k: 4 * int(s * full / 4) for k, s in rules["budget_shares"].items()}
    used_stops = sorted({u for l in lines for p in l["patterns"] for u in p["stops"]} - set(net.stop_index))
    return {"rules_id": rules["rules_id"], "street_speed_kmh": round(speed * 3.6, 2), "timed_steps_used": round(float(used), 3),
            "extra_stops": [[u, *map(float, where[u])] for u in used_stops], "lines": lines, "options": options,
            "cost_all_I3_at_10_min": full, "budgets_vehicle_hours": budgets, "dropped": dict(dropped)}


def cost(kind, there_s, back_s, headway_min, rules):
    """Vehicles and vehicle-hours at one headway; for an extension both times cover the added section only."""
    v = extension_vehicles(there_s + back_s, headway_min * 60) if kind == "I2" else vehicles(there_s + back_s, headway_min * 60, rules["cost"])
    return {"vehicles": v, "vehicle_hours": 4 * v}


def there_s(line):
    p = line["patterns"][0]
    return line["extension_s"] if line["type"] == "I2" else max(p["at_s"][-1], p.get("at_pm_s", [0])[-1])


def main():
    rules = json.loads(RULES.read_text(encoding="utf-8"))
    out = generate(network.study(), rules)
    have = Counter((l["type"], l["station_group"]) for l in out["lines"])
    for g in rules["station_groups"]:
        if not have["I3", g]:
            raise SystemExit(f"no new feeder for station group {g}")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=lambda x: x.item()) + "\n", encoding="utf-8", newline="\n")
    print(len(out["lines"]), "lines", len(out["options"]), "options", dict(have))
    print("I3 at 10 min:", out["cost_all_I3_at_10_min"], "vehicle-hours; budgets", out["budgets_vehicle_hours"], out["dropped"])


if __name__ == "__main__":
    main()
