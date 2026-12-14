#!/usr/bin/env python3
"""Build data/places.json — 地名層（站名 ≠ 地名嘅問題）。

每個地名記：中心點（由站名含該詞嘅站平均）、別名關鍵字、建議半徑、站數。
app 用 lib/place.js 將「用戶打嘅地名」展開成「一堆站」，再配對路線。

用法：
    python3 scripts/build_places.py            # 寫 data/places.json
    python3 scripts/build_places.py --dry      # 只印統計
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STOPS_SRC = ROOT / "data" / "index.json"
OUT = ROOT / "data" / "places.json"

# 用戶會打嘅地名（地區／社區／地標）。只保留站名有命中嘅。
SEEDS = [
    # 港島
    "中環", "金鐘", "上環", "西環", "堅尼地城", "石塘咀", "西營盤", "半山", "山頂",
    "灣仔", "銅鑼灣", "跑馬地", "天后", "北角", "鰂魚涌", "太古", "西灣河", "筲箕灣",
    "柴灣", "小西灣", "香港仔", "鴨脷洲", "薄扶林", "數碼港", "赤柱", "淺水灣", "海洋公園",
    # 九龍
    "尖沙咀", "尖東", "佐敦", "油麻地", "旺角", "太子", "大角咀", "深水埗", "長沙灣",
    "荔枝角", "美孚", "石硤尾", "九龍塘", "樂富", "橫頭磡", "黃大仙", "鑽石山", "慈雲山",
    "新蒲崗", "九龍城", "土瓜灣", "紅磡", "何文田", "油塘", "藍田", "觀塘", "牛頭角",
    "九龍灣", "彩虹", "啟德", "南昌", "奧運",
    # 新界東
    "沙田", "馬鞍山", "大圍", "火炭", "石門", "第一城", "沙田圍", "大埔", "太和",
    "粉嶺", "上水", "將軍澳", "寶琳", "坑口", "康城", "西貢", "清水灣",
    # 新界西
    "荃灣", "葵涌", "葵芳", "青衣", "大窩口", "屯門", "兆康", "天水圍", "元朗",
    "錦田", "東涌", "機場", "迪士尼", "東涌市中心",
]

# 別名：站名用字同地名唔同（只加已核實嘅）
ALIAS = {
    "尖沙咀": ["尖東"],
    "樂富": ["橫頭磡"],
    "佐敦": ["官涌"],
    "中環": ["蘭桂坊"],
    "銅鑼灣": ["維多利亞公園"],
    "旺角": ["弼街"],
    "深水埗": ["基隆街"],
    "荃灣": ["大河道"],
    "沙田": ["沙田正街"],
}

DEFAULT_R = 450        # 米：一個「地區」嘅合理步行範圍（app 設定可改）
GEO_MAX_SPREAD = 1500  # p90 散得太開（屯門、大埔）就唔做地理擴展，只用站名


def hav(a, b):
    R = 6371000.0
    la1, lo1 = math.radians(a[0]), math.radians(a[1])
    la2, lo2 = math.radians(b[0]), math.radians(b[1])
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def main():
    db = json.loads(STOPS_SRC.read_text())
    stops = db["stops"]
    pts = [(s[4], s[5]) for s in stops]

    places = []
    for name in SEEDS:
        hits = [i for i, s in enumerate(stops) if name in (s[2] or "")]
        if not hits:
            print(f"  skip {name}（站名冇命中）")
            continue
        kw = [name] + [k for k in ALIAS.get(name, []) if any(k in (stops[i][2] or "") for i in range(len(stops)))]
        c = (sum(pts[i][0] for i in hits) / len(hits), sum(pts[i][1] for i in hits) / len(hits))
        # 散幾開：p90 距離中心點。太散＝「大區」（屯門／大埔），地理擴展只會加雜訊。
        ds = sorted(hav(pts[i], c) for i in hits)
        p90 = ds[int(len(ds) * 0.9) - 1] if len(ds) > 1 else 0
        geo = bool(p90 <= GEO_MAX_SPREAD)
        inside = sum(1 for p in pts if hav(p, c) <= DEFAULT_R) if geo else len(hits)
        places.append({
            "n": name,
            "c": [round(c[0], 5), round(c[1], 5)],
            "geo": geo,
            "kw": kw[1:],          # 只需要存「額外」關鍵字，主名就係 n
            "s": len(hits),        # 站名直接命中數
            "in": inside,          # 建議半徑內站數（geo=false 時＝直名站數）
            "d": int(p90),         # p90 散佈（診斷用）
        })

    places.sort(key=lambda p: -int(p["s"]))
    out = {"v": "1", "defR": DEFAULT_R, "places": places}
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(places)} places, {len(text.encode())} bytes")
    for p in places[:8]:
        print(f"   {p['n']:<8} geo={str(p['geo']):<5} 直名 {p['s']:>3} 站 → {p['in']:>3} 站  p90={p['d']}m kw={p['kw']}")
    off = [p["n"] for p in places if not p["geo"]]
    print("geo=false（只用站名）:", "、".join(off))
    if "--dry" not in sys.argv:
        OUT.write_text(text + "\n")
        print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
