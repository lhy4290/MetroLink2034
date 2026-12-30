"""Build app/index.html: one static page that shows the outputs of VALIDATED runs (DEC010).

Nothing is estimated here. Every table comes from a registered artifact whose hash is checked, and the map is drawn
from the travel times of the validated E02 run only after its totals reproduce the published counts. Travel times of
single zones never reach the page (DEC008). Without `runs/` or the raw boundaries the page is built without a map.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from metrolink.registry import ROOT, read
from metrolink.scenarios import SCENARIOS, open_stations
from metrolink.transform import CORRIDORS, sha256

SRC, PAGE = ROOT / "app" / "src", ROOT / "app" / "index.html"
AREAS, GROUPS = ["all", *CORRIDORS], ["all", "under65", "65plus"]
THRESHOLDS, MODELS = [10, 15, 20, 30], ["M1", "M2_am", "M2_pm"]
BUILD, HOLDOUT = ["N0", "N1", "N2", "N3", "N4"], ["H01", "H02", "H03", "H05"]
METHODS, BUDGETS = ["B4", "P2", "B3", "P2-M"], ["low", "mid", "high"]
CHECKS = ["base", "run_0.9", "run_1.1", *(f"shift_{m}_{d}" for m in (100, 250) for d in "ENSW")]


class Source:
    """Registered artifacts of validated runs, read only when their bytes match the registry."""

    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.runs = {r["run_id"]: r for r in read("runs", root)[1]}
        self.valid = [k for k, r in self.runs.items() if r["validation_status"] == "VALIDATED" and r["status"] == "SUCCEEDED"]
        self.artifacts = {Path(a["path"]).name: a for a in read("artifacts", root)[1]
                          if a["status"] == "VALIDATED" and a["run_id"] in self.valid}
        self.used = {}

    def path(self, name):
        if name not in self.artifacts:
            raise ValueError(f"{name}: not a validated artifact of a validated run")
        a = self.artifacts[name]
        path = self.root / a["path"]
        if sha256(path) != a["sha256"]:
            raise ValueError(f"{name}: bytes differ from registry/artifacts.csv")
        self.used[name] = a["run_id"]
        return path

    def table(self, name):
        return pd.read_csv(self.path(name), keep_default_na=False)

    def output(self, experiment, name):
        """A file of the validated run of `experiment` that is too large for Git, or None if it is not on this computer."""
        run, = [k for k in self.valid if self.runs[k]["experiment_id"] == experiment]
        folder = self.root / "runs" / run
        if not (folder / name).exists() or not (folder / "manifest.json").exists():
            return None
        known = {o["path"]: o["sha256"] for o in json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["outputs"]}
        if sha256(folder / name) != known[f"runs/{run}/{name}"]:
            raise ValueError(f"{run}/{name}: bytes differ from the run manifest")
        return folder / name


def number(x):
    x = float(x)
    return int(x) if x.is_integer() else x      # not rounded here: the page rounds once, like the reports


def same(a, b, what):
    if a != b:
        raise ValueError(f"{what}: {a} != {b}")


def gaps(src):
    """People reached per scenario, threshold, model, area and group, the gap classes, and ranges over the 11 checks."""
    e1, e2 = src.table("P04_E01_metrics.csv"), src.table("P04_E02_metrics.csv")
    e4, e6, hold = (src.table(f"P06_{k}_metrics.csv") for k in ("E04", "E06", "E04H"))
    pop = {f"{a}|{g}": int(p) for (a, g), p in e2.groupby(["area", "group"]).population.first().items()}
    c2 = e2[e2.subset == "all"].set_index(["setting", "threshold_min", "model", "category", "area", "group"]).people.to_dict()
    bus = {}
    for t, sc in ((e4, BUILD), (e6, BUILD), (hold, HOLDOUT)):
        t = t[(t.method == "B0") & (t.measure == "reached") & t.scenario.isin(sc)]
        for r in t.itertuples():
            tau, setting = (int(r.setting[10:]), "base") if r.setting.startswith("threshold_") else (15, r.setting)
            key = (r.scenario, setting, tau, f"M2_{r.window}", r.area, r.group)
            same(bus.setdefault(key, r.people), r.people, f"baseline {key}")

    def reached(sc, setting, tau, model, a, g):
        get = lambda category: c2[setting, tau, model, category, a, g]
        n1 = get("N0_N1_newly_reached") + get("N0_N1_still_reached")
        if sc == "N0":
            return get("N0_N1_still_reached") + get("N0_N1_worsened")
        # N2-N4 only close stations of N1, so whoever reaches one there also does in N1.
        return n1 - (0 if sc == "N1" else get(f"lost_if_{sc}"))

    out, spans, classes = {}, {}, {}
    direct = e1.set_index(["scenario", "setting", "threshold_min", "model", "area", "group"]).people.to_dict()
    for sc in BUILD:
        for tau in THRESHOLDS:
            for m in MODELS:
                for a in AREAS:
                    for g in GROUPS:
                        v = int(reached(sc, "base", tau, m, a, g))
                        if sc in ("N0", "N1"):
                            same(direct[sc, "base", tau, m, a, g], v, f"E01 against E02 {sc, tau, m, a, g}")
                        elif m != "M1":
                            same(bus[sc, "base", tau, m, a, g], v, f"E04/E06 against E02 {sc, tau, m, a, g}")
                        out[f"{sc}|{tau}|{m}|{a}|{g}"] = v
        for a in AREAS:
            for g in GROUPS:
                for kind, ms in (("M1", ["M1"]), ("M2", ["M2_am", "M2_pm"])):
                    v = [int(reached(sc, s, 15, m, a, g)) for s in CHECKS for m in ms]
                    spans[f"{sc}|{kind}|{a}|{g}"] = [min(v), max(v)]
    for sc in HOLDOUT:
        for a in AREAS:
            for g in GROUPS:
                for m in MODELS[1:]:
                    out[f"{sc}|15|{m}|{a}|{g}"] = int(bus[sc, "base", 15, m, a, g])
                v = [int(bus[sc, s, 15, m, a, g]) for s in CHECKS for m in MODELS[1:]]
                spans[f"{sc}|M2|{a}|{g}"] = [min(v), max(v)]
    names = ["always_gap", "sometimes_gap", "never_gap", "lost_if_N2", "lost_if_N3", "lost_if_N4"]
    for tau in THRESHOLDS:
        for m in MODELS:
            for a in AREAS:
                for g in GROUPS:
                    classes[f"{tau}|{m}|{a}|{g}"] = [int(c2["base", tau, m, k, a, g]) for k in names]
    class_span = {}
    for kind, ms in (("M1", ["M1"]), ("M2", MODELS[1:])):
        for a in AREAS:
            for g in GROUPS:
                v = [[int(c2[s, 15, m, k, a, g]) for s in CHECKS for m in ms] for k in names]
                class_span[f"{kind}|{a}|{g}"] = [[min(x), max(x)] for x in v]
    short = e2[(e2.subset == "insufficient_data") & (e2.setting == "base") & (e2.threshold_min == 15) & (e2.category == "always_gap")]
    return {"new_access": {m: int(c2["base", 15, m, "N0_N1_newly_reached", "all", "all"]) for m in MODELS}, "population": pop, "reached": out, "range": spans, "classes": classes, "class_range": class_span, "class_names": names,
            "insufficient_always_gap": {f"{r.model}|{r.area}|{r.group}": int(r.people) for r in short.itertuples()}}


def plans(src):
    """Gains, regret, plan contents and responses of the feeder plans, as published."""
    tables = {k: src.table(f"P06_{k}_regret.csv") for k in ("E04", "E04H", "E06")}
    gain, span, regret, idle = {}, {}, {}, {}
    for t, variants in ((tables["E04"], ["base"]), (tables["E04H"], ["base", "without_yellow"]), (tables["E06"], ["without_yellow"])):
        t = t[t.variant.isin(variants) & t.method.isin(METHODS)]
        for (v, b, m, c), g in t[t.setting.isin(CHECKS)].groupby(["variant", "budget", "method", "case"]):
            same(len(g), len(CHECKS), f"settings of {v, b, m, c}")
            base, key = g[g.setting == "base"].iloc[0], f"{v}|{b}|{m}|{c}"
            gain[key], regret[key], idle[key] = number(base.gained), number(base.regret), number(base.vehicle_hours_idle)
            span[key] = [number(g.gained.min()), number(g.gained.max())]
    # P2 minus B4 in every check, paired by setting.
    margin = {}
    both = pd.concat([tables["E04"][tables["E04"].variant == "base"], tables["E04H"], tables["E06"][tables["E06"].variant == "without_yellow"]])
    both = both[both.setting.isin(CHECKS) & both.method.isin(["B4", "P2"]) & both.variant.isin(["base", "without_yellow"])]
    wide = both.pivot(index=["variant", "budget", "case", "setting"], columns="method", values="gained")
    for (v, b, c), g in (wide.P2 - wide.B4).groupby(level=[0, 1, 2]):
        margin[f"{v}|{b}|{c}"] = [number(g.xs("base", level="setting").iloc[0]), number(g.min()), number(g.max())]
    # Worst gain and largest regret over all holdout cases, H04 included.
    worst = {}
    h = tables["E04H"]
    for (v, b, m), g in h[(h.setting == "base") & h.method.isin(METHODS) & h.variant.isin(["base", "without_yellow"])].groupby(["variant", "budget", "method"]):
        worst[f"{v}|{b}|{m}"] = [number(g.gained.min()), number(g.regret.max())]
    held = {}
    hv = h[(h.variant == "without_yellow") & h.setting.isin(CHECKS) & h.method.isin(["B4", "P2"])].groupby(["budget", "setting", "method"])
    low, high = hv.gained.min().unstack(), hv.regret.max().unstack()
    for b in BUDGETS:
        w, r = (low.P2 - low.B4).loc[b], (high.B4 - high.P2).loc[b]
        held[b] = {"worst_gain": [number(w.min()), number(w.max())], "max_regret": [number(r.min()), number(r.max())]}
    # Other thresholds: plans chosen at 15 minutes, two-window mean.
    e6 = src.table("P06_E06_metrics.csv")
    t = e6[(e6.variant == "E04") & (e6.measure == "gained") & (e6.area == "all") & (e6.group == "all")
           & e6.setting.str.startswith("threshold_") & e6.method.isin(METHODS)]
    for (b, m, c, s), g in t.groupby(["budget", "method", "scenario", "setting"]):
        same(len(g), 2, f"windows of {b, m, c, s}")
        gain[f"{s}|{b}|{m}|{c}"] = number(g.people.mean())
    respond = {}
    for k in ("P06_E04_responses.csv", "P06_E04H_responses.csv"):
        for r in src.table(k).itertuples():
            if r.method in METHODS:
                respond[f"{r.budget}|{r.method}|{r.case}|{r.response}"] = number(r.gained)
    # Same-resource comparison in N1 (E03).
    e3 = src.table("P05_E03_plans.csv")
    options = src.table("P05_E03_options.csv").set_index("option_id")
    contents, n1 = {}, {}

    def describe(row):
        chosen = [x for x in row.chosen.split(";") if x]
        same(int(sum(options.vehicle_hours[x] for x in chosen)), int(row.vehicle_hours), f"vehicle-hours of {row.budget, row.method}")
        return {"hours": {c: int(getattr(row, f"vh_{c}")) for c in CORRIDORS},
                "lines": [[x, options.type[x], options.station_id[x], options.corridor[x], number(options.headway_min[x]), int(options.vehicle_hours[x])]
                          for x in chosen]}

    for r in e3.itertuples():
        if not r.method.endswith("1.25"):
            n1[f"{r.budget}|{r.method}"] = number(r.gained_rerouted)
            contents[f"{r.budget}|{r.method}"] = describe(r)
    for r in src.table("P06_E04_plans.csv").itertuples():
        if r.method in METHODS:
            contents[f"{r.budget}|{r.method}"] = describe(r)
            if r.method in ("B3", "B4"):
                same(n1[f"{r.budget}|{r.method}"], gain[f"base|{r.budget}|{r.method}|N1"], f"E03 against E04 {r.budget, r.method}")
    h4 = json.loads(src.path("P06_E04H_h4.json").read_text(encoding="utf-8"))
    ages = {}
    for file in ("P05_E03_metrics.csv", "P06_E04_metrics.csv"):
        rows = src.table(file)
        if "scenario" in rows:
            rows = rows[rows.scenario == "N1"]
        rows = rows[(rows.setting == "base") & (rows.area == "all") & (rows.measure == "gained")
                    & rows.window.isin(["am", "pm"]) & rows.group.isin(GROUPS[1:])]
        for (b, m, g), t in rows.groupby(["budget", "method", "group"]):
            if len(t) == 2 and t.window.nunique() == 2:
                ages[f"{b}|{m}|{g}"] = number(t.people.mean())
    for key in contents:
        if all(f"{key}|{g}" in ages for g in GROUPS[1:]):
            b, m = key.split("|")
            same(sum(ages[f"{key}|{g}"] for g in GROUPS[1:]), n1.get(key, gain.get(f"base|{b}|{m}|N1")), key)
    return {"ages": ages, "candidates": sorted(options.station_id.unique()), "option_count": len(options), "budgets": {r.budget: int(r.budget_vehicle_hours) for r in e3.itertuples()}, "gain": gain, "range": span, "regret": regret,
            "idle": idle, "margin": margin, "holdout": worst, "holdout_without_yellow_checks": held, "responses": respond,
            "n1": n1, "contents": contents, "h4": {b: h4[b] for b in BUDGETS}}


def zone_map(src, gap):
    """Outlines and reached/not reached per zone, or None when the inputs are not on this computer."""
    npz = src.output("E02", "outputs/times_seconds.npz")
    listed = src.output("E02", "outputs/zone_classes.csv")
    if npz is None or listed is None:
        return None
    import geopandas as gpd

    from metrolink.network import stations_current
    from metrolink.transform import OUT, raw
    try:
        shapes = gpd.read_file("zip://" + str(raw("D006") / "msa_boundary_kaohsiung.zip")).to_crs(3826)
        current = stations_current()
    except (FileNotFoundError, OSError):
        return None
    zones = pd.read_csv(OUT / "D006_study_zones.csv")
    known = {r["path"]: r["sha256"] for r in read("datasets", src.root)[1]}
    for f in ("D006_study_zones.csv", "D003_future_stations_rk.csv", "D003_future_stations_y_rl.csv"):
        same(sha256(OUT / f), known[f"data/processed/{f}"], f)
    classes = pd.read_csv(listed)
    same(list(zones.zone_id), list(classes.zone_id), "zone order")
    times = np.load(npz)
    weight = {"under65": zones.under65.to_numpy(), "65plus": zones["65plus"].to_numpy()}
    weight["all"] = weight["under65"] + weight["65plus"]
    inside = {"all": np.ones(len(zones), bool), **{c: (zones.corridor == c).to_numpy() for c in CORRIDORS}}
    masks = []
    for sc in BUILD:
        for tau in THRESHOLDS:
            for m in MODELS:
                t = times[f"{sc}|base|direct"] if m == "M1" else np.median(times[f"{sc}|base|{m[3:]}"], axis=1)
                hit = t <= tau * 60
                for a in AREAS:
                    for g in GROUPS:
                        same(int(weight[g][hit & inside[a]].sum()), gap["reached"][f"{sc}|{tau}|{m}|{a}|{g}"], f"map {sc, tau, m, a, g}")
                masks.append(hit)
    masks = np.array(masks)
    for j, m in enumerate(MODELS):      # classes drawn in the browser must equal the run's own
        hits = np.array([masks[BUILD.index(s) * 12 + THRESHOLDS.index(15) * 3 + j] for s in BUILD[1:]])
        mine = np.where(~hits.any(axis=0), "always_gap", np.where(hits.all(axis=0), "never_gap", "sometimes_gap"))
        same(int((mine != classes[f"{m}_class"]).sum()), 0, f"classes {m}")
    bits = [f"{int(''.join('1' if x else '0' for x in col), 2):015x}" for col in masks.T]

    key = next(c for c in shapes if shapes[c].astype(str).isin(set(zones.zone_id)).sum() == len(zones))
    shapes = shapes.set_index(key).loc[zones.zone_id]
    towns = shapes.assign(town=zones.town.to_numpy()).dissolve("town")
    x0, y0, x1, y1 = shapes.total_bounds
    x0, y1 = np.floor(x0), np.ceil(y1)

    def rings(geom):
        out = []
        for p in getattr(geom, "geoms", [geom]):
            for r in (p.exterior, *p.interiors):
                q = np.round((np.asarray(r.coords)[:, :2] - (x0, y1)) / (5, -5)).astype(int)
                q = q[np.r_[True, (np.diff(q, axis=0) != 0).any(axis=1)]]
                if len(q) > 3:
                    out.append(np.vstack([q[:1], np.diff(q, axis=0)]).ravel().tolist())
        return out

    planned = pd.concat([pd.read_csv(OUT / f"D003_future_stations_{k}.csv") for k in ("rk", "y_rl")])
    stations = pd.concat([current, planned.rename(columns={"x_3826": "x", "y_3826": "y"})[["station_id", "x", "y"]].assign(status="future")],
                         ignore_index=True)
    opened = {sc: set(open_stations(stations, SCENARIOS[sc])) for sc in BUILD}
    names = sorted(set(zones.town))
    return {"width": int((x1 - x0) / 5) + 1, "height": int((y1 - y0) / 5) + 1, "unit_m": 5,
            "zones": [rings(g) for g in shapes.geometry.simplify_coverage(10)], "bits": bits,
            "town": [names.index(t) for t in zones.town], "corridor": [AREAS.index(c) - 1 for c in zones.corridor],
            "insufficient": [int(x) for x in classes.insufficient_data], "towns": names,
            "town_lines": [rings(towns.geometry[t].simplify(15)) for t in names],
            "town_label": [[int((p.x - x0) / 5), int((y1 - p.y) / 5)] for p in (towns.geometry[t].representative_point() for t in names)],
            "stations": [[r.station_id, int((r.x - x0) / 5), int((y1 - r.y) / 5), int(r.status == "future"),
                          "".join("1" if r.station_id in opened[s] else "0" for s in BUILD)] for r in stations.itertuples()]}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def evidence(src):
    """Claims, runs, gates and open issues from the registry, with English text tied to the Chinese it translates."""
    en = json.loads((SRC / "english.json").read_text(encoding="utf-8"))

    def translate(section, key, *texts):
        t = en[section].get(key)
        if t is None or t["zh"] != digest("|".join(texts)):
            raise ValueError(f"app/src/english.json: {section}/{key} is missing or translates an older text (now {digest('|'.join(texts))})")
        return t

    paths = {a["artifact_id"]: a["path"] for a in read("artifacts", src.root)[1]}
    claims = []
    for c in read("claims", src.root)[1]:
        if c["status"] != "VALIDATED" or c["run_id"] not in src.valid:
            continue
        t = translate("claims", c["claim_id"], c["claim"], c["limitations"])
        claims.append({"id": c["claim_id"], "claim": [c["claim"], t["claim"]], "limits": [c["limitations"], t["limits"]], "status": c["status"],
                       "run": c["run_id"], "artifact": paths[c["artifact_id"]], "where": c["evidence_location"]})
    runs = [{"id": k, "experiment": r["experiment_id"], "config": r["config_id"], "commit": r["git_commit"][:7], "inputs": r["input_versions"].split(";"),
             "status": r["status"], "validation": r["validation_status"], "ended": r["ended_at"][:10]} for k, r in src.runs.items()]
    issues = [{"id": i["issue_id"], "severity": i["severity"], "text": [i["description"], translate("issues", i["issue_id"], i["description"])["text"]]}
              for i in read("issues", src.root)[1] if i["status"] == "OPEN"]
    gates = [{"id": g["gate_id"], "status": g["status"], "reviewed": g["reviewed_at"][:10], "reviewer": g["reviewer"]} for g in read("gates", src.root)[1]]
    done = {r["experiment_id"] for r in src.runs.values()}
    not_run = [e["experiment_id"] for e in read("experiments", src.root)[1] if e["experiment_id"] not in done and e["experiment_id"] != "E00"]
    return {"claims": claims, "runs": runs, "issues": issues, "gates": gates, "not_run": not_run, "english_reviewed": en["reviewed_by"]}


def payload(root=ROOT, with_map=True):
    src = Source(root)
    gap = gaps(src)
    data = {"gap": gap, "plans": plans(src), "map": zone_map(src, gap) if with_map else None, "evidence": evidence(src)}
    metrics = []
    for key, hit in gap["reached"].items():
        sc, tau, mode, area, group = key.split("|")
        file = "P06_E04H_metrics.csv" if sc in HOLDOUT else "P04_E02_metrics.csv"
        pop = gap["population"][f"{area}|{group}"]
        for name, val in (("reached", hit), ("gap", pop-hit)):
            metrics.append((name+"|"+key, val, "people", pop, sc, file, "C001" if sc=="N1" and tau=="15" and mode!="M1" and area==group=="all" else None))
    for m, value in gap["new_access"].items():
        metrics.append(("new_access|"+m, value, "people", gap["population"]["all|all"], "N0→N1", "P04_E02_metrics.csv", "C005"))
    for key, plan in data["plans"]["contents"].items():
        b, method = key.split("|")
        file = "P06_E04" if method.startswith("P2") else "P05_E03"
        used = sum(plan["hours"].values())
        if method == "B0":
            continue
        value = data["plans"]["n1"].get(key, data["plans"]["gain"].get("base|"+key+"|N1"))
        metrics.append(("efficiency|"+key, value/used, "people/vh", used, "N1", file+"_plans.csv", "C007" if method=="B4" else None))
        for g in GROUPS[1:]:
            metrics.append(("age|"+key+"|"+g, data["plans"]["ages"][key+"|"+g], "people", gap["population"]["all|"+g], "N1", file+"_metrics.csv", None))
    for key, val in data["plans"]["gain"].items():
        variant, budget, method, sc = key.split("|")
        file = "P06_E04H_regret.csv" if sc.startswith("H") else ("P06_E04_regret.csv" if variant=="base" else
                "P06_E06_metrics.csv" if variant.startswith("threshold") else "P06_E06_regret.csv")
        metrics.append(("gain|"+key, val, "people", None, sc, file, "C009" if variant=="base" and method in ("B4","P2") and not sc.startswith("H04") else None))
    records = []
    for metric, value, unit, denominator, scenario, file, claim in metrics:
        run = src.used[file]
        r = src.runs[run]
        records.append(dict(metric_id=metric, value=value, unit=unit, denominator=denominator, scenario_id=scenario,
                            experiment_id=r["experiment_id"], run_id=run, claim_id=claim, dataset_version=r["input_versions"],
                            validation_status=r["validation_status"], evidence_path="docs/evidence/"+file))
    return {**data, "sources": src.used, "metrics": records, "display_version": "ui-1"}


def render(data):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    page = (SRC / "page.html").read_text(encoding="utf-8")
    for mark, part in (("/*STYLE*/", (SRC / "style.css").read_text(encoding="utf-8")), ("/*SCRIPT*/", (SRC / "app.js").read_text(encoding="utf-8").replace("/*POSTER*/", (SRC / "poster.js").read_text(encoding="utf-8-sig"))),
                       ("/*DATA*/", text)):
        same(page.count(mark), 1, f"{mark} in page.html")
        page = page.replace(mark, part)
    return page.replace("CITY_IMAGE", base64.b64encode((SRC / "city.png").read_bytes()).decode())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=PAGE)
    p.add_argument("--no-map", action="store_true", help="build as on a computer without runs/ and data/raw")
    args = p.parse_args()
    data = payload(with_map=not args.no_map)
    args.out.write_text(render(data), encoding="utf-8", newline="\n")
    print(f"{args.out}  {args.out.stat().st_size / 1e6:.2f} MB  map: {'yes' if data['map'] else 'NO, inputs missing'}  {sha256(args.out)}")
