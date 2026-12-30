"""Travel time from places to the nearest open rail station: walking (M1) and walking + bus (M2).

Buses follow the published first-stop departure times. Later stops use the official running time of each
stop-to-stop step where one is known (`metrolink.runtimes`), else a speed over straight-line spacing.
"""
from bisect import bisect_right
from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

from metrolink.transform import TO_M

# Trunk roads (e.g. provincial highway 1) stay in: they are the main streets of several districts.
EXCLUDED = {"motorway", "motorway_link", "construction", "proposed", "raceway"}
MAX_WALK_M = 2500.0      # longest single walk considered
MAX_SNAP_M = 250.0       # stops and stations further than this from the network are not walkable
TRANSFER_WALK_M = 500.0
STATION_RADIUS_M = 100.0 # a station is entered from any street point this close: exits lie on several sides
TRANSFER_SLACK_S = 60.0


def walkable(tags):
    if tags.get("highway") in EXCLUDED or tags.get("foot") == "no":
        return False
    return tags.get("access") not in ("private", "no") or tags.get("foot") in ("yes", "designated", "permissive")


class WalkNetwork:
    """Largest connected part of the walkable street network, in metres (EPSG:3826)."""

    def __init__(self, elements):
        ids = {}
        xy = []
        for e in elements:
            if e["type"] == "node":
                ids[e["id"]] = len(xy)
                xy.append(TO_M.transform(e["lon"], e["lat"]))
        xy = np.array(xy)
        pairs = np.array([(ids[a], ids[b]) for w in elements if w["type"] == "way" and walkable(w.get("tags", {}))
                          for a, b in zip(w["nodes"], w["nodes"][1:]) if a != b])
        pairs = np.unique(np.sort(pairs, axis=1), axis=0)
        d = np.maximum(np.hypot(*(xy[pairs[:, 0]] - xy[pairs[:, 1]]).T), 0.01)
        g = csr_matrix((d, (pairs[:, 0], pairs[:, 1])), shape=(len(xy),) * 2)
        used = np.unique(pairs)
        labels = connected_components(g, directed=False)[1]
        keep = used[labels[used] == np.bincount(labels[used]).argmax()]
        self.graph, self.tree = g[keep][:, keep], cKDTree(xy[keep])

    def distances(self, sources, targets, limit=MAX_WALK_M, max_snap=np.inf, target_radius=0.0):
        """len(sources) x len(targets) walking metres including the walk to the network; inf beyond `limit`.

        Points join the network at their nearest node, targets also at every node within `target_radius`.
        """
        targets = np.asarray(targets, float)
        (ds, ns), (nearest, first) = self.tree.query(sources), self.tree.query(targets)
        joins = [np.union1d(near, [f]).astype(int) for near, f in zip(self.tree.query_ball_point(targets, target_radius), first)]
        nt, starts = np.concatenate(joins), np.cumsum([0] + [len(j) for j in joins[:-1]])
        dt = np.hypot(*(self.tree.data[nt] - np.repeat(targets, [len(j) for j in joins], axis=0)).T)
        out = np.full((len(sources), len(targets)), np.inf)
        nodes, inverse = np.unique(ns, return_inverse=True)
        for lo in range(0, len(nodes), 200):
            part = dijkstra(self.graph, directed=False, indices=nodes[lo:lo + 200], limit=limit)[:, nt] + dt
            part = np.minimum.reduceat(part, starts, axis=1)
            rows = np.flatnonzero((inverse >= lo) & (inverse < lo + 200))
            out[rows] = part[inverse[rows] - lo]
        out = out + ds[:, None]
        out[(ds > max_snap)] = np.inf
        out[:, nearest > max_snap] = np.inf
        out[out > limit] = np.inf
        return out


@dataclass
class Trip:
    route: str
    stops: np.ndarray    # stop indices in running order
    times: np.ndarray    # seconds after midnight at each stop


NOON_S = 12 * 3600
DAY_START_S = 4 * 3600    # earlier departures close the previous service day


