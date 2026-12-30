"""Robust feeder plans (P2, P2-M) against single-scenario plans: runs E04 and E06.

Stage A chooses plans from the training scenarios N1-N4 only. Stage B reads those plans from a committed file and
evaluates them in the holdouts H01-H05; the holdout oracles it solves are yardsticks and never change a plan.
A `case` is a network scenario with optional corridor weights (H04); a `variant` is a way of choosing plans.
"""
import hashlib
import itertools
import json
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import scipy
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from metrolink import feeders, gaps, network
from metrolink.registry import ROOT
from metrolink.routing import MAX_SNAP_M
from metrolink.scenarios import H04_WEIGHTS, SCENARIOS, WINDOWS, open_stations

ELEVEN = ("base", "run_0.9", "run_1.1", *(f"shift_{m}_{d}" for m in (100, 250) for d in "ENWS"))
CASES = {s: (s, {}) for s in SCENARIOS if s != "N0"} | {f"H04_{c}_{f:g}": ("N1", {c: f}) for w in H04_WEIGHTS for c, f in w.items()}


def solve_robust(values, weights, cost, exclusion, budget, best=None, tie="total", time_limit=120):
    """Plan with the smallest largest regret against `best` (P2), or without `best` the largest smallest gain (P2-M).

    `values`, `weights`: per scenario rows x options and people per row. Ties: largest total gain, then lowest cost;
    `tie="cheapest"` skips the total. Returns (options, report).
    """
    n, parts, at = len(cost), [], len(cost)
    labels = {g: i for i, g in enumerate(dict.fromkeys(exclusion))}
    row, col, val, upper = [], [], [], []

    def add(r, c, v, ub):
        k = len(upper)
        row.extend(np.asarray(r) + k); col.extend(c); val.extend(v); upper.extend(ub)

    for value, weight in zip(values, weights):
        rows = value.any(axis=1) & (weight > 0)
        patterns, inverse = np.unique(np.packbits(value[rows], axis=1), axis=0, return_inverse=True)
        w = np.bincount(inverse.ravel(), weight[rows], len(patterns))
        v = np.unpackbits(patterns, axis=1, count=n).astype(bool) if len(patterns) else np.zeros((0, n), bool)
        r, c = np.nonzero(v)
        add(np.r_[np.arange(len(v)), r], np.r_[at + np.arange(len(v)), c], np.r_[np.ones(len(v)), -np.ones(len(r))], [0.0] * len(v))
        parts.append((at, w))
        at += len(v)
    t = at
    add([labels[g] for g in exclusion], np.arange(n), np.ones(n), [1.0] * len(labels))
    add(np.zeros(n, int), np.arange(n), cost, [budget])
    for i, (a, w) in enumerate(parts):           # regret: best - gain <= t; smallest gain: t <= gain
        add(np.zeros(len(w) + 1, int), np.r_[a + np.arange(len(w)), t], np.r_[-w, -1.0 if best is not None else 1.0], [-best[i] if best is not None else 0.0])
    A = coo_matrix((val, (row, col)), shape=(len(upper), t + 1)).tocsr()
    limits = [LinearConstraint(A, -np.inf, upper)]
    integrality = np.r_[np.ones(n), np.zeros(t + 1 - n)]
    low, high = np.r_[np.zeros(t), -np.inf], np.r_[np.ones(t), np.inf]
    options = {"time_limit": time_limit, "mip_rel_gap": 0}
    total = np.zeros(t + 1)
    for a, w in parts:
        total[a:a + len(w)] = w
    sign = 1.0 if best is not None else -1.0
    clock, target = time.time(), np.r_[np.zeros(t), sign]
    first = milp(target, constraints=limits, integrality=integrality, bounds=Bounds(low, high), options=options)
    if first.x is None:
        raise RuntimeError(first.message)
    out, status = first, [first.status]
    if first.status == 0:
        (high if best is not None else low)[t] = sign * first.fun + sign * 0.25
        for goal in ([-total] if tie == "total" else []) + [np.r_[cost, np.zeros(t + 1 - n)]]:
            nxt = milp(goal, constraints=limits, integrality=integrality, bounds=Bounds(low, high), options=options)
            status.append(nxt.status)
            if nxt.x is None:
                break
            out = nxt
            if nxt.status:
                break
            limits = limits + [LinearConstraint(goal[None], -np.inf, nxt.fun + 0.25)]
    return np.flatnonzero(out.x[:n] > 0.5), {
        "status": "optimal" if not any(status) else "time limit", "gap": float(first.mip_gap or 0), "objective": float(sign * first.fun),
        "tie_steps": ";".join("optimal" if s == 0 else "time limit" for s in status[1:]), "seconds": round(time.time() - clock, 1)}


