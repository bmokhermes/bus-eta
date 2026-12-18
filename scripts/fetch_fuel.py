#!/usr/bin/env python3
"""Build data/fuel.json (加油站, P8) from the Consumer Council 油價資訊通 API.

Source (build-time, no key, plain GET):
  https://oil-price.consumer.org.hk/tc/api/station/station-info
  197 KB JSON — 178 auto-fuel stations (114 petrol/diesel + 64 LPG), every one
  with zh address, lat/lon, phone, opening hours, company and fuel types.
  TSV/CSV per-station detail does NOT exist on data.gov.hk: the FSD
  「持牌加油站」dataset is only planned for 12/2026 and not published yet; the
  only government file is EMSD's LPG-only filling-station CSV (66 rows).

Output: [[name, addr, lat, lon, co, fuels, hours, tel], ...]
  name  : station name (zh), stays as published (brand is NOT in the name)
  addr  : full zh address
  co    : company short name — 中石化 / 中國石油 / 加德士 / 埃索 / 蜆殼
  fuels : letters g=汽油 d=柴油 l=石油氣 (unleaded-regular/premium → g,
          diesel → d, auto-lpg / auto-lpg-dedicated-site → l)
  hours : '' unknown, else e.g. '24小時', '07:00–23:00'
  tel   : 8-digit phone, '2627 0974' style (display format)

`--check` (optional) re-pulls the two cross-check sources used when deciding
the merge and prints overlap stats — it never writes anything:
  · hongkongdir.hk 黃頁分類「油站」 186 listings — /yp/listc_油站/N/ pages 1..19.
    Directory copy is stale: 144/186 phones match ours, rest are relayed
    operators, closed sites, or the 3 易高 rows that share one phone number.
  · EMSD 石油氣加氣站 CSV (66 rows) — matches our 64 LPG rows within ~150 m
    (the 3 coordinate-diff rows are the same stations, geocoded differently).

Run:  python3 scripts/fetch_fuel.py           # use cached raw JSON if present
      python3 scripts/fetch_fuel.py --refresh # re-pull the CC API
      python3 scripts/fetch_fuel.py --check   # + cross-check stats
"""
import csv
import io
import json
import math
import pathlib
import re
import sys
import unicodedata
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / 'data' / 'fuel.json'
CACHE = ROOT / 'scripts' / '.cache' / 'fuel_cc.json'
URL = 'https://oil-price.consumer.org.hk/tc/api/station/station-info'
HD_URL = 'https://www.hongkongdir.hk/yp/listc_%E6%B2%B9%E7%AB%99/{p}/'
HD_PAGES = 19
EMSD_URL = 'https://www.emsd.gov.hk/filemanager/en/content_268/dataset/lpg_filling_station.csv'
UA = {'User-Agent': 'Mozilla/5.0 (bus-eta-build/1.0; personal project)'}

FUEL = {
    'unleaded-regular-gasoline': 'g',
    'unleaded-premium-gasoline': 'g',
    'diesel': 'd',
    'auto-lpg': 'l',
    'auto-lpg-dedicated-site': 'l',
}
def clean(s) -> str:
    return re.sub(r'\s+', ' ', str(s or '')).strip()


def one(v):
    """The CC API returns every scalar wrapped in a one-element list."""
    if isinstance(v, list):
        return v[0] if v else ''
    return v if v is not None else ''


def hk_bbox(lat: float, lon: float) -> bool:
    return 22.1 < lat < 22.6 and 113.8 < lon < 114.5


def fmt_hours(s: str) -> str:
    s = clean(s)
    if not s:
        return ''
    s = s.replace(' ', '')
    s = re.sub(r'(?<=\d)-(?=\d)', '–', s)      # 07:00-23:00 → 07:00–23:00
    return s


def fmt_tel(s: str) -> str:
    d = re.sub(r'\D', '', str(s or ''))
    if d.startswith('852'):
        d = d[3:]
    return f'{d[:4]} {d[4:8]}' if len(d) >= 8 else d


