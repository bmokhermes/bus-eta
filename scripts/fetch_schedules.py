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
FILES = ["routes.txt", "trips.txt", "frequencies.txt", "calendar.txt", "stop_times.txt", "stops.txt",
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


def _norm(s):
    """站名比對：去空白、「(經…)」「(循環線)」"""
    s = re.sub(r"<BR\s*/?>", "", str(s or ""), flags=re.I)
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"[（(]經[^）)]*[）)]", "", s)
    s = re.sub(r"[（(]循環線[）)]", "", s)
    return s


def _same(a, b):
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    return na == nb or (len(na) >= 2 and len(nb) >= 2 and (na in nb or nb in na))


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

    # GTFS 站名帶 "[CTB] " 前綴、多間公司用 "|" 分隔，清走先可以同我哋嘅站名／起終點比對
    stop_name = {}
    for srow in rows(os.path.join(CACHE, "stops.txt")):
        nm = (srow.get("stop_name") or "").split("|")[0]
        nm = re.sub(r"^\[[^\]]+\]\s*", "", nm).strip()
        if srow.get("stop_id") and nm:
            stop_name[srow["stop_id"]] = nm

    print("scanning stop_times (51 MB)…")
    first_dep = {}
    trip_ends = {}          # trip_id -> [頭站名, 尾站名]（用嚟分辨同一 route_id 嘅唔同方向）
    for st in rows(os.path.join(CACHE, "stop_times.txt")):
        tid = st["trip_id"]
        seq = int(st["stop_sequence"] or 0)
        sid = st.get("stop_id") or ""
        e = trip_ends.get(tid)
        if e is None:
            trip_ends[tid] = [seq, seq, sid, sid]
        else:
            if seq < e[0]:
                e[0], e[2] = seq, sid
            if seq > e[1]:
                e[1], e[3] = seq, sid
        if st.get("departure_time") == "":
            continue
        prev = first_dep.get(tid)
        if prev is None or seq < prev[0]:
            first_dep[tid] = (seq, hhmm(st["departure_time"]))
    ends = {t: (stop_name.get(v[2], ""), stop_name.get(v[3], "")) for t, v in trip_ends.items()}
    ends = {t: (re.sub(r"<BR\s*/?>", "", a or "", flags=re.I).strip(), re.sub(r"<BR\s*/?>", "", b or "", flags=re.I).strip())
            for t, (a, b) in ends.items()}

    print("grouping departures…")
    # route_id -> 方向 cluster (頭站, 尾站) -> day type -> [departure minutes]
    # （有啲路線好似 694S 咁，同一個 route_id 包兩個方向：早上 調景嶺→小西灣、傍晚 小西灣→調景嶺）
    deps = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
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
        ck = ends.get(trip_id, ("", ""))
        for dk in DAYS:
            # calendar.txt splits weekdays across service_ids (Mon–Thu / Fri), so ANY day
            # in the group counts — requiring all five silently dropped whole routes.
            if any(days.get(d) for d in DAYS[dk]):
                deps[rid][ck][dk].extend(times)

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

    def summarise(keys, dk):
        # keys = [(route_id, 方向 cluster), …]；同一路線號嘅幾個 route_id 係同一條線嘅走線
        # （例如 NLB 1 有「經沙咀懲教所」等），只取 trip 最多嗰條會漏走大半日班次
        # （實測 NLB 1：單取 1723 → 只見 17:30–25:10）。
        ts = sorted({t for rid, ck in keys for t in (deps[rid][ck].get(dk) or [])})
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
        allkeys = [(rid, ck) for rid in rids for ck in deps[rid]]
        days = {}
        for dk in DAYS:
            s = summarise(allkeys, dk)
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
        # 逐方向（走線）拆開：同一個方向名（例如「錦英苑 - 紅磡站」）嘅幾個 cluster
        # 併埋一齊再 summarise，咁多個 route_id 嘅班次都會計到。
        buckets = defaultdict(list)      # 方向名 -> [(rid, ck), …]
        for rid in sorted(rids, key=lambda r: (-trip_count.get(r, 0), r)):
            cks = list(deps[rid])
            long = (meta[rid]["route_long_name"] or "").strip()
            # 同一個 route_id 包兩個方向（694S：早上 調景嶺→小西灣、傍晚 小西灣→調景嶺）＝
            # 兩個 (頭站, 尾站) cluster 互為鏡像。只有呢種情況才按 cluster 拆，免得拆散 KMB 嘅唔同走線。
            mirror = None
            if len(cks) == 2:
                a, b = cks
                if a[0] and b[0] and a[1] and b[1] and _same(a[0], b[1]) and _same(a[1], b[0]):
                    # 兩個方向仲要時間唔重疊（694S：早上 調景嶺→小西灣、傍晚 小西灣→調景嶺）才拆；
                    # 87D／962 呢類兩個方向都係同一時段嘅，合併處理（同 v200 一样）比較穩。
                    ta = [t for dk in DAYS for t in deps[rid][a][dk]]
                    tb = [t for dk in DAYS for t in deps[rid][b][dk]]
                    if ta and tb and (max(ta) < min(tb) or max(tb) < min(ta)):
                        mirror = [a, b]
            if mirror:
                parts = re.split(r"\s+[-–—]\s+", long, maxsplit=1)
                A, B = (parts[0], parts[1]) if len(parts) > 1 else (long, "")
                for ck in mirror:
                    if B and _same(ck[0], A):
                        nm = long                                   # 同 long name 同方向
                    elif B and _same(ck[0], B):
                        nm = f"{B} - {A}"                           # 反方向：頭尾對調
                    else:
                        nm = f"{ck[0]} - {ck[1]}"
                    buckets[nm].append((rid, ck))
            else:
                for ck in cks:
                    buckets[long].append((rid, ck))
        dirs = []
        for nm, keys in buckets.items():
            dd = {dk: s for dk in DAYS if (s := summarise(keys, dk))}
            if dd:
                dirs.append({"n": nm, **dd})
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