def robust_exhaustive(values, weights, cost, exclusion, budget, best=None):
    """Smallest largest regret (or largest smallest gain) over all combinations; small problems only."""
    groups = {}
    for j, g in enumerate(exclusion):
        groups.setdefault(g, [None]).append(j)
    found, count = np.inf, 0
    for combo in itertools.product(*groups.values()):
        p = [j for j in combo if j is not None]
        if cost[p].sum() <= budget:
            count += 1
            gains = [w[v[:, p].any(axis=1)].sum() for v, w in zip(values, weights)]
            found = min(found, max(b - g for b, g in zip(best, gains)) if best is not None else -min(gains))
    return float(found if best is not None else -found), count


def replacements(pick, opened, options, lines):
    """DEC009 sensitivity: feeders to a closed station run to the back-up station of the same first stop instead.

    Only lines already among the candidates are used, at the densest headway that costs no more. (kept + new, unserved)
    """
    kept = [j for j in pick if lines[options[j]["line"]]["station_id"] in opened]
    used, out, idle = {options[j]["line"] for j in kept}, list(kept), []
    for j in (j for j in pick if j not in kept):
        l = lines[options[j]["line"]]
        same = [n for n, m in enumerate(lines) if l["type"] == m["type"] == "I3" and n not in used and m["station_id"] in opened
                and m["patterns"][0]["stops"][0] == l["patterns"][0]["stops"][0]]
        choice = [k for k, o in enumerate(options) if same and o["line"] == min(same, key=lambda n: lines[n]["drive_m"]) and o["vehicle_hours"] <= options[j]["vehicle_hours"]]
        if choice:
            best = min(choice, key=lambda k: options[k]["headway_min"])
            out.append(best); used.add(options[best]["line"])
        else:
            idle.append(j)
    return sorted(out), idle


def h4_verdict(table):
    """Pre-registered reading of H4 (config `h4_rule`) from the regret table of the holdout run."""
    out = {}
    t = table[table.method.isin(["B4", "P2"])]
    def worse(d, column):            # P2 minus B4, turned so that positive = P2 better
        v = d.groupby("method")[column]
        return float(v.min().P2 - v.min().B4) if column in ("gained", "gained_approx") else float(v.max().B4 - v.max().P2)
    for budget in t.budget.unique():
        out[budget] = {}
        b = t[t.budget == budget]
        base = b[(b.variant == "base") & (b.setting == "base")]
        for name, columns in (("worst_gain", ("gained", "gained_approx")), ("max_regret", ("regret", "regret_approx"))):
            r = {"P2_better_by": worse(base, columns[0]), "P2_better_by_approx": worse(base, columns[1]),
                 "smallest_over_11_settings": min(worse(b[(b.variant == "base") & (b.setting == s)], columns[0]) for s in ELEVEN),
                 "without_yellow": worse(b[(b.variant == "without_yellow") & (b.setting == "base")], columns[0]),
                 "yellow_1.25": worse(b[(b.variant == "yellow_1.25") & (b.setting == "yellow_1.25")], columns[0])}
            r["supported"] = all(r[k] > 0 for k in ("P2_better_by", "P2_better_by_approx", "smallest_over_11_settings"))
            r["main_conclusion"] = r["supported"] and r["without_yellow"] > 0 and r["yellow_1.25"] > 0
            for part, keep in (("H01_only", base.case == "H01"), ("without_H01", base.case != "H01")):
                r[part] = worse(base[keep], columns[0])
            out[budget][name] = r
    for name in ("worst_gain", "max_regret"):
        out[name] = {k: sum(out[b][name][k] for b in t.budget.unique()) for k in ("supported", "main_conclusion")}
    n = t.budget.nunique()
    out["H4"] = next((v for v, ok in (("main conclusion", any(out[m]["main_conclusion"] == n for m in ("worst_gain", "max_regret"))),
                                      ("supported at the main setting only", any(out[m]["supported"] == n for m in ("worst_gain", "max_regret"))),
                                      ("mixed", any(out[m]["supported"] for m in ("worst_gain", "max_regret")))) if ok), "not supported")
    return out