def fetch_raw(refresh: bool) -> dict:
    if CACHE.exists() and not refresh:
        return json.loads(CACHE.read_text(encoding='utf-8-sig'))
    req = urllib.request.Request(URL, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        doc = json.loads(r.read())
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_bytes(json.dumps(doc, ensure_ascii=False).encode())
    return doc


def build(doc: dict) -> list[list]:
    companies = {}
    for c in doc.get('companies') or []:
        oid = str(c.get('oid') or '')
        short = clean(one(c.get('short_name'))) or clean(one(c.get('name')))
        if oid and short:
            companies[oid] = short
    rows, skipped = [], 0
    for s in doc.get('stations') or []:
        name = clean(one(s.get('short_name')))
        addr = clean(one(s.get('address')))
        try:
            lat = float(str(one(s.get('latitude'))).strip())
            lon = float(str(one(s.get('longitude'))).strip())
        except ValueError:
            skipped += 1
            continue
        if not name or not hk_bbox(lat, lon):
            skipped += 1
            continue
        ref = str(one(s.get('company')) or '')          # ':company:13:'
        oid = ref.split(':')[2] if ref.startswith(':company:') else ''
        co = companies.get(oid, '')
        fuels = ''.join(sorted({FUEL[x] for x in (s.get('oil_supply') or []) if x in FUEL}))
        rows.append([name, addr, round(lat, 5), round(lon, 5), co, fuels,
                     fmt_hours(one(s.get('office_hours'))), fmt_tel(one(s.get('tel')))])
    rows.sort(key=lambda r: (r[0], r[1], r[4]))
    # exact duplicates (same name+addr+company) are a source glitch, drop them
    seen, out = set(), []
    for r in rows:
        k = (r[0], r[1], r[4])
        if k in seen:
            skipped += 1
            continue
        seen.add(k)
        out.append(r)
    print(f'kept {len(out)} / skipped {skipped}', file=sys.stderr)
    return out


# ---------- cross-check (optional, read-only) ----------

def norm_addr(a: str) -> str:
    a = unicodedata.normalize('NFKC', a or '')
    a = re.sub(r'\(.*?\)|（.*?）', '', a)
    for x in ('香港', '九龍', '新界'):
        a = a.replace(x, '')
    a = re.sub(r'[\s,，、]', '', a)
    a = re.sub(r'地段.*', '', a)
    return a


def dist_m(a, b):
    r = 6371000
    dlat = math.radians(b[0] - a[0])
    dlon = math.radians(b[1] - a[1])
    la1, la2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin(dlat / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dlon / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def fetch_hkdir() -> list[dict]:
    out = []
    for p in range(1, HD_PAGES + 1):
        req = urllib.request.Request(HD_URL.format(p=p), headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r:
            s = r.read().decode('utf-8', 'ignore')
        for m in re.finditer(r'<tr><td colspan="4"><p><strong><a href="([^"]+)"\s*>(.*?)</a></strong>(.*?)</p></td>', s, re.S):
            rest = m.group(3)
            brand = re.search(r'>\s*油站\s*>\s*([^<]+)<', rest)
            phone = re.search(r'電話:</span>\s*([^\s<]+)', rest)
            addr = re.search(r'公司地址:</span>\s*(.*?)\s*$', rest.strip())
            out.append({
                'name': clean(m.group(2)),
                'brand': clean(brand.group(1)) if brand else '',
                'tel': fmt_tel(phone.group(1) if phone else '').replace(' ', ''),
                'addr': clean(addr.group(1)) if addr else '',
            })
    return out


def fetch_emsd() -> list[tuple]:
    req = urllib.request.Request(EMSD_URL, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        txt = r.read().decode('utf-8-sig')
    return [(float(x['Latitude']), float(x['Longitude'])) for x in csv.DictReader(io.StringIO(txt))]


def check(rows: list[list]) -> None:
    ours_tel = {r[7].replace(' ', '') for r in rows}
    ours_addr = {norm_addr(r[1]) for r in rows}

    hd = fetch_hkdir()
    hd_tel = {x['tel'] for x in hd}
    hd_addr_hits = sum(1 for x in hd if norm_addr(x['addr']) in ours_addr)
    print(f'hongkongdir.hk 油站: {len(hd)} listings / {len(hd_tel)} unique phones')
    print(f'  phone overlap with snapshot: {len(ours_tel & hd_tel)}')
    print(f'  address overlap (normalised): {hd_addr_hits}')
    print(f'  listings not in snapshot: {len(hd) - sum(1 for x in hd if x["tel"] in ours_tel or norm_addr(x["addr"]) in ours_addr)}')

    lpg = [(r[2], r[3]) for r in rows if 'l' in r[5]]
    emsd = fetch_emsd()
    near = sum(1 for p in emsd if min((dist_m(p, q) for q in lpg), default=1e9) <= 150)
    print(f'EMSD LPG CSV: {len(emsd)} rows; within 150 m of our {len(lpg)} LPG rows: {near}')


def main() -> None:
    refresh = '--refresh' in sys.argv
    doc = fetch_raw(refresh)
    rows = build(doc)
    if len(rows) < 150:
        sys.exit(f'refusing to write only {len(rows)} rows — source looks wrong')
    raw = json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode()
    OUT.write_bytes(raw)
    import gzip
    gz = len(gzip.compress(raw, 9))
    petrol = sum(1 for r in rows if 'g' in r[5])
    lpg = sum(1 for r in rows if 'l' in r[5])
    print(f'wrote {OUT}  {len(raw):,} bytes raw / {gz:,} bytes gzip  '
          f'({len(rows)} stations, {petrol} sell 汽油, {lpg} sell 石油氣)')
    if '--check' in sys.argv:
        check(rows)


if __name__ == '__main__':
    main()
