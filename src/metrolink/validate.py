"""Compare model travel times to the current nearest station with the official TDX trip planner (MaaS).

Origins are drawn before any comparison is seen: fixed seed, population-weighted, per district, in two strata.
"bus": timetabled stop within 500 m and nearest station more than 1,500 m away. "walk": station 500-1,500 m away.
The planner also supplied the running times in `metrolink.runtimes`, so this tests routing, stops, timetable and
walking, not whether buses run on time.
"""
import argparse
import json

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from metrolink import network, runtimes
from metrolink.registry import ROOT
from metrolink.snapshot import fetch
from metrolink.transform import CORRIDORS, TO_DEG, raw

DEPARTURES = {"bus": ("07:30", "13:30"), "walk": ("07:30",)}
# The planner may return only trips that leave before the requested time, so later requests are merged in.
OFFSETS_MIN = {"bus": (0, 30, 60), "walk": (0,)}
MAAS_WALK_M_S = 1.389     # length / duration of its walking legs


def sample_origins(net, seed, bus=2, walk=1, corridors=tuple(CORRIDORS)):
    """Origins with their nearest operating station, `bus` and `walk` per district where available."""
    z = net.zones.reset_index(drop=True)
    st = net.stations[net.stations.status == "operating"]
    d = np.hypot(z.x_3826.to_numpy()[:, None] - st.x.to_numpy(), z.y_3826.to_numpy()[:, None] - st.y.to_numpy())
    z = z.assign(station_id=st.station_id.to_numpy()[d.argmin(axis=1)], station_m=d.min(axis=1), row=z.index,
                 population=z["under65"] + z["65plus"])
    stop_m = cKDTree(net.stop_xy).query(z[["x_3826", "y_3826"]])[0]
    inside_study = z.town.isin([t for c in corridors for t in CORRIDORS[c]])
    strata = {"bus": (stop_m <= 500) & (z.station_m > 1500), "walk": z.station_m.between(500, 1500)}
    rng = np.random.default_rng(seed)
    picks = []
    for (stratum, inside), n in zip(strata.items(), (bus, walk)):
        for _, g in z[inside & inside_study & (z.population > 0)].groupby("town"):
            if not n:
                continue
            p = g.population / g.population.sum()
            picks.append(g.iloc[rng.choice(len(g), min(n, len(g)), replace=False, p=p)].assign(stratum=stratum))
    return pd.concat(picks)


def pairs(sample):
    for o in sample.itertuples():
        for t in DEPARTURES[o.stratum]:
            yield o, t, [f"{o.zone_id}_{t.replace(':', '')}_{k}.json" for k in OFFSETS_MIN[o.stratum]]


def urls(net, sample):
    st = net.stations.set_index("station_id")
    degrees = lambda x, y: TO_DEG.transform(x, y)[::-1]
    return {name: runtimes.planner_url(degrees(o.x_3826, o.y_3826), degrees(st.x[o.station_id], st.y[o.station_id]),
                                       runtimes.seconds(t) + 60 * k)
            for o, t, names in pairs(sample) for name, k in zip(names, OFFSETS_MIN[o.stratum])}


def reference_minutes(responses, depart):
    """(minutes from `depart` to the earliest arrival, routes used) over itineraries leaving at or after `depart`."""
    start = pd.Timestamp(f"{runtimes.DAY}T{depart}:00")
    found = [r for j in responses for r in (j.get("data") or {}).get("routes") or [] if pd.Timestamp(r["start_time"]) >= start]
    if not found:
        return np.nan, []
    best = min(found, key=lambda r: r["end_time"])
    return ((pd.Timestamp(best["end_time"]) - start).total_seconds() / 60,
            [s["transport"].get("shortName", "") for s in best["sections"] if s["type"] == "transit"])


