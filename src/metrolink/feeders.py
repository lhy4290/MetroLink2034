"""Effect of feeder candidates: rerouting, plan selection (B0-B4, P1) and run E03.

A zone x window counts as gained when its median time over all departures and first-bus offsets is within the
threshold with the feeders but not without them. Every option and every chosen plan is rerouted in full.
"""
import itertools
import json
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import scipy
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix, csr_matrix
from scipy.spatial import cKDTree

from metrolink import candidates, gaps, network
from metrolink.registry import ROOT
from metrolink.routing import MAX_SNAP_M, NOON_S, STATION_RADIUS_M, TRANSFER_SLACK_S, TRANSFER_WALK_M, Router, Trip, connections
from metrolink.scenarios import SCENARIOS, WINDOWS, departures, open_stations, stretch_headways

TAU = 900
S = None
_cache = {}


def tau(setting):
    """Threshold in seconds."""
    return setting.get("threshold_min", TAU / 60) * 60


def keep(setting):
    """A median of two middle values within the threshold never needs a value above this."""
    return 2 * tau(setting)


def shared_network(net, cand, trips, shifts, slow_corridor, headways=(1.0,), keep_s=2 * TAU):
    """Everything the workers need, in compact form. Extra stops and one terminal per station are added to the network.

    `trips` is {running-time scale: whole-day trips}; `headways` are the stretches of present headways to prepare.
    """
    extra = np.array([[x, y] for _, x, y in cand["extra_stops"]])
    index = {**net.stop_index, **{u: len(net.stop_xy) + i for i, (u, _, _) in enumerate(cand["extra_stops"])}}
    ids = net.stations.station_id.tolist()
    n = len(index)
    index |= {s: n + i for i, s in enumerate(ids)}
    zone_xy, both = net.zones[["x_3826", "y_3826"]].to_numpy(float), np.vstack([net.stop_xy, extra])
    walks, _, off = gaps.station_walks(net, shifts)
    ends = np.where(np.eye(len(ids), dtype=bool), cand["terminal_walk_m"], np.inf)
    zone_extra = net.walk.distances(zone_xy, extra)
    zone_stop = np.hstack([net.zone_stop, zone_extra])
    future = (net.stations.status == "future").to_numpy()
    access = {}
    for d, (zone_station, stop_station) in walks.items():
        shifted = net.stations[["x", "y"]].to_numpy(float) + np.outer(future, d)
        added = net.walk.distances(extra, shifted, max_snap=MAX_SNAP_M, target_radius=STATION_RADIUS_M)
        access[d] = zone_station, np.vstack([stop_station, added, ends])
    cross = net.walk.distances(both, extra, limit=TRANSFER_WALK_M, max_snap=MAX_SNAP_M)
    m = len(net.stop_xy)
    stop_stop = np.block([[net.stop_stop, cross[:m]], [cross[:m].T, cross[m:]]])
    slow = net.zones.corridor.to_numpy()[cKDTree(zone_xy).query(both)[1]] == slow_corridor
    station_slow = net.zones.corridor.to_numpy()[cKDTree(zone_xy).query(net.stations[["x", "y"]].to_numpy(float))[1]] == slow_corridor
    lines = [{**l, "patterns": [{**p, "stops": np.array([index[u] for u in p["stops"]] + ([index[l["station_id"]]] if p["to_station"] else []))}
                                for p in l["patterns"]]} for l in cand["lines"]]
    spans = [(lo - keep_s, hi + keep_s) for lo, hi in WINDOWS.values()]
    return {"access": access, "stop_stop": csr_matrix(np.where(stop_stop <= TRANSFER_WALK_M, stop_stop + 1.0, 0.0)),
            "reach": [(r, zone_stop[r, j]) for j in range(n) for r in [np.flatnonzero(np.isfinite(zone_stop[:, j]))]] + [(np.array([], int), np.array([]))] * len(ids),
            "trips": {(k, h): [t for t in (v if h == 1 else stretch_headways(v, h)) if any(t.times[-1] >= lo and t.times[0] <= hi for lo, hi in spans)]
                      for k, v in trips.items() for h in headways},
            "slow": np.concatenate([slow, station_slow]), "lines": lines, "options": cand["options"], "stations": net.stations,
            "phases": cand["phases"], "stops": len(index)}, off, zone_stop


