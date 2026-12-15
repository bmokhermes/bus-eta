#!/usr/bin/env python3
"""Build data/nlb.json from the NLB (新大嶼山巴士) open-data API.

Source (CORS-enabled, no key):
  https://rt.data.gov.hk/v2/transport/nlb/route.php?action=list
  https://rt.data.gov.hk/v2/transport/nlb/stop.php?action=list&routeId=<id>

Each routeId is one direction (1 = 梅窩碼頭 > 大澳, 2 = 大澳 > 梅窩碼頭), and a
physical stop gets a different stopId per route, exactly like KMB's stop-eta
model — so we keep one STOPS entry per (route, stopId) and let the app's
buildGroups() collapse same-name stops within 150 m.

Output:
  {"v":1,"upd":"2026-12-15","stops":[[stopId,name_tc,name_en,lat,lon]],
   "routes":[{"k":"N:1","id":1,"r":"1","o":"梅窩碼頭","d":"大澳","p":[0,1,...]}]}

Usage: python3 scripts/fetch_nlb.py [--limit N]
"""
import json
import os
import re
import sys
import time
import urllib.request

BASE = "https://rt.data.gov.hk/v2/transport/nlb"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "nlb.json")
UA = {"User-Agent": "bus-eta-build/1.0"}


def get(url, tries=3):
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except Exception as e:                      # transient 5xx / timeout
            if n == tries - 1:
                raise
            print(f"    retry {n + 1}: {e}")
            time.sleep(1.5 * (n + 1))


def split_name(name):
    """"梅窩碼頭 > 大澳" → ("梅窩碼頭", "大澳")."""
    parts = re.split(r"\s*[>＞]\s*", (name or "").strip(), maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return (parts[0].strip(), "") if parts else ("", "")


def main():
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])

    routes_raw = get(f"{BASE}/route.php?action=list").get("routes", [])
    routes_raw.sort(key=lambda r: (str(r.get("routeNo", "")), r.get("routeId", 0)))
    if limit:
        routes_raw = routes_raw[:limit]

    stops_out, routes_out = [], []
    stop_idx = {}                                   # stopId → index in stops_out（NLB stopId 跨線共用）
    for n, r in enumerate(routes_raw, 1):
        rid = r["routeId"]
        try:
            data = get(f"{BASE}/stop.php?action=list&routeId={rid}").get("stops", [])
        except Exception as e:
            print(f"  !! route {rid} stops failed: {e}")
            continue
        p = []
        for s in data:
            try:
                lat = float(s.get("latitude") or 0)
                lon = float(s.get("longitude") or 0)
            except ValueError:
                lat = lon = 0.0
            sid = int(s["stopId"])
            # stopId 係跨線共用（route 1 同 route 9 嘅「梅窩碼頭」都係 id 1），
            # 重複出現時一定要指返原本個 index，唔可以 append(len-1) —— 之前就係咁
            # 令 4 號線全部站變咗上一個 append 嘅站名。
            if sid not in stop_idx:
                stop_idx[sid] = len(stops_out)
                stops_out.append([sid, s.get("stopName_c") or "", s.get("stopName_e") or "", lat, lon])
            p.append(stop_idx[sid])
        if len(p) < 2:
            continue
        o, d = split_name(r.get("routeName_c") or "")
        routes_out.append({
            "k": f"N:{rid}", "id": rid, "r": str(r.get("routeNo") or ""),
            "o": o, "d": d, "p": p,
            "nt": 1 if int(r.get("overnightRoute") or 0) else 0,
            "sp": 1 if int(r.get("specialRoute") or 0) else 0,
        })
        if n % 10 == 0:
            print(f"  {n}/{len(routes_raw)} routes…")
        time.sleep(0.15)                            # be polite to the gov API

    # 每個 routeId 只係一個方向，但同一個路線號有兩邊（1 = 梅窩→大澳、2 = 大澳→梅窩）。
    # app 用 (co, 路線號, b) 去重，所以一定要分返 'O'／'I'，否則搜尋只會見到一邊。
    by_num = {}
    for r in routes_out:
        by_num.setdefault(r["r"], []).append(r)
    for num, group in by_num.items():
        canon = min(group, key=lambda x: x["id"])
        o0, d0 = canon["o"], canon["d"]
        for r in group:
            # 用「括號外嘅地名」比對：8 號（梅窩(貝澳開)→東涌）都算東涌→梅窩方向
            strip = lambda x: re.sub(r"\s*\(.*?\)\s*", "", x or "").strip()
            reverse = o0 != d0 and (strip(r["d"]) == strip(o0) or strip(r["o"]) == strip(d0))
            r["b"] = "I" if reverse else "O"

    payload = {
        "v": 1,
        "src": "NLB 新大嶼山巴士 (rt.data.gov.hk v2)",
        "upd": time.strftime("%Y-%m-%d"),
        "stops": stops_out,
        "routes": routes_out,
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "wb") as f:
        f.write(raw)
    noc = sum(1 for s in stops_out if not s[3] or not s[4])
    print(f"wrote {OUT}  {len(raw):,} bytes  {len(routes_out)} routes / {len(stops_out)} stops"
          f"  ({noc} without coords, gz {len(__import__('gzip').compress(raw)):,})")


if __name__ == "__main__":
    main()