def compare(net, sample, responses, variants):
    """`variants`: {name: trips}."""
    modelled = {r["SubRouteName"]["Zh_tw"] for r in net.stop_of_route}
    routers, rows = {}, []
    for o, t, names in pairs(sample):
        ref, via = reference_minutes([responses.get(n, {}) for n in names], t)
        row = {"zone_id": o.zone_id, "town": o.town, "stratum": o.stratum, "station": o.station_id, "depart": t,
               "reference_min": ref, "reference_via": "+".join(via) or ("walk" if np.isfinite(ref) else ""),
               "reference_route_not_modelled": any(v not in modelled for v in via)}
        for name, trips in variants.items():
            key = name, o.station_id
            if key not in routers:
                routers[key] = net.router(trips, MAAS_WALK_M_S, [o.station_id])
            x = routers[key].travel_seconds(runtimes.seconds(t))[o.row]
            row[f"{name}_min"] = x / 60 if np.isfinite(x) else np.nan
        rows.append(row)
    return pd.DataFrame(rows)


def score(df, column):
    """Plan criterion: error of each pair relative to max(5 minutes, 20% of the reference); the median should be <= 1."""
    both = df[df.reference_min.notna() & df[column].notna()]
    err = both[column] - both.reference_min
    ratio = err.abs() / np.maximum(5, 0.2 * both.reference_min)
    return {"pairs": len(df), "compared": len(both), "mae_min": round(float(err.abs().mean()), 1),
            "median_abs_error_min": round(float(err.abs().median()), 1), "bias_min": round(float(err.mean()), 1),
            "median_error_over_tolerance": round(float(ratio.median()), 2), "within_tolerance": int((ratio <= 1).sum()),
            "reference_only": int((df.reference_min.notna() & df[column].isna()).sum()),
            "model_only": int((df.reference_min.isna() & df[column].notna()).sum())}


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--seed", type=int, required=True)
    a.add_argument("--fetch", action="store_true", help="draw the sample and download a new D010 snapshot")
    a.add_argument("--reference", help="D010 dataset_version to compare with")
    a.add_argument("--runtimes", nargs="+", help="D011 dataset_versions")
    a.add_argument("--out", help="name of the evidence file in docs/evidence")
    a.add_argument("--corridors", nargs="+", choices=CORRIDORS, default=list(CORRIDORS))
    a.add_argument("--walk", type=int, default=1, help="walk origins per district")
    args = a.parse_args()
    net = network.study()
    sample = sample_origins(net, args.seed, walk=args.walk, corridors=args.corridors)
    if args.fetch:
        q = urls(net, sample)
        print(len(q), "queries;", sample.groupby(["town", "stratum"]).size().to_dict(), flush=True)
        path, m = fetch("D010", q, pause=runtimes.PAUSE_S)
        print(path.parent.name, "complete" if m["complete"] else [f["file"] for f in m["files"] if "error" in f])
    else:
        folder = raw("D010", args.reference)
        responses = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*_*_*.json")}
        base, faster, slower = runtimes.official_trips(net, args.runtimes, (1.0, 0.9, 1.1))
        variants = {"base": base, "speed_only": network.trips_for(net), "faster10": faster, "slower10": slower}
        df = compare(net, sample, responses, variants)
        df.round(2).to_csv(ROOT / "docs" / "evidence" / args.out, index=False, encoding="utf-8", lineterminator="\n")
        print(df.round(1).to_string())
        corridor = df.town.map({t: c for c, towns in CORRIDORS.items() for t in towns})
        by = {f"{c}|{label}": score(part, "base_min") for c in args.corridors for label, part in (
            ("all", df[corridor == c]), ("modelled_routes_only", df[(corridor == c) & ~df.reference_route_not_modelled]))}
        (ROOT / "docs" / "evidence" / args.out).with_suffix(".by_corridor.json").write_text(
            json.dumps(by, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        for v in variants:
            for label, part in (("all", df), ("bus", df[df.stratum == "bus"]), ("walk", df[df.stratum == "walk"]),
                                ("modelled routes only", df[~df.reference_route_not_modelled])):
                print(v, label, score(part, f"{v}_min"))