def build_trips(stop_of_route, timetable, speed_kmh, stop_index, stop_xy, steps=None, scale=1.0):
    """Trips for every route-direction that has a timetable.

    `steps`: {(route, direction): {"am"|"pm": seconds per step, nan where unknown}}; a step known in only one
    half of the day is used for both. `speed_kmh`: one number, or {(route, direction): speed}, for the other steps.
    `scale` multiplies all running times (sensitivity).
    """
    seq = {}
    for r in stop_of_route:
        stops = sorted(r["Stops"], key=lambda s: s["StopSequence"])
        seq[r["SubRouteUID"], r["Direction"]] = (r["SubRouteName"]["Zh_tw"], stops)
    trips = []
    for t in timetable:
        key = (t["SubRouteUID"], t["Direction"])
        if key not in seq:
            continue
        name, stops = seq[key]
        idx = np.array([stop_index[s["StopUID"]] for s in stops])
        step = np.hypot(*np.diff(stop_xy[idx], axis=0).T) / ((speed_kmh[key] if isinstance(speed_kmh, dict) else speed_kmh) / 3.6)
        known = (steps or {}).get(key, {})
        offsets = {}
        for half, other in (("am", "pm"), ("pm", "am")):
            s = step
            for source in (known.get(other), known.get(half)):
                if source is not None:
                    s = np.where(np.isfinite(source), source, s)
            offsets[half] = np.concatenate([[0.0], np.cumsum(s * scale)])
        for x in t["Timetables"]:
            first = x["StopTimes"][0]
            if first["StopUID"] != stops[0]["StopUID"]:
                raise ValueError(f"{key}: timetable does not start at the first stop")
            h, m = first["DepartureTime"].split(":")[:2]
            start = int(h) * 3600 + int(m) * 60
            start += 24 * 3600 if start < DAY_START_S else 0
            trips.append(Trip(name, idx, start + offsets["am" if start < NOON_S else "pm"]))
    return trips


def connections(trips):
    """(departure, position in trip, trip number) of every stop-to-stop hop, latest first."""
    return sorted(((t.times[k], k, n) for n, t in enumerate(trips) for k in range(len(t.stops) - 1)), reverse=True)


def transfers(stop_stop, walk_speed):
    """Per stop: [(stop within transfer distance, walking seconds + slack)]."""
    return [[(int(j), float(row[j]) / walk_speed + TRANSFER_SLACK_S) for j in np.flatnonzero(row <= TRANSFER_WALK_M)] for row in stop_stop]


class Router:
    """Earliest arrival at any open station, for all departure times at once (backward connection scan)."""

    def __init__(self, origin_station, origin_stop, stop_station, stop_stop, trips, walk_speed, open_stations=None):
        """Matrices are walking metres; `open_stations` selects station columns."""
        cols = slice(None) if open_stations is None else open_stations
        access = origin_stop / walk_speed
        reach = [(rows, access[rows, j]) for j in range(access.shape[1]) for rows in [np.flatnonzero(np.isfinite(access[:, j]))]]
        self.direct = origin_station[:, cols].min(axis=1) / walk_speed
        self._scan(connections(trips), trips, stop_station[:, cols].min(axis=1) / walk_speed, transfers(stop_stop, walk_speed), reach)

    @classmethod
    def prepared(cls, direct, links, trips, egress, near, reach):
        """Same router from ready-made parts, for many runs on one network."""
        r = cls.__new__(cls)
        r.direct = direct
        r._scan(links, trips, egress, near, reach)
        return r

    def _scan(self, links, trips, egress, near, reach):
        """`links` as from `connections`; `reach[stop]` = (origins, their walking seconds)."""
        # Per stop: negated departures (ascending) and the best arrival when boarding at or after them.
        self.dep = [[] for _ in range(len(near))]
        self.arr = [[] for _ in range(len(near))]
        on_board = np.full(len(trips), np.inf).tolist()
        egress = egress.tolist()
        for dep, k, n in links:
            t = trips[n]
            a, b, at = t.stops[k], t.stops[k + 1], t.times[k + 1]
            best = min(on_board[n], at + egress[b])
            for j, walk in near[b]:
                best = min(best, self._board(j, at + walk))
            on_board[n] = best
            if best < (self.arr[a][-1] if self.arr[a] else np.inf):
                self.dep[a].append(-dep)
                self.arr[a].append(best)
        # Per served stop: origins within walking reach, their access time, and the two lists as arrays.
        self.served = [(*reach[j], np.array(d), np.array(a)) for j, (d, a) in enumerate(zip(self.dep, self.arr)) if d and len(reach[j][0])]

    def _board(self, stop, ready):
        """Best arrival when standing at `stop` from time `ready`."""
        i = bisect_right(self.dep[stop], -ready)
        return self.arr[stop][i - 1] if i else np.inf

    def travel_seconds(self, depart):
        """Seconds to the first open station for every origin leaving at `depart`; inf = unreachable."""
        out = self.direct.copy()
        for rows, access, d, a in self.served:
            i = np.searchsorted(d, -(depart + access), side="right")
            ok = i > 0
            out[rows[ok]] = np.minimum(out[rows[ok]], a[i[ok] - 1] - depart)
        return out


def summarise(times):
    """Median and 90th percentile over departures (rows = origins); inf means unreachable."""
    ordered = np.sort(times, axis=1)
    n = times.shape[1]
    return ordered[:, n // 2] if n % 2 else (ordered[:, n // 2 - 1] + ordered[:, n // 2]) / 2, \
        ordered[:, int(np.ceil(0.9 * n)) - 1]
