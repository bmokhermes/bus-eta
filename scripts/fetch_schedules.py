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

    # 同公司同路線號嘅幾個 route_id = 同一條線嘅走線（唔同起訖／唔同中途站）。
    # 早啲算 groups，因為 stop_times 掃描時要順手記低多走線組嘅站序。
    groups = defaultdict(set)
    for rid, r in meta.items():
        for co in AGENCY.get(r["agency_id"], []):
            name = (r["route_short_name"] or "").strip().upper()
            if not name:
                name = re.sub(r"\(持有樂悠卡[^)]*\)", "", (r["route_long_name"] or "")).strip()
            if name:
                groups[(co, name)].add(rid)
    multi_rids = {rid for rids in groups.values() if len(rids) > 1 for rid in rids}
    trip_rid = {t: v[0] for t, v in trip_meta.items()}

    print("scanning stop_times (51 MB)…")
    first_dep = {}
    trip_ends = {}
    trip_stops = {}          # 只記多走線組嘅 trip：trip_id -> [(seq, stop_id)]
    for st in rows(os.path.join(CACHE, "stop_times.txt")):
        tid = st["trip_id"]
        seq = int(st["stop_sequence"] or 0)
        sid = st.get("stop_id") or ""
        if trip_rid.get(tid) in multi_rids:
            trip_stops.setdefault(tid, []).append((seq, sid))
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
    # route_id -> [((count, (stop_id …)))]：同一個 route_id 可能有兩個方向／唔同走線嘅站序，全部留低
    _seqc = defaultdict(Counter)
    for tid, ss in trip_stops.items():
        if ss:
            _seqc[trip_rid[tid]][tuple(x[1] for x in sorted(ss))] += 1
    seqs_of_rid = {rid: c.most_common() for rid, c in _seqc.items() if c}
    del trip_stops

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

    def window_summary(ts):
        ts = sorted(set(ts))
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

    def summarise(deps, keys, dk):
        # keys = [(route_id, 方向)]；同一路線號嘅幾個走線 route_id 合併（時間去重）
        return window_summary([t for rid, d in keys for t in (deps[rid][d].get(dk) or [])])

    def block_for(ts):
        """→ (dayarr, sparsetimes)：正常用 dayarr；一日只有 1–2 班（例如 NA20 00:25／04:30）
        就用 sparsetimes（label 直接列時間），唔會再因為冇連續段而整條線消失。"""
        ts = sorted(set(ts))
        if not ts:
            return None, None
        arr = window_summary(ts)
        if arr:
            return arr, None
        return None, ts[:8]

    def _dist_m(a, b):
        R = 6371000.0
        la1, la2 = math.radians(a[0]), math.radians(b[0])
        dla = la2 - la1
        dlo = math.radians(b[1] - a[1])
        h = math.sin(dla / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dlo / 2) ** 2
        return 2 * R * math.asin(math.sqrt(h))

    OUR_STOPS = defaultdict(list)      # co -> [(idx, lat, lon)]
    OUR_POOL = defaultdict(lambda: defaultdict(set))   # (co, name) -> b -> {STOPS idx}
    OUR_ENDS = defaultdict(dict)                       # (co, name) -> b -> (起, 訖) 行車方向標示
    def load_ours():
        """(co, 路線號) -> {方向: [(lat, lon)…]}：由 app 自己嘅資料攞每條線每個方向嘅頭尾站座標。
        方向唔靠名字（「明德邨」vs「富寧花園」唔同名），靠座標最近邊個方向嘅總站，咁任何線都通用。"""
        res = defaultdict(lambda: defaultdict(list))

        def add(co, routes, stops, idx_base=0):
            for i in range(len(stops)):
                st = stops[i]
                if isinstance(st, list):
                    lat, lon = (st[4], st[5]) if len(st) >= 6 else (st[3], st[4])
                else:
                    lat, lon = st.get("lat"), (st.get("lng") or st.get("lon"))
                if lat is not None and lon is not None:
                    OUR_STOPS[co].append((idx_base + i, float(lat), float(lon)))
            coord_ = {idx_base + i: (float(stops[i][4]), float(stops[i][5])) for i in range(len(stops)) if isinstance(stops[i], list) and len(stops[i]) >= 6}
            for r in (routes or []):
                p = r.get("p") or []
                if not p:
                    continue
                nm_ = str(r.get("r", "")).upper()
                b_ = r.get("b", "O")
                ll0 = coord_.get(idx_base + p[0]) if isinstance(p[0], int) else None
                ll1 = coord_.get(idx_base + p[-1]) if isinstance(p[-1], int) else None
                if ll0 and ll1:
                    res[(co, nm_)][b_].append((ll0[0], ll0[1], ll1[0], ll1[1]))
                o_, d_ = r.get("o", ""), r.get("d", "")
                if co == "C" and b_ == "I":
                    o_, d_ = d_, o_
                OUR_ENDS[(co, nm_)][b_] = (o_, d_)
            for r in (routes or []):
                nm_ = str(r.get("r", "")).upper()
                for k in (r.get("p") or []):
                    if isinstance(k, int) and 0 <= k < len(stops):
                        OUR_POOL[(co, nm_)][r.get("b", "O")].add(idx_base + k)

        dd = os.path.join(ROOT, "data")
        try:
            idx = json.load(open(os.path.join(dd, "index.json"), encoding="utf-8"))
            add("K", [r for r in idx["routes"] if r["co"] == "K"], idx["stops"], 0)
            add("C", [r for r in idx["routes"] if r["co"] == "C"], idx["stops"], 0)
        except Exception as e:
            print("  ours index.json skipped:", e, file=sys.stderr)
        base = len(json.load(open(os.path.join(dd, "index.json"), encoding="utf-8"))["stops"]) if os.path.exists(os.path.join(dd, "index.json")) else 0
        for fn, co in (("nlb.json", "N"), ("mtr.json", "M"), ("gmb.json", "G")):
            try:
                db = json.load(open(os.path.join(dd, fn), encoding="utf-8"))
                add(co, db.get("routes"), db.get("stops"), base)
                base += len(db.get("stops") or [])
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

    def _nm_tokens(x):
        x = re.sub(r"\([^)]*\)", "", x or "")
        return [t for t in re.split(r"[\s/、,，]+", x) if len(t) >= 2]

    def side_match(stopnm, place):
        """站名同路線起／訖標示對唔對（「龍門居」vs 「屯門 (龍門居)」）。"""
        if not stopnm or not place:
            return False
        if stopnm in place or place in stopnm:
            return True
        return any(t and (t in stopnm or stopnm in t) for t in _nm_tokens(place))

    def dir_of(first_ll, last_ll, first_nm, last_nm, terms, ends):
        """trip 方向：先用站名對我們路線嘅起／訖標示，唔中就靠座標（頭站對 b 方向 p[0]、尾站對 p[-1]）。
        唔靠單一總站座標：CTB 962C 方向站表由三聖開始，GTFS 朝早班由龍門居開，差 1.1km。"""
        if ends:
            sc = []
            for b, (o_, d_) in ends.items():
                sc.append(((2 if (side_match(first_nm, o_) or side_match(last_nm, d_)) else 0)
                           - (1 if (side_match(first_nm, d_) or side_match(last_nm, o_)) else 0), b))
            sc.sort(reverse=True)
            if sc and sc[0][0] > 0 and (len(sc) == 1 or sc[0][0] > sc[1][0]):
                return sc[0][1]
        if not terms:
            return ""
        sc = []
        for b, arr in terms.items():
            if not arr:
                continue
            tot, ok = 0.0, False
            if first_ll:
                d0 = min(_dist_m(first_ll, (a[0], a[1])) for a in arr)
                tot += d0; ok = ok or d0 <= 800
            if last_ll:
                d1 = min(_dist_m(last_ll, (a[2], a[3])) for a in arr)
                tot += d1; ok = ok or d1 <= 800
            if ok:
                sc.append((tot, b))
        if not sc:
            return ""
        sc.sort()
        if sc[0][0] > 3000:
            return ""
        if len(sc) > 1 and sc[1][0] - sc[0][0] < 300:
            return ""
        return sc[0][1]

    # 我哋資料嘅站做網格索引，方便將 GTFS 站序對返 app 嘅 STOPS index
    _GRID = defaultdict(dict)
    for co_, arr in OUR_STOPS.items():
        for i_, la_, lo_ in arr:
            _GRID[co_].setdefault((round(la_ * 200), round(lo_ * 200)), []).append((i_, la_, lo_))

    def our_stop_idx(co, ll, max_m=150):
        if not ll:
            return None
        la, lo = ll
        cell = _GRID.get(co) or {}
        ki, kj = round(la * 200), round(lo * 200)
        best, bd = None, 1e9
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for i_, la_, lo_ in cell.get((ki + di, kj + dj), ()):
                    d = _dist_m(ll, (la_, lo_))
                    if d < bd:
                        bd, best = d, i_
        return best if bd <= max_m else None

    def seq_to_ours(co, rid, pool=None, d=None, terms=None, ends=None):
        """GTFS 站序 → 我哋 STOPS index；有 pool（該線該方向嘅站）就只喺 pool 內配最近（唔會撞到對面線月台）。"""
        pats = seqs_of_rid.get(rid) or []
        seq = None
        if pats:
            if terms:
                hit = [p for p in pats if dir_of(stop_ll.get(p[0][0]), stop_ll.get(p[0][-1]),
                                                 stop_name.get(p[0][0]), stop_name.get(p[0][-1]), terms, ends or {}) == d]
                seq = hit[0][0] if hit else pats[0][0]
            else:
                seq = pats[0][0]
        if not seq:
            return None
        pool_ll = []
        coord = {}
        for i_, la_, lo_ in OUR_STOPS.get(co, []):
            coord[i_] = (la_, lo_)
        if pool:
            pool_ll = [(i_, coord[i_][0], coord[i_][1]) for i_ in pool if i_ in coord]
        out = []
        for sid in seq:
            ll = stop_ll.get(sid)
            if not ll:
                return None
            best, bd = None, 1e9
            for i_, la_, lo_ in pool_ll:
                d_ = _dist_m(ll, (la_, lo_))
                if d_ < bd:
                    bd, best = d_, i_
            if best is None or bd > 300:
                return None
            out.append(int(best))
        return out

    def sp_label(rid, main_rid):
        """特別班次嘅短標籤：攞括號內容同主線唔同嗰句（例：經掃管笏）。"""
        ln = (meta[rid]["route_long_name"] or "").strip()
        ml = (meta[main_rid]["route_long_name"] or "").strip()
        if not ln or ln == ml:
            return "特別班次"
        br = [x.strip() for x in re.findall(r"\(([^()]*)\)", ln) if x.strip() and x.strip() not in ml]
        if br:
            origin_part = ln.split(" - ")[0]
            if len(br) == 1 and br[0] in origin_part:
                return "由" + br[0]          # 例：962C 三聖開 → 「由三聖」
            return "、".join(br[:2])
        return "特別班次"

    trip_count = Counter(rid for rid, _ in trip_meta.values())
    SP_MAX = 6          # 特別班次：同方向嘅次要走線、平日 ≤ 6 班、站序同該方向主走線唔同
    out = {}
    for (co, name), rids in sorted(groups.items()):
        terms = OURS.get((co, name)) or {}
        pools = OUR_POOL.get((co, name), {}) or {}
        coord = {i_: (la_, lo_) for i_, la_, lo_ in OUR_STOPS.get(co, [])}

        ends = OUR_ENDS.get((co, name)) or {}

        def tdir(tid):
            e = trip_ends.get(tid)
            return dir_of(trip_first_ll.get(tid), stop_ll.get(e[3]) if e else None,
                          stop_name.get(e[2]) if e else "", stop_name.get(e[3]) if e else "", terms, ends)

        # 每個 trip 嘅方向（頭＋尾站比對）；同時按 (rid, 方向) 儲 departures
        td = defaultdict(lambda: defaultdict(list))     # (rid, dir) -> dk -> [times]
        for rid in rids:
            for tid in trips_of.get(rid, []):
                d = tdir(tid)
                for dk, times in trip_days[tid].items():
                    td[(rid, d)][dk].extend(times)
        # 每個 (rid, dir) 嘅代表站序（該 rid 喺該方向最多 trip 用嘅 pattern）
        pseq = {}
        for rid in rids:
            pats = seqs_of_rid.get(rid) or []
            for d in sorted({d for (r_, d) in td if r_ == rid}):
                best = None
                for seq, cnt in pats:
                    if dir_of(stop_ll.get(seq[0]), stop_ll.get(seq[-1]), stop_name.get(seq[0]), stop_name.get(seq[-1]), terms, ends) != d:
                        continue
                    if best is None or cnt > best[1]:
                        best = (seq, cnt)
                if best is None and pats:
                    best = pats[0]
                if best:
                    pseq[(rid, d)] = best[0]

        def overlap(x, y):
            if not x or not y:
                return 0.0
            sx, sy = set(x), set(y)
            return len(sx & sy) / max(1, max(len(sx), len(sy)))

        def nwk(u):
            return len(td[u].get("wk") or [])

        # 逐方向：最多班嘅 unit 係主走線；同方向其他 unit：≤6 班且站序同主線唔同（<90% 重疊）→ 特別班次
        special = set()
        dir_prim = {}          # 方向 -> unit (rid, dir)
        for d in sorted({d for (_, d) in td}):
            units = sorted([u for u in td if u[1] == d], key=lambda u: (-nwk(u), u[0]))
            if not units:
                continue
            prim = units[0]
            dir_prim[d] = prim
            for u in units[1:]:
                if nwk(u) <= 0 or nwk(u) > SP_MAX:
                    continue
                if overlap(pseq.get(u), pseq.get(prim)) >= 0.9:
                    continue          # 同一走線重複 route_id → 唔算特別班次
                special.add(u)
        main_units = [u for u in td if u not in special]
        main_rids = {r_ for (r_, _) in main_units}
        main_rid = max(sorted(main_rids or rids), key=lambda r_: (nwk((r_, next((d for (r2, d) in td if r2 == r_), ""))), r_))

        allkeys = main_units
        days, tl = {}, {}
        for dk in DAYS:
            arr, sp_ = block_for(t for u in allkeys for t in (td[u].get(dk) or []))
            if arr:
                days[dk] = arr
            elif sp_:
                tl[dk] = sp_
        if not days and not tl:
            continue
        entry = {"nv": len(main_rids)}
        if any("循環" in (meta[r_]["route_long_name"] or "") for r_ in main_rids):
            entry["cir"] = 1
        names = []
        for r_ in sorted(main_rids, key=lambda r_: (-trip_count.get(r_, 0), r_)):
            ln = (meta[r_]["route_long_name"] or "").strip()
            if r_ != main_rid and ln and ln not in names:
                names.append(re.sub(r"\s*\(循環線\)\s*", "", ln))
        if names:
            entry["var"] = names[:3]
        entry.update(days)
        if tl:
            entry["tl"] = tl

        # 逐方向拆（O／I）：app 用 r.b 直接揀
        dirs = []
        for d in sorted({d for (_, d) in main_units}):
            keys = [u for u in main_units if u[1] == d]
            dd, dtl = {}, {}
            for dk in DAYS:
                arr, sp_ = block_for(t for u in keys for t in (td[u].get(dk) or []))
                if arr:
                    dd[dk] = arr
                elif sp_:
                    dtl[dk] = sp_
            if not dd and not dtl:
                continue
            prim = dir_prim.get(d, (main_rid, d))
            item = {"b": d} if d else {"n": (meta[prim[0]]["route_long_name"] or "").strip()}
            item.update(dd)
            if dtl:
                item["tl"] = dtl
            if len(rids) > 1:
                st_ = seq_to_ours(co, prim[0], pools.get(d), d, terms, ends) if prim else None
                if st_:
                    item["st"] = st_
            dirs.append(item)
        # 有方向認唔到（b='' 混入）就唔拆方向：寧願用合併數字，都唔好俾 app 揀錯方向
        if dirs and all(x.get("b") for x in dirs):
            entry["d"] = dirs[:4]

        # 特別班次（sp）：同方向次要走線、≤ 6 班、站序唔同
        if special:
            sp_out = []
            for (rid, d) in sorted(special, key=lambda u: (nwk(u), u[0])):
                summ, stl = {}, {}
                for dk in DAYS:
                    arr, sp_ = block_for(td[(rid, d)].get(dk) or [])
                    if arr:
                        summ[dk] = arr
                    elif sp_:
                        stl[dk] = sp_
                if not summ and not stl:
                    continue
                prim_rid = dir_prim.get(d, (main_rid, d))[0]
                item = {"n": sp_label(rid, prim_rid), "b": d, "wk_n": nwk((rid, d))}
                item.update(summ)
                if stl:
                    item["tl"] = stl
                st = seq_to_ours(co, rid, pools.get(d), d, terms, ends)
                if st:
                    item["st"] = st
                sp_out.append(item)
            if sp_out:
                entry["sp"] = sp_out[:4]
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
