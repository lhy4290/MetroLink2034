"""Download immutable raw snapshots to data/raw/<data_id>/<snapshot>/ with a hashed manifest.

Credentials come from the environment or .env and are never written to the manifest or printed.
"""
import argparse
import hashlib
import json
import os
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import requests

from metrolink.registry import ROOT

TZ = timezone(timedelta(hours=8))
TDX_API = "https://tdx.transportdata.tw/api/"
TDX = TDX_API + "basic/"
TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"
SEGIS = "https://segisws.moi.gov.tw/STATWSSTData/OpenService.asmx/GetStatSTDataForOpenCode?oCode="
UA = {"User-Agent": "research-data-client/1.0"}
MTBU = "https://mtbu.kcg.gov.tw/KaohsiungMetro/ApprovedRoutes/"
KDA = "https://urban-web.kcg.gov.tw/KDA/web_upload/KDA05/KDA0501/"
# Pilot districts (岡山/路竹/阿蓮) plus a margin so that edge zones can walk outward.
PILOT_BBOX = "22.74,120.18,22.93,120.39"
# Districts of the Yellow (east) and Xiaogang-Linyuan corridors plus a margin.
SOUTH_BBOX = "22.46,120.28,22.76,120.45"
STATION_ROADS = ("神農路|大同路|中正路|大埤路|澄清路|圓山路|本館路|汾陽路|球場路|公園路|建工路|新民路|民族一路|民族二路|十全一路|"
                 "九如二路|中正三路|民權一路|苓雅一路|三多三路|復興三路|中山二路|褒揚東街|南京路|輜汽路|瑞隆東路|五甲二路|鳳南路|"
                 "自強一路|鎮中路|樹人路|沿海二路|茂大街|東林路|沿海三路|鳳鳴路|沿海路[一二四]段|沿海路四段265巷|林園南路|沿海路一段73巷")
OVERPASS = "https://overpass-api.de/api/interpreter?data="


def overpass(query):
    return OVERPASS + quote(f"[out:json][timeout:80];{query}")



DATASETS = {
    "D001": {
        "krtc_station.json": TDX + "v2/Rail/Metro/Station/KRTC?$format=JSON",
        "krtc_station_of_line.json": TDX + "v2/Rail/Metro/StationOfLine/KRTC?$format=JSON",
        "klrt_station.json": TDX + "v2/Rail/Metro/Station/KLRT?$format=JSON",
        "klrt_station_of_line.json": TDX + "v2/Rail/Metro/StationOfLine/KLRT?$format=JSON",
    },
    "D002": {
        "route.json": TDX + "v2/Bus/Route/City/Kaohsiung?$format=JSON",
        "stop_of_route.json": TDX + "v2/Bus/StopOfRoute/City/Kaohsiung?$format=JSON",
        "schedule.json": TDX + "v2/Bus/Schedule/City/Kaohsiung?$format=JSON",
        "daily_timetable.json": TDX + "v2/Bus/DailyTimeTable/City/Kaohsiung?$format=JSON",
    },
    "D003": {
        "rk2a_route.html": MTBU + "Luzhu02A/Luzhu02A01.html",
        "rk2a_progress.html": MTBU + "Luzhu02A/Luzhu02A03.html",
        "rk2b_route.html": MTBU + "Luzhu02B/Luzhu02B01.html",
        "rk2b_progress.html": MTBU + "Luzhu02B/Luzhu02B03.html",
        "yellow_route.html": MTBU + "yellow/yellow01.html",
        "linyuan_route.html": MTBU + "Linyuan/Linyuan01.html",
        "gangshan_plan_rk3.pdf": KDA + "20181221124256-7.pdf",
        "hunei_plan_rk8.pdf": KDA + "20181221124642-7.pdf",
        "osm_rk_alignment.json": overpass(
            f'way["railway"~"^(construction|proposed|subway)$"]({PILOT_BBOX});out tags geom;'
        ),
    },
    "D004": {
        "osm_highways.json": overpass(f'way["highway"]({PILOT_BBOX});out body;>;out skel qt;'),
        "osm_reference_points.json": overpass(
            f'(nwr["railway"~"station|construction|proposed"]({PILOT_BBOX});'
            f'nwr["name"~"岡山高級農工|岡山農工|台鋼科技大學|高苑科技大學|大湖車站"]({PILOT_BBOX}););out tags center;'
        ),
    },
    "D005": {
        "msa_age5_kaohsiung.xml": SEGIS
        + "6E03CA29B955A854397166638603FC3B51A1FBEE829C41DB383C1E6118239FA99B9C8FE3DEE66E39"
        + "0956DEC9A8D69E14E03D116C7D8EACF3",
    },
    "D006": {
        "msa_boundary_kaohsiung.zip": "https://opdadm.moi.gov.tw/api/v1/no-auth/resource/api/dataset/"
        "03C1D0A5-1F39-4C1F-AA2E-BB37A0405369/resource/1E7BAD12-E138-483D-BD82-C4603E66AEBF/download",
    },
    # Yellow and Xiaogang-Linyuan lines: official descriptions plus OSM alignments and named roads.
    "D003_corridors": {
        "linyuan_vendor_briefing.pdf": "https://mtbu.kcg.gov.tw/FileContent/GetDownloadFile?fileName=20220922153001732.pdf"
        "&fileDictionary=Activities&fileCaption=05_1110831&fileFormat=.pdf",
        "yellow_plan_y1.pdf": KDA + "20210907164426-7.pdf",
        "yellow_plan_y2_y6.pdf": KDA + "20210907164219-7.pdf",
        "osm_alignments_roads.json": overpass(
            f'(way["railway"~"^(construction|proposed)$"]["name"~"黃線|小港林園線"]({SOUTH_BBOX});'
            f'way["highway"]["name"~"^({STATION_ROADS})$"]({SOUTH_BBOX}););out tags geom;'
            f'nwr["amenity"="hospital"]["name"~"長庚"]({SOUTH_BBOX});out tags center;'
            f'node["railway"="proposed"]["name"~"黃線"]({SOUTH_BBOX});out;'
        ),
    },
    "D004_corridors": {
        "osm_highways_south.json": overpass(f'way["highway"]({SOUTH_BBOX});out body;>;out skel qt;'),
    },
    # Live arrival predictions at the moment of the call: used only to calibrate bus speed.
    "D009": {"bus_eta.json": TDX + "v2/Bus/EstimatedTimeOfArrival/City/Kaohsiung?$format=JSON"},
}