class Study:
    """Prepared network, worker pool and cache of rerouting results."""

    def __init__(self, config, log):
        self.config, self.log, self.settings = config, log, config["settings"]
        self.rules = json.loads((ROOT / "configs" / config["rules"]).read_text(encoding="utf-8"))
        cand = json.loads((ROOT / config["candidates"]).read_text(encoding="utf-8"))
        cand |= {"terminal_walk_m": self.rules["terminal_walk_m"], "phases": self.rules["phases"]}
        self.net, trips, _ = gaps.prepare(config)
        headways = sorted({SCENARIOS[CASES[c][0]].headway for c in config["scenarios_run"]})
        shared, self.off, _ = feeders.shared_network(self.net, cand, trips, {tuple(s.get("shift_m", (0, 0))) for s in self.settings.values()},
                                                     "yellow_east", headways, max(feeders.keep(s) for s in self.settings.values()))
        self.options, self.lines, self.zones = cand["options"], shared["lines"], self.net.zones
        self.group = {k: v.astype(float) for k, v in gaps.people(self.zones).items()}
        self.corridor = self.zones.corridor.to_numpy()
        self.cost = {"base": np.array([o["vehicle_hours"] for o in self.options]),
                     "yellow_1.25": feeders.slow_costs(self.lines, self.options, shared["slow"], 1.25, self.rules)}
        self.exclusion = [self.lines[o["line"]]["exclusion"] for o in self.options]
        self.line_corridor = np.array([self.lines[o["line"]]["corridor"] for o in self.options])
        self.opened = {s: set(open_stations(self.net.stations, SCENARIOS[s])) for s in SCENARIOS}
        self.effects, self.done = {}, {}
        self.pool = ProcessPoolExecutor(config["workers"], initializer=feeders._init, initargs=(shared,))
        log("network, trips and candidate stops ready")

    def running(self, pick, scenario):
        """Options of a plan that run in the scenario."""
        return tuple(int(j) for j in pick if self.lines[self.options[j]["line"]]["station_id"] in self.opened[scenario])

    def reroute(self, jobs):
        """Fill the cache for (setting name, scenario, options)."""
        todo = sorted({(s, sc, self.running(p, sc)) for s, sc, p in jobs} - self.done.keys())
        if todo:
            self.done.update(zip(todo, self.pool.map(feeders.reached, [(self.settings[s], sc, p) for s, sc, p in todo])))
            self.log(f"{len(todo)} plan or baseline results")

    def baseline(self, setting, scenario):
        return self.done[setting, scenario, ()]

    def gain(self, setting, scenario, pick):
        return self.done[setting, scenario, self.running(pick, scenario)] & ~self.baseline(setting, scenario)

    def singles(self, needed):
        """zones x windows x options gained, per (setting, scenario): read from an earlier run where the config names one, else rerouted."""
        names = [o["option_id"] for o in self.options]
        self.reroute([(s, sc, ()) for s, sc in needed])
        for s, sc in needed:
            source = self.config.get("effects_from", {}).get(f"{s}|{sc}")
            if source:
                path = ROOT / source["path"]
                if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
                    raise ValueError(f"{path} changed")
                with np.load(path) as f:
                    if f["options"].tolist() != names or (f[source["baseline"]] != self.baseline(s, sc)).any():
                        raise ValueError(f"{path}: other options or baseline")
                    self.effects[s, sc] = np.unpackbits(f[source["gained"]], axis=2, count=len(names)).astype(bool)
                continue
            jobs = [j for j in range(len(names)) if self.running([j], sc)]
            found = list(self.pool.map(feeders.reached, [(self.settings[s], sc, (j,)) for j in jobs], chunksize=4))
            out = np.zeros((len(self.zones), 2, len(names)), bool)
            for j, d in zip(jobs, found):
                out[:, :, j] = d & ~self.baseline(s, sc)
            self.effects[s, sc] = out
            self.log(f"{len(jobs)} running options rerouted one by one, {s} {sc}")

    # A variant combines (setting, population group) parts, an area and the candidates allowed.
    def parts(self, variant):
        return [tuple(p) for p in self.config["variants"][variant]["parts"]]

    def weight(self, variant, case):
        """Per part: people per zone counted in this case."""
        area = np.ones(len(self.zones))
        for c, f in CASES[case][1].items():
            area[self.corridor == c] = f
        if self.config["variants"][variant].get("without"):
            area[self.corridor == self.config["variants"][variant]["without"]] = 0
        return [self.group[g] * area for _, g in self.parts(variant)]

    def problem(self, variant, case):
        """(value, weight) of the coverage problem: zone x window rows not yet reached."""
        v = self.config["variants"][variant]
        allowed = self.line_corridor != v.get("without")
        sc, value, weight = CASES[case][0], [], []
        for (s, _), w in zip(self.parts(variant), self.weight(variant, case)):
            value.append(self.effects[s, sc].reshape(-1, len(self.options)) & allowed)
            weight.append((np.repeat(w[:, None], 2, axis=1) * ~self.baseline(s, sc) / 2).ravel())
        return np.vstack(value), np.concatenate(weight)

    def costs(self, variant):
        return self.cost[self.config["variants"][variant].get("cost", "base")]

    def people(self, variant, case, pick, setting=None):
        """People gained by a rerouted plan, mean of both windows. `setting` replaces the variant's own setting."""
        return sum(float((w[:, None] * self.gain(setting or s, CASES[case][0], pick)).sum() / 2)
                   for (s, _), w in zip(self.parts(variant), self.weight(variant, case)))

    def settings_of(self, variant):
        return self.config["variants"][variant].get("evaluate", [None])


