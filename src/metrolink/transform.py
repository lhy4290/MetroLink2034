"""Rebuild pilot and study-area tables in data/processed from raw snapshots. Same snapshots -> same bytes."""
import json
import re
import xml.etree.ElementTree as ET

import geopandas as gpd
import pandas as pd
from pyproj import Transformer
from shapely.geometry import LineString, Point
from shapely.ops import linemerge

from metrolink import registry
from metrolink.registry import ROOT
from metrolink.snapshot import sha256, verify

PILOT_TOWNS = ("岡山區", "路竹區", "阿蓮區")
CORRIDORS = {"gangshan_luzhu": ("岡山區", "路竹區", "阿蓮區", "湖內區"),
             "yellow_east": ("鳥松區", "仁武區", "鳳山區"), "xiaogang_linyuan": ("小港區", "林園區")}
OUT = ROOT / "data" / "processed"
TO_M = Transformer.from_crs(4326, 3826, always_xy=True)
TO_DEG = Transformer.from_crs(3826, 4326, always_xy=True)

# Station-centre chainage (DN, metres), 湖內(大湖地區)都市計畫書 PDF p.40, 表9.
CHAINAGE = {"RK1": 1346.57, "RK2": 2854.68, "RK3": 4598.20, "RK4": 6692.30,
            "RK5": 8137.49, "RK6": 9150.79, "RK7": 10562.68, "RK8": 12941.38}
# RK1 operating station, 2A (under construction) and 2B (proposed) centrelines.
ALIGNMENT_WAYS = (1299714950, 850496178, 1112443008)
# Largest gap between chainage and an independently located landmark is about 70 m (RK5 campus).
ACCURACY_M = 100


def raw(data_id, version=None):
    """Directory of the frozen raw snapshot of `data_id`, or of an explicitly named version."""
    rows = [r for r in registry.read("datasets")[1]
            if r["data_id"] == data_id and r["path"].endswith("manifest.json")
            and (r["dataset_version"] == version if version else r["status"] == "FROZEN")]
    if len(rows) != 1:
        raise ValueError(f"{data_id}: expected one frozen snapshot, found {len(rows)}; name a dataset_version")
    path = ROOT / rows[0]["path"]
    if sha256(path) != rows[0]["sha256"] or verify(path):
        raise ValueError(f"{path}: raw files differ from the registry")
    return path.parent


def split_age(row):
    """(under65, 65plus) from the SEGIS five-year age columns of one record."""
    under = over = 0
    for k, v in row.items():
        m = re.match(r"A(\d+)(A|UP)", k)
        if m:
            if int(m[1]) >= 65:
                over += int(v)
            else:
                under += int(v)
    return under, over


def population(path):
    rows = [{x.tag: x.text for x in r} for r in ET.parse(path).getroot().iter("RowData")]
    out = []
    for r in rows:
        u, o = split_age(r)
        out.append((r["CODEBASE"], r["INFO_TIME"], u, o))
    df = pd.DataFrame(out, columns=["zone_id", "period", "under65", "65plus"])
    if df.zone_id.duplicated().any():
        raise ValueError("duplicate zone_id")
    return df.sort_values("zone_id", ignore_index=True)


def locate_stations(line, origin, chainage, origin_id="RK1"):
    """Place stations on `line` by chainage relative to the known point `origin`."""
    if line.project(origin) > line.length / 2:
        line = line.reverse()
    s0 = line.project(origin)
    pts = {}
    for k, c in chainage.items():
        s = s0 + c - chainage[origin_id]
        if not 0 <= s <= line.length:
            raise ValueError(f"{k} falls outside the alignment")
        pts[k] = line.interpolate(s)
    return pts


def future_rk():
    ways = {w["id"]: LineString([TO_M.transform(p["lon"], p["lat"]) for p in w["geometry"]])
            for w in json.loads((raw("D003", "D003_v0.1.0") / "osm_rk_alignment.json").read_text(encoding="utf-8"))["elements"]}
    line = linemerge([ways[i] for i in ALIGNMENT_WAYS])
    if line.geom_type != "LineString":
        raise ValueError("alignment is not continuous")
    st = json.loads((raw("D001") / "krtc_station.json").read_text(encoding="utf-8"))
    p = next(s["StationPosition"] for s in st if s["StationID"] in ("RK1", "ORK1", "R25"))
    pts = locate_stations(line, Point(TO_M.transform(p["PositionLon"], p["PositionLat"])), CHAINAGE)
    rows = []
    for k, q in pts.items():
        if k == "RK1":
            continue
        lon, lat = TO_DEG.transform(q.x, q.y)
        rows.append({"station_id": k, "line_id": "RK-2A" if k <= "RK6" else "RK-2B",
                     "lat": f"{lat:.6f}", "lon": f"{lon:.6f}", "x_3826": f"{q.x:.1f}", "y_3826": f"{q.y:.1f}",
                     "coordinate_method": "official chainage on OSM alignment", "accuracy_m": ACCURACY_M,
                     "planned_status": "under_construction" if k <= "RK6" else "detailed_design",
                     "source_id": "S017;S013", "document_page": "PDF p.40 表9"})
    return pd.DataFrame(rows)


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    pop = population(raw("D005") / "msa_age5_kaohsiung.xml")
    b = gpd.read_file("zip://" + str(raw("D006") / "msa_boundary_kaohsiung.zip"))
    missing = set(pop.zone_id) ^ set(b.CODEBASE)
    if missing:
        raise ValueError(f"{len(missing)} zones do not match between population and boundaries")
    corridor = {t: c for c, towns in CORRIDORS.items() for t in towns}
    z = b[b.TOWN.isin(corridor)].rename(columns={"CODEBASE": "zone_id", "TOWN": "town"})
    z = z[["zone_id", "town", "geometry"]].merge(pop, on="zone_id", validate="1:1").sort_values("zone_id")
    rp = z.representative_point()
    z["x_3826"], z["y_3826"] = rp.x.round(1), rp.y.round(1)
    z = z.drop(columns="geometry")
    study = z.assign(corridor=z.town.map(corridor))
    paths = {}
    for name, df in (("D005_population_kaohsiung.csv", pop),
                     ("D006_pilot_zones.csv", z[z.town.isin(PILOT_TOWNS)]),
                     ("D006_study_zones.csv", study),
                     ("D003_future_stations_rk.csv", future_rk())):
        paths[name] = OUT / name
        df.to_csv(paths[name], index=False, encoding="utf-8", lineterminator="\n")
    return paths


if __name__ == "__main__":
    for n, p in build().items():
        print(sha256(p), n)