def _init(shared):
    global S
    S = shared
    _cache.clear()


def slowed(times, stops, slow, factor):
    """Same start, but every hop leaving a stop in `slow` takes `factor` times as long."""
    return times[0] + np.concatenate([[0.0], np.cumsum(np.diff(times) * np.where(slow[stops[:-1]], factor, 1.0))])


def option_trips(line, option, number, phase, setting, slow, phases, stretch=1.0):
    """Trips of one option during both windows; first buses spread evenly over the headway.

    `stretch` applies to extended routes only, which keep running the present (stretched) departures.
    """
    out, scale, factor = [], setting.get("running_time", 1.0), setting.get("yellow", 1.0)
    for p in line["patterns"]:
        ride = {w: slowed(np.array(p["at_s" if w == "am" or "at_pm_s" not in p else "at_pm_s"], float) * scale, p["stops"], slow, factor) for w in WINDOWS}
        if line["type"] == "I2":
            first, last = line["departures_s"][0], line["departures_s"][-1]
            starts = [first + (d - first) * stretch for d in line["departures_s"]]
            out += [Trip(line["line_id"], p["stops"], x + ride["am" if d < NOON_S else "pm"]) for d, x in zip(line["departures_s"], starts) if x <= last]
            continue
        h = option["headway_min"] * 60
        offset = (phase / phases + 0.618 * number) % 1 * h
        for w, (lo, hi) in WINDOWS.items():
            first = np.ceil((lo - ride[w][-1] - h - offset) / h)
            out += [Trip(line["line_id"], p["stops"], x + ride[w]) for x in offset + h * np.arange(first, np.floor((hi + keep(setting) - offset) / h) + 1)]
    return out


def _parts(setting, scenario):
    """Prepared network of one setting and scenario, kept by each worker."""
    key = json.dumps([setting, scenario], sort_keys=True)
    if key not in _cache:
        if len(_cache) >= 3:
            _cache.clear()
        speed = setting.get("walk_m_s", 1.0)
        zone_station, stop_station = S["access"][tuple(setting.get("shift_m", (0, 0)))]
        opened = set(open_stations(S["stations"], SCENARIOS[scenario]))
        cols, limit = np.flatnonzero(S["stations"].station_id.isin(opened)), keep(setting) * speed
        trips = [] if setting.get("feeders_only") else S["trips"][setting.get("running_time", 1.0), SCENARIOS[scenario].headway]
        if setting.get("yellow", 1.0) != 1.0:
            trips = [Trip(t.route, t.stops, slowed(t.times, t.stops, S["slow"], setting["yellow"])) for t in trips]
        m = S["stop_stop"]
        near = [[(int(j), float(v - 1.0) / speed + TRANSFER_SLACK_S) for j, v in zip(m.indices[a:b], m.data[a:b])] for a, b in zip(m.indptr, m.indptr[1:])]
        near += [[] for _ in range(S["stops"] - len(near))]
        reach = [(r[d <= limit], d[d <= limit] / speed) for r, d in S["reach"]]
        _cache[key] = zone_station[:, cols].min(axis=1) / speed, connections(trips), trips, stop_station[:, cols].min(axis=1) / speed, near, reach, opened
    return _cache[key]


