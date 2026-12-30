"""Locate the Yellow and Xiaogang-Linyuan stations on their OSM alignments from official descriptions.

Each station is the point of the alignment nearest to the described road crossing. Xiaogang-Linyuan stations
without a clear crossing are interpolated by official chainage between RL2 and RL5. Station sites are not final.
"""
import json

import pandas as pd
from shapely.geometry import LineString, Point
from shapely.ops import linemerge, nearest_points, unary_union

from metrolink.transform import OUT, TO_DEG, TO_M, raw

BRIEFING = "S128 p.7"      # chainage and location table, 2022 vendor briefing
PLAN = "S129 PDF p.34-38"  # Yellow line station descriptions, 2021 plan
WEB = "S012"               # MTBU Yellow line station table

# Alignment name -> OSM ways in running order.
LINES = {"Y-east": (1202715315, 850472410), "Y-minzu": (850472413, 1540716921),
         "Y-wujia": (850472411, 1540716920), "RL": (850499175, 1540721293)}
RL_CHAINAGE = {"RL1": 852, "RL2": 2478, "RL3": 6452, "RL4": 7435, "RL5": 8369, "RL6": 10369, "RL7": 11173}
RL_ANCHORS = ("RL2", "RL5")

# station: (alignment, road, crossing road, accuracy_m, source)
CROSSINGS = {
    "Y1": ("Y-east", "神農路", "大同路", 100, PLAN), "Y3": ("Y-east", "大埤路", "公園路", 100, PLAN),
    "Y5": ("Y-east", "澄清路", "圓山路", 300, WEB), "Y6": ("Y-minzu", "本館路", "汾陽路", 200, WEB),
    "Y7": ("Y-minzu", "本館路", "球場路", 100, WEB), "Y8": ("Y-minzu", "建工路", "新民路", 100, WEB),
    "Y9": ("Y-minzu", "民族一路", "十全一路", 100, WEB), "Y10": ("Y-minzu", "民族一路", "九如二路", 100, WEB),
    "Y11": ("Y-minzu", "民族二路", "中正三路", 100, WEB), "Y12": ("Y-minzu", "民權一路", "苓雅一路", 100, WEB),
    "Y13": ("Y-minzu", "三多三路", "復興三路", 100, WEB), "Y14": ("Y-minzu", "三多三路", "中山二路", 100, WEB),
    "Y16": ("Y-wujia", "澄清路", "褒揚東街", 100, PLAN), "Y19": ("Y-wujia", "南京路", "輜汽路", 100, PLAN),
    "Y20": ("Y-wujia", "南京路", "瑞隆東路", 100, PLAN), "Y21": ("Y-wujia", "五甲二路", "鳳南路", 100, WEB),
    "Y22": ("Y-wujia", "五甲二路", "自強一路", 100, WEB), "Y23": ("Y-wujia", "鎮中路", "樹人路", 100, WEB),
    "RL1": ("RL", "沿海二路", "茂大街", 150, BRIEFING), "RL2": ("RL", "沿海二路", "東林路", 150, BRIEFING),
    "RL5": ("RL", "沿海路四段", "沿海路四段265巷", 150, BRIEFING),
}
# Crossings used only to check the interpolated stations.
CHECKS = {"RL3": ("沿海三路", "鳳鳴路"), "RL6": ("沿海路二段", "林園南路"), "RL7": ("沿海路一段", "沿海路一段73巷")}
OSM_NODES = {"Y17": "正義站", "Y18": "衛武營站"}   # interchange stations mapped as proposed nodes
Y2_EAST_OF_ZHONGZHENG_M = 600                      # S130 PDF p.29: Zhongzheng Rd is about 600 m to the west


def crossing(roads, a, b, line, max_gap=20):
    """Meeting point of two named roads, the one nearest to `line` if they meet more than once."""
    gap = roads[a].distance(roads[b])
    if gap > max_gap:
        raise ValueError(f"{a} and {b} do not meet (gap {gap:.0f} m)")
    if gap < 1:
        x = roads[a].buffer(1).intersection(roads[b])
        points = [p.centroid for p in getattr(x, "geoms", [x])]
    else:
        points = [nearest_points(roads[a], roads[b])[0]]
    return min(points, key=line.distance)


def interpolate_chainage(line, anchors, chainage):
    """Positions along `line` for official chainages, scaled between two anchors and unscaled outside them."""
    (c0, s0), (c1, s1) = anchors
    scale = (s1 - s0) / (c1 - c0)
    out = {}
    for k, c in chainage.items():
        s = s0 + (c - c0) * scale if c0 <= c <= c1 else (s1 + (c - c1) if c > c1 else s0 + (c - c0))
        out[k] = line.interpolate(min(s, line.length))
    return out


