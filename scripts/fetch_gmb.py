#!/usr/bin/env python3
"""Build data/gmb.json — 綠色專線小巴路線＋站（TD GMB ETA API 快照）。

API: https://data.etagmb.gov.hk
  GET /route/{region}                        → 路線號清單（HKI / KLN / NT）
  GET /route/{region}/{code}                 → route_id + 方向 + 班次表
  GET /route-stop/{route_id}/{route_seq}     → 該方向嘅站序（stop_id + 中英文名）
  GET /stop/{stop_id}                        → 座標

⚠️ 呢個 API 有 WAF／rate limit：短時間大量請求會回 403（HTML 錯誤頁，唔係 JSON），
   而且之後幾分鐘至幾十分鐘所有請求都會 403。所以：
   - 用 curl（同樣請求 urllib 會 403，curl 就 200——TLS/header 指紋差異）
   - 全域節流（預設 0.35s 一個 ≈ 2.8 req/s），`--fast` 可以加快
   - 每個回應 cache 落盤（預設 ~/.cache/gmb_raw，可用 GMB_CACHE 改），重跑唔會再打 API
   - 遇到 403 退避重試（20s／60s／180s），仍然唔得就跳過該項

輸出（同 index.json 對齊，app 直接 merge）：
{
  "v": "2026-12-15",
  "stops": [[id, name_tc, name_en, lat, lon], ...],
  "routes": [{"k":"G:2002329:1","id":2002329,"s":"1","r":"12","reg":"KLN","o":"白田","d":"旺角東站",
              "hw":[[mask,"06:00","20:00",60],...],"p":[stop index, ...]}, ...]
}

用法：
    python3 scripts/fetch_gmb.py              # 抓＋寫（有 cache 就快）
    python3 scripts/fetch_gmb.py --limit 2    # 每個 region 只做 2 條線（試跑）
    python3 scripts/fetch_gmb.py --fast       # 唔節流（小心 403）
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "gmb.json"
BASE = "https://data.etagmb.gov.hk"
UA = "bus-eta-build/1.0"
CACHE = Path(os.environ.get("GMB_CACHE", str(Path.home() / ".cache" / "gmb_raw")))
CACHE.mkdir(parents=True, exist_ok=True)

GAP = 0.12 if "--fast" in sys.argv else 0.35
_lock = threading.Lock()
_next = [0.0]
_stats = {"hit": 0, "net": 0, "blocked": 0}


def _gate():
    """全域節流：所有 thread 排住一個一個出，唔會一齊打到 WAF。"""
    with _lock:
        wait = _next[0] - time.time()
        if wait > 0:
            time.sleep(wait)
        _next[0] = time.time() + GAP


def _cache_file(path):
    return CACHE / (urllib.parse.quote(path.strip("/"), safe="")[:170] + ".json")


def get(path, tries=3):
    cf = _cache_file(path)
    if cf.exists():
        try:
            d = json.loads(cf.read_text())
            _stats["hit"] += 1
            return d
        except Exception:
            pass
    url = BASE + path
    for n in range(tries):
        _gate()
        p = subprocess.run(["curl", "-sS", "--compressed", "-m", "25", "-A", UA, url],
                           capture_output=True, text=True)
        out = (p.stdout or "").strip()
        if p.returncode == 0 and out.startswith("{"):
            try:
                data = json.loads(out)
                _stats["net"] += 1
                try:
                    cf.write_text(out)
                except Exception:
                    pass
                return data
            except Exception:
                pass
        back = [20, 60, 180][min(n, 2)]
        _stats["blocked"] += 1
        print(f"  … 403/錯誤 {path} — 等 {back}s 再試 ({n+1}/{tries})", flush=True)
        time.sleep(back)
    raise RuntimeError(f"fetch failed: {path}")


def main():
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])

    t0 = time.time()
    # 先探一次：如果 API 仲封緊（403），唔好浪費 3 次退避（20+60+180s）就開始
    try:
        get("/route/HKI", tries=1)
    except Exception:
        print("API 而家封鎖緊（403）— 過一陣再跑；cache 會令重跑好快", flush=True)
        sys.exit(2)
    regions = {}
    for reg in ("HKI", "KLN", "NT"):
        regions[reg] = get(f"/route/{reg}")["data"]["routes"]
    print("route codes: " + ", ".join(f"{k} {len(v)}" for k, v in regions.items()), flush=True)

    jobs = []
    for reg, codes in regions.items():
        for code in (codes[:limit] if limit else codes):
            jobs.append((reg, code))

    def one_route(job):
        reg, code = job
        try:
            return reg, code, get(f"/route/{reg}/{urllib.parse.quote(code)}")["data"]
        except Exception as e:
            print("  ! route", reg, code, e, flush=True)
            return reg, code, []

    details = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for n, (reg, code, data) in enumerate(ex.map(one_route, jobs), 1):
            details.append((reg, code, data))
            if n % 100 == 0:
                print(f"  … route {n}/{len(jobs)} ({time.time()-t0:.0f}s)", flush=True)
    dirs = sum(len(v.get("directions") or []) for _, _, variants in details for v in variants)
    print(f"route codes done: {len(details)}, directions={dirs} ({time.time()-t0:.0f}s)", flush=True)

    seq_jobs = []
    for reg, code, data in details:
        for var in data:
            for d in (var.get("directions") or []):
                seq_jobs.append((reg, code, var, d))

    def one_seq(j):
        reg, code, var, d = j
        try:
            return j, get(f"/route-stop/{var['route_id']}/{d['route_seq']}")["data"]["route_stops"]
        except Exception as e:
            print("  ! route-stop", var.get("route_id"), d.get("route_seq"), e, flush=True)
            return j, []

    seqs = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for n, (j, st) in enumerate(ex.map(one_seq, seq_jobs), 1):
            seqs.append((j, st))
            if n % 100 == 0:
                print(f"  … route-stop {n}/{len(seq_jobs)} ({time.time()-t0:.0f}s)", flush=True)
    print(f"route-stop done: {len(seqs)} ({time.time()-t0:.0f}s)", flush=True)

    stop_name = {}
    for j, st in seqs:
        for s in st:
            sid = s["stop_id"]
            if sid not in stop_name:
                stop_name[sid] = (s.get("name_tc") or "", s.get("name_en") or "")
    print(f"unique stops: {len(stop_name)} ({time.time()-t0:.0f}s)", flush=True)

    def one_stop(sid):
        try:
            c = get(f"/stop/{sid}")["data"]["coordinates"]["wgs84"]
            return sid, (c["latitude"], c["longitude"])
        except Exception as e:
            print("  ! stop", sid, e, flush=True)
            return sid, (None, None)

    coords = {}
    keys = list(stop_name.keys())
    with ThreadPoolExecutor(max_workers=3) as ex:
        for n, (sid, xy) in enumerate(ex.map(one_stop, keys), 1):
            coords[sid] = xy
            if n % 500 == 0:
                print(f"  … stop {n}/{len(keys)} ({time.time()-t0:.0f}s)", flush=True)
    missing = sum(1 for v in coords.values() if v[0] is None)
    print(f"coords done, missing={missing} ({time.time()-t0:.0f}s)", flush=True)

    stops, sidx = [], {}
    for sid, (tc, en) in stop_name.items():
        la, lo = coords.get(sid, (None, None))
        if la is None:
            continue
        sidx[sid] = len(stops)
        stops.append([sid, tc, en, round(la, 5), round(lo, 5)])

    routes = []
    for j, st in seqs:
        reg, code, var, d = j
        p = [sidx[s["stop_id"]] for s in st if s["stop_id"] in sidx]
        if len(p) < 2:
            continue
        hw = []
        for h in (d.get("headways") or []):
            mask = "".join("1" if w else "0" for w in (h.get("weekdays") or []))
            if h.get("public_holiday"):
                mask += "H"
            hw.append([mask, (h.get("start_time") or "")[:5], (h.get("end_time") or "")[:5] or None,
                       h.get("frequency"), h.get("frequency_upper")])
        routes.append({
            "k": f"G:{var['route_id']}:{d['route_seq']}",
            "id": var["route_id"],
            "s": str(d["route_seq"]),
            "r": code,
            "reg": reg,
            "o": d.get("orig_tc") or "",
            "d": d.get("dest_tc") or "",
            "oe": d.get("orig_en") or "",
            "de": d.get("dest_en") or "",
            "desc": var.get("description_tc") or "",
            "hw": hw,
            "p": p,
        })

    routes.sort(key=lambda r: (r["reg"], r["r"], r["s"]))
    out = {"v": time.strftime("%Y-%m-%d"), "routes": routes, "stops": stops}
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    OUT.write_text(text + "\n")
    print(f"routes={len(routes)} stops={len(stops)} bytes={len(text.encode())} "
          f"({len(text.encode())/1024:.0f} KB) cache(hit/net/blocked)="
          f"{_stats['hit']}/{_stats['net']}/{_stats['blocked']} in {time.time()-t0:.0f}s "
          f"→ {OUT.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    main()