def reached(job):
    """zones x (am, pm): within the threshold, with the given options running. `job` = (setting, scenario, options).

    An option whose station is closed in the scenario does not run (DEC009 item 4).
    """
    setting, scenario, chosen = job
    direct, links, trips, egress, near, reach, opened = _parts(setting, scenario)
    runs = [(o, l) for o in chosen for l in [S["lines"][S["options"][o]["line"]]] if l["station_id"] in opened]
    out = {w: [] for w in WINDOWS}
    for k in range(S["phases"] if runs else 1):
        added = [t for o, l in runs for t in option_trips(l, S["options"][o], S["options"][o]["line"], k, setting, S["slow"], S["phases"], SCENARIOS[scenario].headway)]
        more = [(d, i, n + len(trips)) for d, i, n in connections(added)]
        r = Router.prepared(direct, sorted(links + more, reverse=True), trips + added, egress, near, reach)
        for w in WINDOWS:
            out[w] += [r.travel_seconds(d) for d in departures(w)]
    return np.column_stack([np.median(np.column_stack(out[w]), axis=1) <= tau(setting) for w in WINDOWS])


def solve(value, weight, cost, exclusion, budget, time_limit=120):
    """Maximum-coverage plan and solver report; the cheapest plan among equals.

    `value`: rows x options (bool), `weight`: people per row, `exclusion`: at most one option per label.
    """
    rows = value.any(axis=1) & (weight > 0)
    patterns, inverse = np.unique(np.packbits(value[rows], axis=1), axis=0, return_inverse=True)
    w = np.bincount(inverse.ravel(), weight[rows], len(patterns))
    v = np.unpackbits(patterns, axis=1, count=value.shape[1]).astype(bool)
    n, m = value.shape[1], len(v)
    labels = {g: i for i, g in enumerate(dict.fromkeys(exclusion))}
    r, c = np.nonzero(v)
    A = coo_matrix((np.r_[np.ones(m), -np.ones(len(r)), np.ones(n), cost],
                    (np.r_[np.arange(m), r, [m + labels[g] for g in exclusion], np.full(n, m + len(labels))],
                     np.r_[n + np.arange(m), c, np.arange(n), np.arange(n)])), shape=(m + len(labels) + 1, n + m)).tocsr()
    upper = np.r_[np.zeros(m), np.ones(len(labels)), budget]
    integrality = np.r_[np.ones(n), np.zeros(m)]
    gain = np.r_[np.zeros(n), w]
    options = {"time_limit": time_limit, "mip_rel_gap": 0}
    limits = [LinearConstraint(A, -np.inf, upper)]
    clock = time.time()
    first = milp(-gain, constraints=limits, integrality=integrality, bounds=Bounds(0, 1), options=options)
    if first.x is None:
        raise RuntimeError(first.message)
    best = first
    if first.status == 0:
        second = milp(np.r_[cost, np.zeros(m)], constraints=limits + [LinearConstraint(gain[None], -first.fun - 0.25, np.inf)],
                      integrality=integrality, bounds=Bounds(0, 1), options=options)
        best = second if second.x is not None else first
    pick = np.flatnonzero(best.x[:n] > 0.5)
    return pick, {"status": "optimal" if first.status == 0 else "time limit", "gap": float(first.mip_gap or 0), "objective": float(-first.fun), "seconds": round(time.time() - clock, 1)}


def ranked(score, cost, exclusion, budget, allowed):
    """B1/B2: highest score first; an option that is too dear or excluded is skipped."""
    pick, used, spent = [], set(), 0
    for j in sorted(np.flatnonzero(allowed & (score > 0)), key=lambda j: (-score[j], cost[j], j)):
        if exclusion[j] not in used and spent + cost[j] <= budget:
            pick.append(j); used.add(exclusion[j]); spent += cost[j]
    return np.array(sorted(pick), int)


