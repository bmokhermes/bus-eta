#!/usr/bin/env python3
"""Build data/schedules.json from TD's GTFS headway feed (公共交通服務班次資料).

Sources (https://static.data.gov.hk/td/pt-headway-tc/, no CORS → build-time only):
  routes.txt, trips.txt, frequencies.txt, calendar.txt, stop_times.txt (~51 MB)

Departures are reconstructed the way GTFS intends: a trip with a frequency window
departs every `headway_secs` between start and end; a plain timetabled trip departs
once, at its first stop's departure time. That covers infrequent routes too (2P, 6E…)
which have no frequencies.txt rows at all.

Output (one entry per operator+route number, times = minutes after midnight):
  {"v":1,"upd":"2026-12-08","r":{
     "K|87D":{"nv":3,"cir":0,"var":["不經馬鞍山市中心"],
              "wk":[330,1470,10],"sa":[330,1470,12],"su":[330,1470,15]}}}
  wk/sa/su = [first, last, typical headway in minutes]

Usage: python3 scripts/fetch_schedules.py [--refresh]
"""
import csv
import gzip
import json
import os
import re
import statistics
import sys
import urllib.request
from collections import Counter, defaultdict

BASE = "https://static.data.gov.hk/td/pt-headway-tc"
FILES = ["routes.txt", "trips.txt", "frequencies.txt", "calendar.txt", "stop_times.txt",
         "DATA_LAST_UPDATED_DATE.csv"]
CACHE = os.path.join(os.path.dirname(__file__), ".cache", "gtfs")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "schedules.json")

AGENCY = {"KMB": ["K"], "LWB": ["K"], "CTB": ["C"], "KMB+CTB": ["K", "C"], "LWB+CTB": ["K", "C"],
          # 其他模式：有班次但（暫時）冇即時 ETA 或未接入；資料先入 snapshot，路線一接入就用得
          "NLB": ["N"], "FERRY": ["F"], "TRAM": ["T"], "PTRAM": ["P"],
          "XB": ["X"], "DB": ["D"], "PI": ["I"], "LRTFeeder": ["M"]}
DAYS = {"wk": ["monday", "tuesday", "wednesday", "thursday", "friday"],
        "sa": ["saturday"], "su": ["sunday"]}
GAP_CAP = 60          # gaps longer than this are breaks, not headway


def fetch(name, refresh):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name)
    if refresh or not os.path.exists(path) or os.path.getsize(path) == 0:
        req = urllib.request.Request(f"{BASE}/{name}", headers={"User-Agent": "bus-eta-build/1.0"})
        with urllib.request.urlopen(req, timeout=300) as r:
            data = r.read()
        with open(path, "wb") as f:
            f.write(data)
        print(f"  downloaded {name} ({len(data):,} B)")
    return path


