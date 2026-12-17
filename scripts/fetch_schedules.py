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
import math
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

    # GTFS 站名帶 "[CTB] " 前綴、同一站多公司用 "|" 分隔；另存座標（用嚟認方向）
    stop_name, stop_ll = {}, {}
    for srow in rows(os.path.join(CACHE, "stops.txt")):
        sid = srow.get("stop_id")
        if not sid:
            continue
        nm = (srow.get("stop_name") or "").split("|")[0]
        nm = re.sub(r"^\[[^\]]+\]\s*", "", nm).strip()
        if nm:
            stop_name[sid] = nm
        try:
            stop_ll[sid] = (float(srow.get("stop_lat") or ""), float(srow.get("stop_lon") or ""))
        except ValueError:
            pass

    print("scanning stop_times (51 MB)…")
    first_dep = {}
    trip_ends = {}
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
    trip_first_ll = {t: stop_ll[v[2]] for t, v in trip_ends.items() if v[2] in stop_ll}

    print("grouping departures…")
    # trip_id -> day type -> [departure minutes]；同時記低每個 route_id 有邊幾個 trip
    trip_days = {}
    trips_of = defaultdict(list)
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
        dd = {}
        for dk in DAYS:
            # calendar.txt splits weekdays across service_ids (Mon–Thu / Fri), so ANY day
            # in the group counts — requiring all five silently dropped whole routes.
            if any(days.get(d) for d in DAYS[dk]):
                dd[dk] = times
        if dd:
            trip_days[trip_id] = dd
            trips_of[rid].append(trip_id)

    def split_blocks(ts):
        blocks, cur = [], [ts[0]]
        for a, b in zip(ts, ts[1:]):
            if b - a > GAP_CAP:
                blocks.append(cur)
                cur = [b]
            else:
                cur.append(b)
        blocks.append(cur)
        return blocks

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

    def summarise(deps, keys, dk):
        # keys = [(route_id, 方向)]；同一路線號嘅幾個 route_id 係同一條線嘅走線
        # （例如 NLB 1 有「經沙咀懲教所」等），只取 trip 最多嗰條會漏走大半日班次
        # （實測 NLB 1：單取 1723 → 只見 17:30–25:10）。
        ts = sorted({t for rid, d in keys for t in (deps[rid][d].get(dk) or [])})
        if len(ts) < 2:
            return None
        blocks = split_blocks(ts)
        blocks = [b for b in blocks if len(b) >= 2]
        if not blocks:
            return None
        main = max(blocks, key=len)
        # <3 min gaps are overlapping frequency windows of two trip patterns, not real headways
        gaps = [b - a for a, b in zip(main, main[1:]) if 3 <= b - a <= GAP_CAP]
        if not gaps:
            res = [main[0], main[-1], None]
        else:
            typical = int(round(statistics.median(gaps)))
            q = statistics.quantiles(gaps, n=10) if len(gaps) >= 10 else None
            lo = int(round(q[0])) if q else min(gaps)
            hi = int(round(q[-1])) if q else max(gaps)
            res = [main[0], main[-1], typical, max(1, lo), max(1, hi)]
        # 額外服務段（最多 2 段，例如 962 回程早上＋傍晚）→ 附加 [first,last] pair
        others = sorted([b for b in blocks if b is not main], key=lambda b: b[0])
        for b in others[:2]:
            res += [b[0], b[-1]]
        return res

    def _dist_m(a, b):
        R = 6371000.0
        la1, la2 = math.radians(a[0]), math.radians(b[0])
        dla = la2 - la1
        dlo = math.radians(b[1] - a[1])
        h = math.sin(dla / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dlo / 2) ** 2
        return 2 * R * math.asin(math.sqrt(h))

    def load_ours():
        """(co, 路線號) -> {方向: [(lat, lon)…]}：由 app 自己嘅資料攞每條線每個方向嘅頭尾站座標。
        方向唔靠名字（「明德邨」vs「富寧花園」唔同名），靠座標最近邊個方向嘅總站，咁任何線都通用。"""
        res = defaultdict(lambda: defaultdict(list))

        def add(co, routes, stops):
            for r in (routes or []):
                p = r.get("p") or []
                if not p:
                    continue
                for k in (p[0],):
                    if 0 <= k < len(stops):
                        st = stops[k]
                        if isinstance(st, list):
                            lat, lon = (st[4], st[5]) if len(st) >= 6 else (st[3], st[4])
                        else:
                            lat, lon = st.get("lat"), (st.get("lng") or st.get("lon"))
                        if lat is not None and lon is not None:
                            res[(co, str(r.get("r", "")).upper())][r.get("b", "O")].append((float(lat), float(lon)))

        dd = os.path.join(ROOT, "data")
        try:
            idx = json.load(open(os.path.join(dd, "index.json"), encoding="utf-8"))
            add("K", [r for r in idx["routes"] if r["co"] == "K"], idx["stops"])
            add("C", [r for r in idx["routes"] if r["co"] == "C"], idx["stops"])
        except Exception as e:
            print("  ours index.json skipped:", e, file=sys.stderr)
        for fn, co in (("nlb.json", "N"), ("mtr.json", "M")):
            try:
                db = json.load(open(os.path.join(dd, fn), encoding="utf-8"))
                add(co, db.get("routes"), db.get("stops"))
            except Exception as e:
                print(f"  ours {fn} skipped:", e, file=sys.stderr)
        return res

    OURS = load_ours()

    def assign_dir(ll, terms):
        """GTFS trip 頭站座標 → 我哋資料入面嘅方向（'O'／'I'）；認唔到（或者兩個方向一樣近）回 ''。"""
        if not ll or not terms:
            return ""
        ds = []
        for b, pts in terms.items():
            ds.append((min((_dist_m(ll, q) for q in pts), default=1e9), b))
        ds.sort()
        best_d, best_b = ds[0]
        if best_d > 600:
            return ""
        if len(ds) > 1 and ds[1][0] - best_d < 150:      # 兩個方向嘅總站一樣近 → 唔肯定
            return ""
        return best_b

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
        terms = OURS.get((co, name)) or {}
        # route_id -> 方向 -> day type -> [departure minutes]
        deps = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
        for rid in rids:
            for tid in trips_of.get(rid, []):
                d = assign_dir(trip_first_ll.get(tid), terms)
                for dk, times in trip_days[tid].items():
                    deps[rid][d][dk].extend(times)

        primary = max(sorted(rids), key=lambda r: (trip_count.get(r, 0), r))
        allkeys = [(rid, d) for rid in rids for d in deps[rid]]
        days = {dk: s for dk in DAYS if (s := summarise(deps, allkeys, dk))}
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
        # 逐方向拆（O／I，靠總站座標認）：app 用 r.b 直接揀，唔使再靠名字比對
        dirs = []
        for d in sorted({d for rid in rids for d in deps[rid]}):
            keys = [(rid, d) for rid in rids if d in deps[rid]]
            dd = {dk: s for dk in DAYS if (s := summarise(deps, keys, dk))}
            if not dd:
                continue
            item = {"b": d} if d else {"n": (meta[primary]["route_long_name"] or "").strip()}
            item.update(dd)
            dirs.append(item)
        if dirs and (len(dirs) > 1 or dirs[0].get("b")):
            entry["d"] = dirs[:4]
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