def greedy(value, weight, cost, exclusion, budget):
    """B3: most additional people per vehicle-hour next, until nothing affordable adds anyone."""
    pick, used, spent, left = [], set(), 0, weight.astype(float).copy()
    while True:
        gain = left @ value
        ok = np.array([g not in used for g in exclusion]) & (spent + cost <= budget) & (gain > 0)
        if not ok.any():
            return np.array(sorted(pick), int)
        j = int(np.where(ok, gain / cost, -1).argmax())
        pick.append(j); used.add(exclusion[j]); spent += cost[j]
        left[value[:, j]] = 0


def exhaustive(value, weight, cost, exclusion, budget):
    """Best objective over all combinations (small problems only)."""
    groups = {}
    for j, g in enumerate(exclusion):
        groups.setdefault(g, [None]).append(j)
    best = count = 0
    for combo in itertools.product(*groups.values()):
        p = [j for j in combo if j is not None]
        if cost[p].sum() <= budget:
            count += 1
            best = max(best, weight[value[:, p].any(axis=1)].sum())
    return float(best), count


def slow_costs(lines, options, slow, factor, rules):
    """Vehicle-hours when hops in the slow corridor take `factor` times as long."""
    out = []
    for o in options:
        l = lines[o["line"]]
        p = l["patterns"][0]
        t = np.array(p["at_s"], float)
        if l["type"] == "I2":                         # the added section only: from the old last stop on
            i = int(np.argmin(np.abs(t - (t[-1] - l["extension_s"]))))
            t, stops = t[i:], p["stops"][i:]
        else:
            stops = p["stops"]
        ratio = (slowed(t, stops, slow, factor)[-1] - t[0]) / (t[-1] - t[0])
        out.append(candidates.cost(l["type"], candidates.there_s(l) * ratio, l["back_s"] * ratio, o["headway_min"], rules)["vehicle_hours"])
    return np.array(out)