def rows(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            yield row


def hhmm(t):
    h, m = str(t).split(":")[:2]
    return int(h) * 60 + int(m)


def main():
    refresh = "--refresh" in sys.argv
    for f in FILES:
        fetch(f, refresh)

    print("parsing routes/trips/calendar…")
    meta = {}
    for r in rows(os.path.join(CACHE, "routes.txt")):
        meta[r["route_id"]] = r
    trip_meta = {}
    for t in rows(os.path.join(CACHE, "trips.txt")):
        trip_meta[t["trip_id"]] = (t["route_id"], t["service_id"])
    svc_days = {}
    for c in rows(os.path.join(CACHE, "calendar.txt")):
        svc_days[c["service_id"]] = {d: c.get(d) == "1" for d in DAYS["wk"] + DAYS["sa"] + DAYS["su"]}

    print("reading frequencies…")
    freq = defaultdict(list)
    for f in rows(os.path.join(CACHE, "frequencies.txt")):
        try:
            freq[f["trip_id"]].append((hhmm(f["start_time"]), hhmm(f["end_time"]), int(f["headway_secs"])))
        except (ValueError, TypeError):
            continue

    print("scanning stop_times (51 MB)…")
    first_dep = {}
    for st in rows(os.path.join(CACHE, "stop_times.txt")):
        if st.get("departure_time") == "":
            continue
        seq = int(st["stop_sequence"] or 0)
        prev = first_dep.get(st["trip_id"])
        if prev is None or seq < prev[0]:
            first_dep[st["trip_id"]] = (seq, hhmm(st["departure_time"]))

    print("grouping departures…")
    # route_id -> day type -> [departure minutes]
    deps = defaultdict(lambda: defaultdict(list))
    for trip_id, (rid, sid) in trip_meta.items():
        wins = freq.get(trip_id)
        if wins:
            times = []
            for start, end, hw in wins:
                t, step = start, max(60, hw) / 60.0
                while t < end:
                    times.append(int(round(t)))
                    t += step
        elif trip_id in first_dep:
            times = [first_dep[trip_id][1]]
        else:
            continue
        days = svc_days.get(sid, {})
        for dk in DAYS:
            # calendar.txt splits weekdays across service_ids (Mon–Thu / Fri), so ANY day
            # in the group counts — requiring all five silently dropped whole routes.
            if any(days.get(d) for d in DAYS[dk]):
                deps[rid][dk].extend(times)

    def main_block(ts):
        """Overnight routes straddle midnight (23:50 … 05:20). Splitting on >60 min breaks and
        keeping the longest block stops 00:40–24:50 from looking like a 10-minute service."""
        blocks, cur = [], [ts[0]]
        for a, b in zip(ts, ts[1:]):
            if b - a > GAP_CAP:
                blocks.append(cur)
                cur = [b]
            else:
                cur.append(b)
        blocks.append(cur)
        return max(blocks, key=len)

    def summarise(rids, dk):
        # 同一路線號嘅幾個 route_id 係同一條線嘅走線（例如 NLB 1 有「經沙咀懲教所」等），
        # 只取 trip 最多嗰條會漏走大半日班次（實測 NLB 1：單取 1723 → 只見 17:30–25:10）。
        ts = sorted({t for rid in rids for t in (deps[rid].get(dk) or [])})
        if len(ts) < 2:
            return None
        ts = main_block(ts)
        if len(ts) < 2:
            return None
        # <3 min gaps are overlapping frequency windows of two trip patterns, not real headways
        gaps = [b - a for a, b in zip(ts, ts[1:]) if 3 <= b - a <= GAP_CAP]
        if not gaps:
            return [ts[0], ts[-1], None]
        typical = int(round(statistics.median(gaps)))
        q = statistics.quantiles(gaps, n=10) if len(gaps) >= 10 else None
        lo = int(round(q[0])) if q else min(gaps)
        hi = int(round(q[-1])) if q else max(gaps)
        return [ts[0], ts[-1], typical, max(1, lo), max(1, hi)]

    # 同一路線號嘅幾個 route_id 係同一條線嘅走線（九巴 87D 不經馬鞍山市中心、NLB 1 經沙咀懲教所…），
    # 只取 trip 最多嗰條會漏班次：實測 NLB 1 只剩 17:30–25:10、城巴 930 只剩 11:10 起。
    # 所以全部合併（時間去重），span 才係真正嘅服務時間。
    groups = defaultdict(set)
    for rid, r in meta.items():
        for co in AGENCY.get(r["agency_id"], []):
            name = (r["route_short_name"] or "").strip().upper()
            if not name:
                # 渡輪／電車／纜車冇短名，用長名做 key；電車長名夾住「持有樂悠卡…」票價註解要剝走
                name = re.sub(r"\(持有樂悠卡[^)]*\)", "", (r["route_long_name"] or "")).strip()
            if name:
                groups[(co, name)].add(rid)

    trip_count = Counter(rid for rid, _ in trip_meta.values())
    out = {}
    for (co, name), rids in sorted(groups.items()):
        primary = max(sorted(rids), key=lambda r: (trip_count.get(r, 0), r))
        days = {}
        for dk in DAYS:
            s = summarise(rids, dk)
            if s:
                days[dk] = s
        if not days:
            continue
        entry = {"nv": len(rids)}
        if any("循環" in (meta[r]["route_long_name"] or "") for r in rids):
            entry["cir"] = 1
        names = []
        for rid in sorted(rids, key=lambda r: (-trip_count.get(r, 0), r)):
            ln = (meta[rid]["route_long_name"] or "").strip()
            if rid != primary and ln and ln not in names:
                names.append(re.sub(r"\s*\(循環線\)\s*", "", ln))
        if names:
            entry["var"] = names[:3]
        entry.update(days)
        # 逐個 route_id（走線）拆開：GTFS route_long_name 係「起 - 終」，
        # 按方向分開之後 app 可以揀返啱方向嘅服務時間（962 去程早上、回程傍晚）
        dirs = []
        for rid in sorted(rids, key=lambda r: (-trip_count.get(r, 0), r)):
            dd = {dk: s for dk in DAYS if (s := summarise([rid], dk))}
            if dd:
                dirs.append({"n": (meta[rid]["route_long_name"] or "").strip(), **dd})
        if dirs:
            entry["d"] = dirs[:6]
        out[f"{co}|{name}"] = entry

    try:
        head = next(rows(os.path.join(CACHE, "DATA_LAST_UPDATED_DATE.csv")), {})
        upd = " ".join(str(v).strip() for v in head.values() if str(v).strip())[:20]
    except Exception:
        upd = ""

    payload = {"v": 1, "src": "TD 公共交通服務班次資料 (pt-headway-tc GTFS)", "upd": upd, "r": out}
    # 固定 key 次序，令兩次 build 出嚟 byte-identical（方便 diff／驗證）
    payload["r"] = dict(sorted(payload["r"].items()))
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "wb") as f:
        f.write(raw)
    print(f"wrote {OUT}  {len(raw):,} bytes raw / {len(gzip.compress(raw)):,} bytes gzip  ({len(out)} route numbers)")
    for k in ("K|87D", "K|2P", "C|962X"):
        if k in out:
            print(" ", k, json.dumps(out[k], ensure_ascii=False))


if __name__ == "__main__":
    main()