def locate(elements):
    """(stations, checks) with coordinates in EPSG:3826."""
    ways, roads, nodes, hospital = {}, {}, {}, None
    for e in elements:
        t = e.get("tags", {})
        if e["type"] == "way" and "geometry" in e:
            g = LineString([TO_M.transform(p["lon"], p["lat"]) for p in e["geometry"]])
            if "highway" in t:
                roads.setdefault(t["name"], []).append(g)
            else:
                ways[e["id"]] = g
        elif t.get("amenity") == "hospital":
            c = e.get("center", e)
            hospital = Point(TO_M.transform(c["lon"], c["lat"]))
        elif e["type"] == "node":
            nodes[t["name"].split("-")[-1]] = Point(TO_M.transform(e["lon"], e["lat"]))
    roads = {k: unary_union(v) for k, v in roads.items()}
    lines = {k: linemerge([ways[i] for i in ids]) for k, ids in LINES.items()}
    if any(g.geom_type != "LineString" for g in lines.values()):
        raise ValueError("alignment is not continuous")
    snap = lambda line, p: line.interpolate(line.project(p))
    rows, checks = [], []

    def add(station, line, point, method, accuracy, source):
        rows.append((station, "RL" if line == "RL" else "Y", point, method, accuracy, source))

    for k, (line, a, b, accuracy, source) in CROSSINGS.items():
        p = crossing(roads, a, b, lines[line])
        add(k, line, snap(lines[line], p), f"crossing {a}/{b} snapped to alignment", accuracy, source)
        checks.append((k, "crossing to alignment", p.distance(lines[line])))
    at = {r[0]: r[2] for r in rows}

    rl = lines["RL"]
    anchors = [(RL_CHAINAGE[k], rl.project(at[k])) for k in RL_ANCHORS]
    for k, p in interpolate_chainage(rl, anchors, RL_CHAINAGE).items():
        if k in at:
            checks.append((k, "chainage to crossing", p.distance(at[k])))
        else:
            add(k, "RL", p, "official chainage between RL2 and RL5 on alignment", 150, BRIEFING)
            if k in CHECKS:
                checks.append((k, "chainage to crossing", p.distance(snap(rl, crossing(roads, *CHECKS[k], rl)))))
    for k, name in OSM_NODES.items():
        add(k, "Y-wujia", snap(lines["Y-wujia"], nodes[name]), "OSM proposed station node", 150, PLAN + "; S013")
    east = lines["Y-east"]
    zz = east.project(crossing(roads, "神農路", "中正路", east))
    toward_y1 = 1 if east.project(at["Y1"]) > zz else -1
    add("Y2", "Y-east", east.interpolate(zz + toward_y1 * Y2_EAST_OF_ZHONGZHENG_M),
        "600 m east of Zhongzheng Rd along alignment", 250, "S130 PDF p.29")
    add("Y4", "Y-east", snap(east, hospital), "Chang Gung hospital centre snapped to alignment", 250, PLAN)
    add("Y15", "Y-minzu", Point(lines["Y-minzu"].coords[0 if lines["Y-minzu"].project(at["Y14"]) < lines["Y-minzu"].length / 2 else -1]),
        "end of alignment at the cruise terminal", 200, WEB)
    order = lambda r: (r[1], int(r[0].strip("YRL")))
    out = []
    for k, line, p, method, accuracy, source in sorted(rows, key=order):
        lon, lat = TO_DEG.transform(p.x, p.y)
        out.append({"station_id": k, "line_id": line, "lat": f"{lat:.6f}", "lon": f"{lon:.6f}", "x_3826": f"{p.x:.1f}",
                    "y_3826": f"{p.y:.1f}", "coordinate_method": method, "accuracy_m": accuracy,
                    "planned_status": "planned", "source": source})
    return pd.DataFrame(out), pd.DataFrame(checks, columns=["station_id", "check", "metres"]).round(0)


if __name__ == "__main__":
    folder = raw("D003", "D003_v0.3.0")
    stations, checks = locate(json.loads((folder / "osm_alignments_roads.json").read_text(encoding="utf-8"))["elements"])
    path = OUT / "D003_future_stations_y_rl.csv"
    stations.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")
    print(stations.to_string(), checks.to_string(), sep="\n")
