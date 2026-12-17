#!/usr/bin/env python3
"""Build data/mtr.json — 港鐵巴士（Light Rail Feeder Bus，K 線／506）。

資料來源：hkbus routeFareList（https://data.hkbus.app/routeFareList.min.json）
  · 只取 co == ['lrtfeeder'] 嘅路線（其餘 KMB／CTB／GMB／NLB 我哋自己已有）
  · 站 ID 同 MTR 官方 API 嘅 busStopId 一模一樣（例：K53-U010），所以 ETA 直接對得返
官方 ETA：POST https://rt.data.gov.hk/v1/transport/mtr/bus/getSchedule {language, routeName}
  一次過回一條線所有站（U／D 兩邊都有），app.js 用 mtrSched() 取。

輸出格式（同 nlb.json 一致，app.js mergeMtr 讀）：
  stops : [[id, name_tc, name_en, lat, lon], ...]
  routes: [{k, r, b, id, o, d, oe, de, p:[stop index...]}, ...]
  k = "M:" + hkbus route key（同一路線多個變體都獨一無二）
"""
import json, os, sys, time, gzip, urllib.request

URL = "https://data.hkbus.app/routeFareList.min.json"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "mtr.json")
UA = {"User-Agent": "hermes-bus-eta-build/1.0", "Accept-Encoding": "gzip"}


def fetch():
    for i in range(3):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(URL, headers=UA), timeout=120).read()
            try:
                raw = gzip.decompress(raw)
            except OSError:
                pass
            return json.loads(raw)
        except Exception as e:
            print("retry", i, e, file=sys.stderr)
            time.sleep(2)
    raise SystemExit("cannot fetch hkbus data")


def main():
    db = fetch()
    routes, stoplist = db["routeList"], db["stopList"]
    idx, stops, out = {}, [], []
    for hkey, v in routes.items():
        if v.get("co") != ["lrtfeeder"]:
            continue
        ids = (v.get("stops") or {}).get("lrtfeeder") or []
        if len(ids) < 2:
            continue
        p = []
        for sid in ids:
            if sid not in idx:
                s = stoplist.get(sid) or {}
                loc = s.get("location") or {}
                nm = s.get("name") or {}
                if loc.get("lat") is None or loc.get("lng") is None:
                    print("skip stop without coords:", sid, file=sys.stderr)
                    p = []
                    break
                idx[sid] = len(stops)
                stops.append([sid, nm.get("zh") or "", nm.get("en") or "", loc["lat"], loc["lng"]])
            p.append(idx[sid])
        if len(p) < 2:
            continue
        b = (v.get("bound") or {}).get("lrtfeeder", "O")
        out.append({
            "k": "M:" + hkey, "r": v["route"], "b": "I" if b == "I" else "O",
            "id": hkey,
            "o": (v.get("orig") or {}).get("zh") or "",
            "d": (v.get("dest") or {}).get("zh") or "",
            "oe": (v.get("orig") or {}).get("en") or "",
            "de": (v.get("dest") or {}).get("en") or "",
            "p": p,
        })
    out.sort(key=lambda r: (r["r"], r["b"], r["k"]))
    data = {
        "v": 1,
        "src": "hkbus routeFareList (lrtfeeder) / data.hkbus.app",
        "upd": time.strftime("%Y-%m-%d"),
        "stops": stops,
        "routes": out,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    names = sorted({r["r"] for r in out})
    print(f"{len(out)} routes / {len(names)} route nos / {len(stops)} stops -> {os.path.normpath(OUT)} ({os.path.getsize(OUT)//1024} KB)")
    print(" ".join(names))


if __name__ == "__main__":
    main()