def e03(config, out, log):
    """(metrics, checks, solver report) of run E03: scenario N1 only."""
    rules = json.loads((ROOT / "configs" / config["rules"]).read_text(encoding="utf-8"))
    cand = json.loads((ROOT / config["candidates"]).read_text(encoding="utf-8"))
    cand |= {"terminal_walk_m": rules["terminal_walk_m"], "phases": rules["phases"]}
    settings, scenario = config["settings"], config["scenarios"][0]
    net, trips, _ = gaps.prepare(config)
    shared, off, zone_stop = shared_network(net, cand, trips, {tuple(s.get("shift_m", (0, 0))) for s in settings.values()}, "yellow_east")
    log("network, trips and candidate stops ready")
    zones, lines, options = net.zones, shared["lines"], cand["options"]
    group = gaps.people(zones)
    people = group["all"].astype(float)
    corridor = zones.corridor.to_numpy()
    cost = np.array([o["vehicle_hours"] for o in options])
    exclusion = [lines[o["line"]]["exclusion"] for o in options]
    slow_factor = settings["yellow_1.25"]["yellow"]
    cost_slow = slow_costs(lines, options, shared["slow"], slow_factor, rules)
    kept = {(r["SubRouteUID"], r["Direction"]) for r in net.stop_of_route}
    other = np.array(list(network.stop_positions([r for r in network.read_json("D002", "stop_of_route.json") if (r["SubRouteUID"], r["Direction"]) not in kept]).values()))
    other = other[net.walk.tree.query(other)[0] <= MAX_SNAP_M]
    beside = np.isfinite(net.walk.distances(zones[["x_3826", "y_3826"]].to_numpy(float), other, limit=500)).any(axis=1)

    with ProcessPoolExecutor(config["workers"], initializer=_init, initargs=(shared,)) as pool:
        base = dict(zip(settings, pool.map(reached, [(s, scenario, ()) for s in settings.values()])))
        log("baselines " + json.dumps({k: [int(people[v[:, i]].sum()) for i in (0, 1)] for k, v in base.items()}))
        singles = {}
        for name in ("base", "yellow_1.25"):
            done = list(pool.map(reached, [(settings[name], scenario, (j,)) for j in range(len(options))], chunksize=4))
            singles[name] = np.stack([d & ~base[name] for d in done], axis=2)
            log(f"{len(options)} options rerouted one by one, {name}")
        flat = {k: v.reshape(-1, len(options)) for k, v in singles.items()}         # zone x window rows
        left = {k: np.repeat(people[:, None], 2, axis=1) * ~base[k] / 2 for k in singles}
        elderly = np.repeat(group["65plus"][:, None], 2, axis=1) * ~base["base"] / 2

        # Ranking scores for B1 and B2: people within walking distance of a stop the option calls at.
        near = [(zone_stop[:, sorted({int(s) for p in lines[o["line"]]["patterns"] for s in p["stops"] if s < zone_stop.shape[1]})] <= rules["I3"]["anchor_walk_m"]).any(axis=1) for o in options]
        allowed = np.array([o["headway_min"] == 10 or lines[o["line"]]["type"] == "I2" for o in options])
        scores = {"B1": np.array([people[m].sum() for m in near]), "B2": np.array([left["base"][m].sum() for m in near])}
        plans, reports = {}, []
        for label, budget in config["budgets_vehicle_hours"].items():
            args = (cost, exclusion, budget)
            plans[label, "B0"] = np.array([], int)
            for b in ("B1", "B2"):
                plans[label, b] = ranked(scores[b], *args, allowed)
            plans[label, "B3"] = greedy(flat["base"], left["base"].ravel(), *args)
            for name, k in [("B4", 1), *((f"P1_x{k}", k) for k in config["elderly_weights"])]:
                plans[label, name], r = solve(flat["base"], (left["base"] + (k - 1) * elderly).ravel(), *args, rules["solver"]["time_limit_s"])
                reports.append({"budget": label, "method": name, "setting": "base", **r})
            args = (cost_slow, exclusion, budget)
            plans[label, "B3_yellow_1.25"] = greedy(flat["yellow_1.25"], left["yellow_1.25"].ravel(), *args)
            plans[label, "B4_yellow_1.25"], r = solve(flat["yellow_1.25"], left["yellow_1.25"].ravel(), *args, rules["solver"]["time_limit_s"])
            reports.append({"budget": label, "method": "B4_yellow_1.25", "setting": "yellow_1.25", **r})
        log("plans chosen " + json.dumps(reports))

        jobs = [(p, s) for p in plans for s in settings if len(plans[p])]
        done = dict(zip(jobs, pool.map(reached, [(settings[s], scenario, tuple(int(j) for j in plans[p])) for p, s in jobs])))
        log(f"{len(jobs)} plan x setting results")

    # Small problem by hand: the five best new lines at every headway.
    alone = left["base"].ravel() @ flat["base"]
    best_lines = sorted({o["line"] for o in options if lines[o["line"]]["type"] == "I3"}, key=lambda n: -max(alone[j] for j, o in enumerate(options) if o["line"] == n))[:5]
    small = np.array([j for j, o in enumerate(options) if o["line"] in best_lines])
    ex = [exclusion[j] for j in small]
    small_budget = int(sum(cost[j] for j in small if options[j]["headway_min"] == 10) * 0.6)
    by_hand, combos = exhaustive(flat["base"][:, small], left["base"].ravel(), cost[small], ex, small_budget)
    by_solver = solve(flat["base"][:, small], left["base"].ravel(), cost[small], ex, small_budget)[1]["objective"]

    rows, summary, lost, not_union = [], [], 0, 0
    for (label, method), pick in plans.items():
        own = "yellow_1.25" if method.endswith("yellow_1.25") else "base"
        for s in settings:
            now = done.get(((label, method), s), base[s])
            gain = now & ~base[s]
            lost += int((base[s] & ~now).sum())
            if s == own:
                union = singles[own][:, :, pick].any(axis=2)
                not_union += int((union & ~now).sum())
                approx = float((left[own] * union).sum())
            for i, w in enumerate(WINDOWS):
                rows += gaps.count(gain[:, i], zones, budget=label, method=method, setting=s, window=w, measure="gained")
                rows += gaps.count(now[:, i], zones, budget=label, method=method, setting=s, window=w, measure="reached")
                rows += gaps.count(gain[:, i] & beside, zones, budget=label, method=method, setting=s, window=w, measure="gained_beside_excluded_routes")
        c = cost_slow if own != "base" else cost
        spent = {k: int(sum(c[j] for j in pick if lines[options[j]["line"]]["corridor"] == k)) for k in dict.fromkeys(corridor)}
        kinds = {k: int(sum(c[j] for j in pick if lines[options[j]["line"]]["type"].startswith(k))) for k in ("I1", "I2", "I3")}
        final = done.get(((label, method), own), base[own]) & ~base[own]
        summary.append({"budget": label, "budget_vehicle_hours": config["budgets_vehicle_hours"][label], "method": method, "options": len(pick), "vehicle_hours": int(c[pick].sum()),
                        "sum_of_single_effects": approx, "gained_rerouted": float((people[:, None] * final).sum() / 2),
                        **{f"vh_{k}": v for k, v in {**spent, **kinds}.items()}, "chosen": ";".join(options[j]["option_id"] for j in pick)})
    pd.DataFrame(summary).rename(columns={"sum_of_single_effects": "gained_union_of_singles"}).to_csv(out / "plans.csv", index=False, lineterminator="\n")
    table = pd.DataFrame([{"option_id": o["option_id"], "line_id": lines[o["line"]]["line_id"], "type": lines[o["line"]]["type"], "station_id": lines[o["line"]]["station_id"],
                           "corridor": lines[o["line"]]["corridor"], "headway_min": o["headway_min"], "vehicle_hours": o["vehicle_hours"], "vehicle_hours_yellow_1.25": int(cost_slow[j]),
                           "gained_alone": float(alone[j]), "gained_alone_yellow_1.25": float(left["yellow_1.25"].ravel() @ flat["yellow_1.25"][:, j])} for j, o in enumerate(options)])
    table.to_csv(out / "options.csv", index=False, lineterminator="\n")
    pd.DataFrame(reports).to_csv(out / "solver.csv", index=False, lineterminator="\n")
    np.savez_compressed(out / "option_effects.npz", **{f"gained_{k}": np.packbits(v, axis=2) for k, v in singles.items()}, options=np.array([o["option_id"] for o in options]),
                        **{f"baseline_{k}": v for k, v in base.items()})
    metrics = pd.DataFrame(rows)
    over = [s["budget"] + s["method"] for s in summary if s["vehicle_hours"] > s["budget_vehicle_hours"]]
    twice = [f"{k}" for k, p in plans.items() if len({exclusion[j] for j in p}) < len(p)]
    checks = {"baseline": [int(people[base["base"][:, i]].sum()) for i in (0, 1)], "baseline_expected_from_P04": config["expected_baseline"],
              "zone_windows_lost": lost, "zone_windows_in_single_effect_but_not_in_plan": not_union, "over_budget": over, "exclusion_broken": twice,
              "exhaustive": {"combinations": combos, "best": by_hand, "solver": by_solver}, "all_optimal": all(r["status"] == "optimal" for r in reports),
              "shifted_stations_over_250m_from_streets": off, "holdouts_used": [s for s in config["scenarios"] if s.startswith("H")]}
    checks["passed"] = (checks["baseline"] == config["expected_baseline"] and not lost and not not_union and not over and not twice
                        and abs(by_hand - by_solver) < 0.5 and checks["all_optimal"] and not checks["holdouts_used"])
    solver = {"name": "HiGHS via scipy.optimize.milp", "scipy": scipy.__version__, "time_limit_s": rules["solver"]["time_limit_s"], "reports": reports}
    return metrics, checks, solver
