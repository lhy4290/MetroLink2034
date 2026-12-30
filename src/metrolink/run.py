"""Formal runs: `python -m metrolink.run E01`. Refuses unfrozen inputs and uncommitted code; never reuses a run id."""
import argparse
import csv
import datetime as dt
import json
import platform
import subprocess
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

from metrolink import feeders, gaps, registry, robust
from metrolink.registry import ROOT
from metrolink.scenarios import SCENARIOS, open_stations
from metrolink.snapshot import sha256, verify

CODE = ["src", "configs", "uv.lock", "pyproject.toml", "registry/datasets.csv", "registry/scenarios.csv"]


def now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()


def frozen_inputs(versions, rows=None, root=ROOT):
    """Registry rows of the named versions; raises unless each is FROZEN and its bytes match."""
    rows = {r["dataset_version"]: r for r in (rows if rows is not None else registry.read("datasets")[1])}
    out = []
    for v in versions:
        r = rows[v]
        path = Path(root) / r["path"]
        if r["status"] != "FROZEN":
            raise ValueError(f"{v} is {r['status']}, not FROZEN")
        if sha256(path) != r["sha256"] or (path.name == "manifest.json" and verify(path)):
            raise ValueError(f"{v}: bytes differ from the registry")
        out.append({k: r[k] for k in ("dataset_version", "path", "sha256")})
    return out


def same_as_p03(times, net):
    """Differences from the people over the threshold recorded in the P03 checks (must be empty)."""
    old = json.loads((ROOT / "docs/evidence/P03_scenario_checks.json").read_text(encoding="utf-8"))["median_over_15min_people"]
    wrong = []
    for (sc, name), t in times.items():
        if name == "base":
            for r in (r for w in ("am", "pm") for r in gaps.count(~gaps.reached(t, 900)[f"M2_{w}"], net.zones, window=w)):
                if r["group"] == "all" and r["area"] != "all" and old[sc][r["window"]][r["area"]] != r["people"]:
                    wrong.append([sc, r["window"], r["area"], r["people"], old[sc][r["window"]][r["area"]]])
    return wrong


def execute(config, out, log):
    """(metrics, checks, solver report or None)."""
    if config["experiment_id"] == "E03":
        return feeders.e03(config, out, log)
    if config["experiment_id"] in ("E04", "E06"):
        return robust.run(config, out, log)
    net, trips, lacking = gaps.prepare(config)
    log("network and trips ready")
    times, positions, off = gaps.compute(net, trips, config["scenarios"], config["settings"])
    log(f"{len(times)} scenario x setting results")
    np.savez_compressed(out / "times_seconds.npz", **{f"{s}|{n}|{k}": v.astype("float32") for (s, n), t in times.items() for k, v in t.items()})
    if config["experiment_id"] == "E01":
        cover, tables = gaps.e01(net, times, positions, config, {s: open_stations(net.stations, SCENARIOS[s]) for s in config["scenarios"]})
        pd.DataFrame(tables).to_csv(out / "overlap.csv", index=False, lineterminator="\n")
        metrics = pd.DataFrame(cover)
    else:
        rows, zone, depth = gaps.e02(net, times, config, lacking)
        zone.to_csv(out / "zone_classes.csv", index=False, lineterminator="\n")
        pd.DataFrame(depth).to_csv(out / "gap_depth_and_unreachable.csv", index=False, lineterminator="\n")
        metrics = pd.DataFrame(rows)
    keys = [c for c in metrics if c not in ("group", "people", "population")]
    wide = metrics.pivot_table(index=keys, columns="group", values=["people", "population"], aggfunc="first")
    totals = metrics[metrics.area == "all"].groupby("group").population.unique()
    checks = {
        "differences_from_P03": same_as_p03(times, net),
        "groups_sum_to_total": bool(all((wide[k, "under65"] + wide[k, "65plus"] == wide[k, "all"]).all() for k in ("people", "population"))),
        "one_denominator_per_group": bool((totals.str.len() == 1).all()),
        "duplicate_rows": int(metrics.duplicated(keys + ["group"]).sum()),
        "shifted_stations_over_250m_from_streets": off,
        "holdouts_used": sorted({s for s, _ in times if s.startswith("H")})}
    checks["passed"] = (not checks["differences_from_P03"] and checks["groups_sum_to_total"] and checks["one_denominator_per_group"]
                        and not checks["duplicate_rows"] and not checks["holdouts_used"])
    return metrics, checks, None