def own(variant, setting, st):
    return setting or "+".join(dict.fromkeys(s for s, _ in st.parts(variant)))


def committed_plans(source, options):
    """{(variant, budget, method): options} from a plan file whose hash is in the config."""
    path = ROOT / source["path"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        raise ValueError(f"{path} is not the committed plan file")
    number = {o["option_id"]: j for j, o in enumerate(options)}
    return {(p["variant"], p["budget"], p["method"]): np.array([number[x] for x in p["options"]], int) for p in json.loads(path.read_text(encoding="utf-8"))["plans"]}


def responses(st, plans, cases, limit, reports):
    """Rows for the two DEC009 sensitivities, main setting: feeders of closed stations rerouted, or their hours spent again."""
    found = []
    for (v, b, m), p in plans.items():
        if v != "base":
            continue
        for c in (c for c in cases if not CASES[c][1]):
            running = np.array(st.running(p, c), int)
            idle = int(st.cost["base"][p].sum() - st.cost["base"][running].sum())
            moved, unserved = replacements(p, st.opened[c], st.options, st.lines)
            value, weight = st.problem(v, c)
            used = {st.exclusion[j] for j in running}
            free = np.array([g not in used for g in st.exclusion])
            again, r = feeders.solve(value & free, np.where(value[:, running].any(axis=1), 0, weight), st.cost["base"], st.exclusion, idle, limit) if idle else (np.array([], int), None)
            if r:
                reports.append({"variant": v, "budget": b, "method": f"{m}_refund_{c}", **r})
            found.append(((b, m, c), idle, {"as_planned": p, "other_station": np.array(moved, int), "hours_spent_again": np.r_[running, again]}, len(unserved)))
    st.reroute([("base", CASES[c][0], q) for (_, _, c), _, qs, _ in found for q in qs.values()])
    return [{"budget": b, "method": m, "case": c, "response": k, "vehicle_hours_idle_as_planned": idle, "vehicle_hours": int(st.cost["base"][q].sum()),
             "feeders_left_unserved": unserved if k == "other_station" else "", "gained": st.people("base", c, q)}
            for (b, m, c), idle, qs, unserved in found for k, q in qs.items()]


def people_rows(st, plans, networks, settings_by_variant, beside):
    """Long-format counts by corridor and age: baselines, and people gained by every plan."""
    rows = []
    for s in sorted({x for v in settings_by_variant.values() for x in v}):
        for sc in networks:
            for i, w in enumerate(WINDOWS):
                rows += gaps.count(st.baseline(s, sc)[:, i], st.zones, variant="", budget="", method="B0", setting=s, scenario=sc, window=w, measure="reached")
    for (v, b, m), p in plans.items():
        for s in settings_by_variant.get(v, []):
            for sc in networks:
                for i, w in enumerate(WINDOWS):
                    g, label = st.gain(s, sc, p)[:, i], {"variant": v, "budget": b, "method": m, "setting": s, "scenario": sc, "window": w}
                    rows += gaps.count(g, st.zones, **label, measure="gained")
                    if s == "base":
                        rows += gaps.count(g & beside, st.zones, **label, measure="gained_beside_excluded_routes")
    return rows


def near_excluded_routes(net):
    """Zones within 500 m walking of a stop of a route left out by DEC004."""
    kept = {(r["SubRouteUID"], r["Direction"]) for r in net.stop_of_route}
    other = np.array(list(network.stop_positions([r for r in network.read_json("D002", "stop_of_route.json") if (r["SubRouteUID"], r["Direction"]) not in kept]).values()))
    other = other[net.walk.tree.query(other)[0] <= MAX_SNAP_M]
    return np.isfinite(net.walk.distances(net.zones[["x_3826", "y_3826"]].to_numpy(float), other, limit=500)).any(axis=1)


def check(st, chosen, budgets, cases, reports, stage_b):
    """Automatic checks; `chosen` = {(variant, budget, name, case or None): options} including the oracles."""
    old = json.loads((ROOT / "docs/evidence/P03_scenario_checks.json").read_text(encoding="utf-8"))["median_over_15min_people"]
    everyone = st.group["all"]
    wrong = [[sc, w, c] for (s, sc, p) in st.done if s == "base" and not p for i, w in enumerate(WINDOWS) for c in np.unique(st.corridor)
             if int(everyone[(st.corridor == c) & ~st.baseline(s, sc)[:, i]].sum()) != old[sc][w][c]]
    lost = sum(int((st.baseline(s, sc) & ~d).sum()) for (s, sc, _), d in st.done.items())
    not_union, over, twice = 0, [], []
    for (v, b, m, only), p in chosen.items():
        over += [[v, b, m]] if st.costs(v)[p].sum() > budgets[b] else []
        twice += [[v, b, m]] if len({st.exclusion[j] for j in p}) < len(p) else []
        for s, _ in st.parts(v):
            for sc in {CASES[c][0] for c in ([only] if only else cases)}:
                not_union += int((st.effects[s, sc][:, :, p].any(axis=2) & ~st.gain(s, sc, p)).sum())
    out = {"baselines_differing_from_P03": wrong, "zone_windows_lost": lost, "zone_windows_in_single_effect_but_not_in_plan": not_union, "over_budget": over,
           "exclusion_broken": twice, "solves": len(reports), "not_proved_optimal": [[r["variant"], r["budget"], r["method"], r["gap"]] for r in reports if r["status"] != "optimal"],
           "shifted_stations_over_250m_from_streets": st.off, "holdouts_used_to_choose_plans": [] if stage_b else [c for c in cases if c.startswith("H")]}
    out["passed"] = not (wrong or lost or not_union or over or twice or out["holdouts_used_to_choose_plans"])
    if not stage_b and "base" in st.config["variants"]:          # small problem by hand: the five best new lines at every headway
        value, weight = zip(*(st.problem("base", c) for c in cases))
        alone = weight[0] @ value[0]
        new = [n for n, l in enumerate(st.lines) if l["type"] == "I3"]
        score = {n: max(alone[j] for j, o in enumerate(st.options) if o["line"] == n) for n in new}
        # The best line of each station group, so that the scenarios really disagree.
        ends = [next(n for n in sorted(new, key=lambda n: -score[n]) if st.lines[n]["station_group"] == g) for g in ("Y", "RL", "RK7-8", "RK2-6", "operating")]
        small = np.array([j for j, o in enumerate(st.options) if o["line"] in ends])
        cost, ex = st.cost["base"][small], [st.exclusion[j] for j in small]
        budget = int(sum(c for c, j in zip(cost, small) if st.options[j]["headway_min"] == 10) * 0.6)
        value = [v[:, small] for v in value]
        top = [feeders.exhaustive(v, w, cost, ex, budget)[0] for v, w in zip(value, weight)]
        hand = {"regret": robust_exhaustive(value, weight, cost, ex, budget, top), "maximin": robust_exhaustive(value, weight, cost, ex, budget)}
        solved = {"regret": solve_robust(value, weight, cost, ex, budget, top)[1]["objective"], "maximin": solve_robust(value, weight, cost, ex, budget)[1]["objective"]}
        out["exhaustive"] = {k: {"combinations": n, "best": b, "solver": solved[k]} for k, (b, n) in hand.items()}
        out["passed"] = out["passed"] and all(abs(b - solved[k]) < 0.5 for k, (b, _) in hand.items())
    return out


def run(config, out, log):
    """(metrics, checks, solver report) of one stage: A chooses plans in N1-N4, B evaluates committed plans in holdouts."""
    st = Study(config, log)
    cases, variants, limit = config["scenarios_run"], list(config["variants"]), st.rules["solver"]["time_limit_s"]
    budgets, reports, plans, oracle, best = config["budgets_vehicle_hours"], [], {}, {}, {}
    holdout = bool(config.get("plans"))
    if holdout:
        plans = {k: p for k, p in committed_plans(config["plans"], st.options).items() if k[0] in variants}
    elif any(c.startswith("H") for c in cases):
        raise ValueError("plans may not be chosen with holdouts")

    try:
        networks = list(dict.fromkeys(CASES[c][0] for c in cases))
        settings = {v: list(dict.fromkeys([s for s, _ in st.parts(v)] + [e for e in st.settings_of(v) if e])) for v in variants}
        everywhere = sorted({x for names in settings.values() for x in names} | set(config.get("thresholds", [])))
        st.reroute([(s, sc, ()) for s in everywhere for sc in networks])
        st.singles(list(dict.fromkeys((s, sc) for v in variants for s, _ in st.parts(v) for sc in networks)))
        np.savez_compressed(out / "option_effects.npz", options=np.array([o["option_id"] for o in st.options]),
                            **{f"gained|{s}|{sc}": np.packbits(e, axis=2) for (s, sc), e in st.effects.items()},
                            **{f"baseline|{s}|{sc}": st.baseline(s, sc) for s, sc in st.effects})
        problems = {(v, c): st.problem(v, c) for v in variants for c in cases}
        for v in variants:
            cost = st.costs(v)
            for label, budget in budgets.items():
                args = (cost, st.exclusion, budget)

                def note(method, r):
                    reports.append({"variant": v, "budget": label, "method": method, **r})

                for c in cases:
                    oracle[v, label, c], r = feeders.solve(*problems[v, c], *args, limit)
                    best[v, label, c] = r["objective"]
                    note(f"oracle_{c}", r)
                if holdout:
                    continue
                values, weights = zip(*(problems[v, c] for c in cases))
                top = [best[v, label, c] for c in cases]
                plans[v, label, "B4"] = oracle[v, label, "N1"]
                plans[v, label, "P2"], r = solve_robust(values, weights, *args, top, time_limit=limit)
                note("P2", r)
                if v == "base":
                    plans[v, label, "B3"] = feeders.greedy(*problems[v, "N1"], *args)
                    plans[v, label, "P2-M"], r = solve_robust(values, weights, *args, None, time_limit=limit)
                    note("P2-M", r)
                    plans[v, label, "P2_cheapest_tie"], r = solve_robust(values, weights, *args, top, tie="cheapest", time_limit=limit)
                    note("P2_cheapest_tie", r)
        log("plans ready " + json.dumps([{k: r[k] for k in ("variant", "budget", "method", "status", "gap", "seconds")} for r in reports if r["status"] != "optimal" or r["seconds"] > 5]))
        ids = lambda p: [st.options[j]["option_id"] for j in p]
        if not holdout:            # written before any other evaluation
            (out / "plans.json").write_text(json.dumps({"chosen_from": cases, "plans": [
                {"variant": v, "budget": b, "method": m, "vehicle_hours": int(st.costs(v)[p].sum()), "options": ids(p)} for (v, b, m), p in plans.items()]},
                ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")

        jobs = []
        for v in variants:
            for c in cases:
                for (w, b, m), p in plans.items():
                    if w == v:
                        jobs += [(s, CASES[c][0], p) for s in settings[v]]
                jobs += [(s, CASES[c][0], oracle[v, b, c]) for s in settings[v] for b in budgets]
        kept = {k: p for k, p in committed_plans(config["reference_plans"], st.options).items() if k[0] == "base"} if config.get("reference_plans") else {}
        jobs += [(s, sc, p) for p in kept.values() for s in everywhere for sc in networks]
        st.reroute(jobs)

        rows = []
        for v in variants:
            for b in budgets:
                mine = {m: p for (w, k, m), p in plans.items() if (w, k) == (v, b)}
                if v != "without_yellow":          # E04's plans in this variant's setting
                    mine |= {f"E04:{m}": p for (_, k, m), p in kept.items() if k == b}
                for s in st.settings_of(v):
                    for c in cases:
                        gains = {m: st.people(v, c, p, s) for m, p in mine.items()}
                        known = st.people(v, c, oracle[v, b, c], s)
                        reference = max([known, *gains.values()])
                        value, weight = problems[v, c]
                        for m, p in mine.items():
                            approx = float(weight[value[:, p].any(axis=1)].sum())
                            rows.append({"variant": v, "budget": b, "method": m, "setting": own(v, s, st), "case": c, "vehicle_hours": int(st.costs(v)[p].sum()),
                                         "vehicle_hours_idle": int(st.costs(v)[[j for j in p if j not in st.running(p, CASES[c][0])]].sum()), "gained": gains[m], "gained_approx": approx,
                                         "oracle_gained": known, "oracle_approx": best[v, b, c], "regret": reference - gains[m], "regret_approx": best[v, b, c] - approx})
        table = pd.DataFrame(rows)
        table.to_csv(out / "regret.csv", index=False, lineterminator="\n")
        log("regret table written")

        if config.get("responses"):
            pd.DataFrame(responses(st, plans, cases, limit, reports)).to_csv(out / "closed_station_responses.csv", index=False, lineterminator="\n")
        metrics = people_rows(st, plans, networks, settings, near_excluded_routes(st.net))
        if kept:
            metrics += people_rows(st, {("E04", b, m): p for (_, b, m), p in kept.items()}, networks, {"E04": everywhere}, np.zeros(len(st.zones), bool))
        chosen = {(*k, None): p for k, p in plans.items()} | {(v, b, f"oracle_{c}", c): p for (v, b, c), p in oracle.items()}
        checks = check(st, chosen, budgets, cases, reports, holdout)
        if holdout:
            verdict = h4_verdict(table)
            (out / "h4.json").write_text(json.dumps(verdict, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        pd.DataFrame(reports).to_csv(out / "solver.csv", index=False, lineterminator="\n")
        pd.DataFrame([{"variant": v, "budget": b, "method": m, "options": len(p), "vehicle_hours": int(st.costs(v)[p].sum()),
                       **{f"vh_{k}": int(st.costs(v)[p][st.line_corridor[p] == k].sum()) for k in dict.fromkeys(st.corridor)}, "chosen": ";".join(ids(p))}
                      for (v, b, m), p in [*plans.items(), *((k[:2] + (f"oracle_{k[2]}",), p) for k, p in oracle.items())]]).to_csv(out / "plans.csv", index=False, lineterminator="\n")
        solver = {"name": "HiGHS via scipy.optimize.milp", "scipy": scipy.__version__, "time_limit_s": limit, "reports": reports}
        return pd.DataFrame(metrics), checks, solver
    finally:
        st.pool.shutdown(cancel_futures=True)