def load_env(path=ROOT / ".env"):
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            k, sep, v = line.partition("=")
            if sep and not k.lstrip().startswith("#"):
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def tdx_auth():
    """Bearer header if credentials exist, else {} (TDX guest access)."""
    load_env()
    cid, secret = os.environ.get("TDX_CLIENT_ID"), os.environ.get("TDX_CLIENT_SECRET")
    if not (cid and secret):
        return {}
    r = requests.post(
        TOKEN_URL,
        data={"grant_type": "client_credentials", "client_id": cid, "client_secret": secret},
        timeout=30,
    )
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def resume(incomplete, drop=None, **kwargs):
    """New snapshot from an incomplete one: verified files are copied and marked, only the failed ones are requested.

    `drop` {file: reason} gives up on requests the server cannot answer; they are listed in the manifest.
    """
    drop = drop or {}
    old = Path(incomplete)
    m = json.loads((old / "manifest.json").read_text(encoding="utf-8"))
    if verify(old / "manifest.json"):
        raise ValueError(f"{old}: files differ from the manifest")
    good = {f["file"]: {**f, "reused_from": f.get("reused_from", m["snapshot_id"])} for f in m["files"] if "error" not in f}
    failed = {f["file"] for f in m["files"]} - set(good)
    if not set(drop) <= failed:
        raise ValueError("only failed files can be dropped")
    dropped = m.get("dropped", []) + [{**f, "reason": drop[f["file"]]} for f in m["files"] if f["file"] in drop]
    return fetch(m["data_id"], {f["file"]: f["url"] for f in m["files"] if f["file"] not in drop},
                 reuse=(old, good), dropped=dropped, **kwargs)


def fetch(data_id, files, root=ROOT, pause=5.0, session=None, retry_wait=30.0, reuse=(None, {}), dropped=()):
    s = session or requests.Session()
    uses_tdx = any(u.startswith(TDX_API) for u in files.values())
    auth = tdx_auth() if uses_tdx else {}
    stamp = datetime.now(TZ).strftime("%Y%m%dT%H%M%S%z")
    snapshot = f"{data_id}_{stamp}"
    out = Path(root) / "data" / "raw" / data_id / snapshot
    out.mkdir(parents=True, exist_ok=False)

    entries, failures, requested = [], [], 0
    for name, url in files.items():
        if name in reuse[1]:
            shutil.copy2(reuse[0] / name, out / name)
            entries.append(reuse[1][name])
            continue
        if requested:
            time.sleep(pause)
        requested += 1
        headers = {**UA, **(auth if url.startswith(TDX_API) else {})}
        rec = {"file": name, "url": url, "acquired_at": datetime.now(TZ).isoformat(timespec="seconds")}
        try:
            for attempt in range(3):
                r = s.get(url, headers=headers, timeout=(15, 90))
                if r.status_code != 429 or attempt == 2:
                    break
                time.sleep(float(r.headers.get("Retry-After") or retry_wait))  # rate limited
            rec.update(http_status=r.status_code, content_type=r.headers.get("Content-Type"),
                       last_modified=r.headers.get("Last-Modified"))
            r.raise_for_status()
            (out / name).write_bytes(r.content)
            rec.update(size_bytes=len(r.content), sha256=sha256(out / name))
        except requests.RequestException as e:
            rec["error"] = type(e).__name__
            failures.append(name)
        entries.append(rec)
    manifest = {"data_id": data_id, "snapshot_id": snapshot, "complete": not failures,
                "access": "member" if auth else ("guest" if uses_tdx else "public"), "files": entries}
    if dropped:
        manifest["dropped"] = list(dropped)
    path = out / "manifest.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return path, manifest


def verify(manifest_path):
    """Names of files that are missing or whose hash changed."""
    p = Path(manifest_path)
    m = json.loads(p.read_text(encoding="utf-8"))
    return [f["file"] for f in m["files"] if "sha256" in f
            and (not (p.parent / f["file"]).is_file() or sha256(p.parent / f["file"]) != f["sha256"])]


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("data_id", choices=DATASETS)
    key = a.parse_args().data_id
    path, m = fetch(key.split("_")[0], DATASETS[key])
    print(path.relative_to(ROOT), m["access"], "complete" if m["complete"] else "INCOMPLETE")
    for f in m["files"]:
        print(" ", f["file"], f.get("http_status"), f.get("size_bytes"), f.get("error", ""))