def main(experiment, config_id=None):
    config_id = config_id or next(r["config_id"] for r in registry.read("experiments")[1] if r["experiment_id"] == experiment)
    config_path = ROOT / "configs" / f"{config_id}.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if git("status", "--porcelain", "--", *CODE):
        raise SystemExit("commit code, configuration and data registry first")
    inputs = frozen_inputs(config["input_versions"])
    start = now()
    run_id = f"{experiment}_{start:%Y%m%dT%H%M%S}"
    folder = ROOT / "runs" / run_id
    (folder / "outputs").mkdir(parents=True)
    (folder / "config.json").write_bytes(config_path.read_bytes())
    with (folder / "input_manifest.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, inputs[0])
        w.writeheader()
        w.writerows(inputs)
    lines, clock = [], time.time()

    def log(text):
        lines.append(f"{time.time() - clock:6.1f} s  {text}")
        print(lines[-1], flush=True)

    checks, solver, error = {"passed": False}, None, ""
    try:
        metrics, checks, solver = execute(config, folder / "outputs", log)
        metrics.to_csv(folder / "metrics.csv", index=False, lineterminator="\n")
        log(json.dumps(checks, ensure_ascii=False))
    except Exception as e:
        error = repr(e)
        log(traceback.format_exc())
    (folder / "stdout.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / "validation.json").write_text(json.dumps(checks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    end, rel = now(), folder.relative_to(ROOT).as_posix()
    common = {"run_id": run_id, "experiment_id": experiment, "config_id": config_id, "config_sha256": sha256(config_path),
              "git_commit": git("rev-parse", "HEAD"), "environment_sha256": sha256(ROOT / "uv.lock"), "seed": "none",
              "started_at": start.isoformat(timespec="seconds"), "ended_at": end.isoformat(timespec="seconds"),
              "status": "FAILED" if error else "SUCCEEDED", "validation_status": "PENDING"}
    manifest = {**common, "scenario_ids": config.get("scenarios_run") or config["scenarios"], "input_versions": config["input_versions"],
                "input_manifest_path": f"{rel}/input_manifest.csv", "exit_code": int(bool(error)), "error": error,
                "python": platform.python_version(), "solver": solver, "metrics_path": "" if error else f"{rel}/metrics.csv",
                "outputs": [{"path": p.relative_to(ROOT).as_posix(), "sha256": sha256(p)} for p in sorted(folder.rglob("*")) if p.is_file()]}
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    registry.upsert("runs", "run_id", [{**common, "input_versions": ";".join(config["input_versions"]), "manifest_path": f"{rel}/manifest.json",
                                        "solver_status": "; ".join(sorted({r["status"] for r in solver["reports"]})) if solver else "not applicable",
                                        "optimality_gap": max(r["gap"] for r in solver["reports"]) if solver else "", "metrics_path": manifest["metrics_path"],
                                        "notes": error or ("自動檢查通過，待人工核對" if checks["passed"] else "自動檢查未通過")}])
    print(run_id, "FAILED" if error else "SUCCEEDED", "checks passed" if checks["passed"] else "CHECKS NOT PASSED")
    return bool(error) or not checks["passed"]


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("experiment", choices=["E01", "E02", "E03", "E04", "E06"])
    a.add_argument("--config", help="config id other than the one in experiments.csv, e.g. the holdout stage of E04")
    args = a.parse_args()
    sys.exit(main(args.experiment, args.config))
