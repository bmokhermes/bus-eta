# 出行通HK by BM · Bus ETA PWA

香港巴士＋專線小巴實時到站時間，九巴（KMB）＋城巴（Citybus）＋綠色專線小巴（GMB）。純靜態 PWA，無 build step、無後端、無 key。

## 檔案

```
index.html            版面
app.css               樣式（淺色／深色自動跟系統）
app.js                全部邏輯：資料載入、站點合併、ETA、搜尋、路由
lib/fare.js           車費純函數（解析、對齊、格式化、加總）— 有單元測試
tests/                node --test 單元測試（車費）＋ fixture
sw.js                 service worker：app shell 離線、API 網絡優先＋快取保底
manifest.webmanifest  PWA manifest（standalone、圖示）
icons/                icon-192 / icon-512 / maskable / apple-touch
data/index.json       壓縮後的站＋路線資料（~1.4 MB，gzip 後 ~330 KB）
build_data.py         重新抓 data.gov.hk 資料並打包（需要時才跑）
preview/              手機尺寸截圖
```

## 本地預覽

```bash
cd /opt/data/profiles/webdev-bot/projects/bus-eta
python3 -m http.server 8731
# 開 http://127.0.0.1:8731/
```

## 資料來源（全部 CORS 開放，瀏覽器可直接呼叫）

| 用途 | Endpoint |
|---|---|
| 九巴站點資料（一次過） | `data.etabus.gov.hk/v1/transport/kmb/stop/` |
| 九巴路線／站序（一次過） | `.../kmb/route/`、`.../kmb/route-stop/` |
| 九巴某站所有路線 ETA | `.../kmb/stop-eta/{stop_id}` |
| 城巴路線／站序／站名（一次過） | `rt.data.gov.hk/v2/transport/citybus/{route,route-stop,stop}` |
| 城巴 ETA | `rt.data.gov.hk/v2/transport/citybus/eta/CTB/{stop_id}/{route}` |

注意：城巴 ETA 路徑係 **stop 先、route 後**（官方 spec 7. ETA API），調轉會回 200 但 `data: []`。

## 收藏

兩種，都存喺 localStorage（`buseta.saved.v2`）：

- **路線＋站**（撳路線右邊 ☆）：首頁「我嘅班次」一行一條線，顯示下一至三班；撳入去係該路線全部站，並自動捲到、highlight 你嗰個站。
  同一路線釘咗多過一個班次（唔同方向、或者唔同站）時，預設合併成一組：路線號做組頭，
  下面每個方向／站各一行（`→`／`←` + 目的地 + 站名）。
  想返一行一條，喺首頁最底「同一路線合併」開關熄佢（存 `buseta.prefs.v1`）。
- **成個站**（撳站名右上大 ☆）：首頁一張卡，顯示該站最快嘅 5 條線；每行都可以撳入該路線嘅站序。

舊版（只有收藏站）嘅資料會自動升級一次，之後 `buseta.saved.v1` 會被移除。

## 站點合併同去重

同公司、同名、相距 ≤150 m 嘅站會合併成一張卡（例如「馬鞍山市中心」6 個月台 → 一張卡顯示所有路線），
所以唔會出現 6 個同名搜尋結果、亦唔會漏咗其他月台嘅車。合併喺前端 `buildGroups()` 做，唔算改動原始資料。

同一班車經常被報兩次（九巴 `service_type` 1／3、或者同一路線經兩個月台），時間會差 3–100 秒。
所以合併後嘅 ETA 會做去重：**只有來自唔同來源、相差 ≤150 秒** 嘅紀錄才算同一班車，保留最早嗰個；
同一個來源相隔一分鐘嘅兩班車係真嘅，唔會被合併。

## 路線站序嘅行車時間估算

路線頁每站右邊顯示「由第一站到呢度大約幾多分」，全部係估算，唔係官方班次表：

- 逐段（相鄰兩站）計算：如果同一段兩邊站嘅 ETA 名單有合理配對（時間差喺該段距離對應嘅 8–45 km/h 範圍內），取中位數做該段行車時間
- 冇 ETA（深宵、尾班車已過）就退回用距離估算：約 21 km/h + 每站少少上落客時間
- 總時間 = 逐段相加；頁首顯示「全程約 X 分」
- 由收藏班次撳入嚟（有 ?s= 站）時，每站右邊多一行綠色「＋N 分」，係由**你嗰個站**起計；
  頁首同時顯示「由呢站去總站約 X 分」。highlight 之前嘅站唔顯示（因為已經過咗）

已釘班次同站點每 15 秒自動更新一次。

## 設定頁

header 右上齒輪 → `#/settings`，設定存 `buseta.prefs.v1`：

- **顯示天氣**：header 下顯示香港天文台即時氣溫／濕度／警告（沙田站，CORS 開放，10 分鐘 cache）
- **同一路線合併**：同一路線嘅唔同方向／站合併成一組
- **站名排前**：我嘅班次入面，站名做主行、目的地做副行（預設開；熄咗回復目的地行先）
- 版本號 + 一鍵「重新載入」（清 service worker + cache）

`?geo=22.4246,114.2316` 可以直接將位置釘死（測試或分享固定位置用）。

## 搜尋排序

路線號同地名而家用**同一套規則**，所以兩類查詢出嘅段落、排序一致（v139 之前係兩條唔同嘅路：打路線號有「附近」但冇「車站」，打地名就調轉，而且只對路線嘅起訖文字，唔會搵到「經過呢度」嘅線）。

- **命中來源**：① 路線號 完全＝0／前綴＝1／包含＝2；② 站名包含；③ 由命中嘅站反查經過佢嘅路線（分數 3）
- **路線排序**：分數 → 最近站距離 → 路線號（數字序）→ 公司；每間公司最多 20 條，合共 40 條（先保證公平分配，有位剩再補）
- **車站排序**：有 GPS 按距離（取最近月台），冇 GPS 保持原本次序；最多 12 個
- **段落**：永遠只有「路線」＋「車站」兩段；打路線號時「車站」= 呢條線沿線嘅站（就近排），打地名時「車站」= 站名命中嘅站
- 同路線同方向只會出現一次（九巴 service_type 1/3 會 dedupe）；純邏輯喺 `lib/search.js`，測試 `node --test tests/search.test.mjs`
城巴路線資料係「一條線一個起訖」，所以反方向會自動對調起點／終點顯示。

## 「附近」同搜尋嘅關係

- 撳「附近」= 清空搜尋框 + 列出最近 12 個站（同名 150 m 內已合併，距離取最近月台）
- 已知道位置時會即時出列表，再喺背景靜靜更新座標；未知道位置先顯示「定位中…」（8 秒 timeout，9 秒後提示）
- 打字時只會有「路線」＋「車站」兩段（v139 起取消咗獨立嘅「附近（關鍵字）」段：打 87D 時「車站」本身就係 87D 沿線最近嘅站，唔使重複兩段）
- 定位成功嗰刻如果輸入框有字，會自動重跑嗰個搜尋，唔會硬蓋走

## 方向只顯示兩邊（v153）

大型轉車站（屯門公路轉車站）月台方向原本會算出 3–4 個方位（東南／東／南／西北）。而家**最多兩邊**：

- 揀最多月台嗰個做第一邊；再揀同佢最相反（≥120°）而又最多月台嘅做第二邊
- 其餘方位按角度就近歸邊（東／南 → 東南行）
- 每條線歸邊：睇佢服務邊幾個月台，再同兩邊比對（多數者勝，打和先入「未能判斷」）
- 實測：`屯門公路轉車站|0` → `東南行 45 條線` / `西北行 4 條線`（原本 11/3/31/4 四段）

## 完全命中站名 → 車站排前（v153）

- 打嘅字**完全等於**站名（`海栢花園`）→ 車站段先，路線段後
- 打路線號（`87D`）或者部分字（`海栢`、`馬鞍山`）→ 照舊路線先行
- 唔加排序 dropdown：規則固定、少一個控制；真有需要再加

## 只在某方向收藏 → 撳入去都係嗰個方向（v151）

- P1 卡（只收藏一個方向嘅）撳入 P3 → URL 帶 `?m=<stop ids>`，一入嚟就過濾到嗰個方向，「顯示」列會亮住嗰個方向
- **方向歸屬改用 static 路線資料**（邊幾個月台有呢條 route+dir），唔再靠 ETA API 回應：
  ETA 有時漏一個月台，同一頁兩次 load 得出唔同分段（實測 17/6/22 → 26/6/13）
- 同一條 route+dir 喺組內兩個方向都有月台（大型轉車站）→ 唔標方向，歸「未能判斷方向」

## 車站頁分方向（v149）

同一個「站」合併咗兩邊馬路嘅月台時，P3 路線清單唔再兩邊撈埋：

```
──── 南行 · 18 條線 ────
89D  烏溪沙站     即將 2分 19分
87K  錦英苑(循環線) 即將 7分 15分
──── 東行 · 13 條線 ────
286C 利安          8分 26分 55分
```

- 分類用**每個月台自己嘅行車方向**（`memberDir()`，一樣係圓平均／眾數規則）
- 段頭 sticky，滾動時仍然見到自己喺邊個方向
- 路線清單上方有「顯示」列：`全部｜南行｜東行` —— **純過濾畫面**，唔會改收藏；卡頭方向標籤跟住過濾走（揀「全部」就唔顯示）
- 排版：`.sidesave` padding 14px（同 `.card-h` 對齊），`li.sechead` padding 8px（`.rows` 已有 6px）→ 三者文字左邊都喺同一條線
- **只有 2 個以上月台、而且方向唔同時**先出「顯示」列；單月台站（城巴好多站名已經帶街道、只有一個月台）冇嘢可以分，唔會顯示
- 卡頭方向 = **你而家過濾緊嘅方向**，唔再顯示成個 group 嘅平均方向（兩個會打架）
- 每個段頭右邊有 `★` → **只收藏呢個方向**（P1 卡只列該方向路線，卡頭標方向）
- 右上大 `★` 照舊＝收藏成個站（全部方向）
- 判斷唔到方向嘅路線會歸入「未能判斷方向」段，唔會靜靜雞漏（罕有）

## 設計風格：預設 / Chase / Wise（v158／v159）

設定頁多咗「設計風格」：

- **預設**：本來嘅青色（`#0d97ab`）＋ 16px 圓角 ＋ 柔和多層陰影
- **Chase**：跟 [getdesign.md/chase](https://getdesign.md/chase/design-md)
  - Chase Blue `#0060f0`（press `#002f6c`、text `#0a4386`、tint `#e8f1ff`）
  - Open Sans（切到 Chase 先動態載入 Google Fonts，預設唔會多一個 request；離線會 fallback 系統字）
  - 滿版藍色頂欄（white header furniture）
  - 圓角上限 4–6px（唔用 pill）、卡片 1px hairline `#bcbcbc` ＋ 單層陰影
  - chip 用 hairline 而唔用淡色底；輸入框 underline-only
  - 深色模式用 Chase Navy（canvas `#06162b`、card `#0b2445`、band `#0b4fc4`）
- 開咗 Chase 會蓋過「強調色」（Chase 只認自己嗰隻藍）
- 實作：`prefs.skin`（`default|chase`）→ `document.documentElement.dataset.skin`，CSS 用 `html[data-skin="chase"]` 覆寫 tokens ＋ 元件

### Wise（v159，[getdesign.md/wise](https://getdesign.md/wise/design-md)）

- Wise Green `#9fe870` 做 CTA（文字用 ink `#0e0f0c`，唔用白字）；active `#cdffad`、tint `#e2f6d5`
- **Sage canvas `#e8ebe6`** + 白卡（靠表面對比做 elevation，**完全冇陰影**）
- **Inter**（Wise Sans 替代）400／600／900，標題 weight 900
- **24px pill**：按鈕、卡片；chips 用 pill；輸入框 12px
- 深色：canvas `#0e0f0c`、card `#191b16`

## 嶼巴（NLB）ETA（v169）
新大嶼山巴士併入同一套 `STOPS`／`ROUTES`（`co='N'`，藍色 badge），所以搜尋、附近、站頁、路線頁、收藏、方向分段全部自動支援。

- `scripts/fetch_nlb.py` → `data/nlb.json`（66 條路線／332 個站／34 KB，全部有座標）
- 每條 `routeId` 係**單一方向**（1 = 梅窩碼頭→大澳、2 = 大澳→梅窩碼頭），所以 `b` 固定 `'O'`
- ETA 一定要逐個站問（`stop.php?action=estimatedArrivals&routeId=&stopId=&language=tc`），冇「整條線」版本；路線頁限 24 個站、同時 6 條請求
- 站 ID 部分跨線共用、部分按方向分開（大澳 = 55 同 221），所以靠 `buildGroups()` 用「同名 + 150 米」合併成一個站卡

## 班次資料擴充到全部模式（v169）
`data/schedules.json` 由 1,011 條（九巴／城巴）擴到 **1,136 條**：加 NLB 33、渡輪 42、電車 6、山頂纜車 1、港珠澳金巴 6、愉景灣 8、珀麗灣 6、輕鐵接駁 22。

同時修正一個影響**所有**路線嘅舊 bug：同一個路線號有幾個 GTFS `route_id`（走線）時，舊版只用「trip 最多」嗰條，服務時間會被切碎 ——
- NLB 1：只剩 17:30–25:10（實際 05:00–25:10）
- 城巴 930：只剩 11:10 起（實際 05:55 起）
- 城巴 4：只剩 10:35 起（實際 05:30 起）

現在改為合併同一路線號嘅全部走線（時間去重），並固定 JSON key 次序，令兩次 build byte-identical（方便 diff）。

## 搜尋支援正則式（v168）
三個搜尋欄（P2 `#q`、P5 目的地 `#dq`、P8 食肆 `#fq`）預設仍然係普通包含搜尋；用 **`/…/` 包住**就當正則，可以帶 flags（`i`、`u` 等；`g`／`y` 會自動剝走，因為 `test()` 記 `lastIndex` 會時中時唔中）。

- `lib/regexq.js`（UMD）：`parse(term)` → `{isRe, re, error}`、`split(str)`（`/…/` 內嘅空白唔切）、`test(q, s)`、`score(q, routeNumber)`（0 全中／1 開頭／2 中間）、`errorOf(q)`
- P2：路線號用 `Rxq.score`；站名用 `Rxq.test`（中文名同英文名都試）；兩地搜尋每個詞各自判斷 —— 文字詞照舊行地名層（`Place.resolve`），正則詞就直接喺站名試（唔做方圓展開）
- P5 目的地：正則**只搜本地站名**（Photon 地址 geocoder 唔識正則），最多列 10 個站
- P8 食肆：正則過濾 `name／en／addr` 再交 `Food.rank`
- 寫錯正則 → 即刻出「正則式有錯」＋例子，唔會靜靜哋冇結果
- 防呆：pattern 最長 200 字、空 pattern 拒絕、`new RegExp` 包 try/catch（唔會炸 app）
- 測試：`tests/regexq.test.mjs`（9 個）

## 設定頁整理（v167）
- **移除「強調色」**：`html[data-theme=…]` 同 `html[data-skin=…]` 同特異度，skin 喺 CSS 後面 → skill 一揀就蓋過強調色，個掣等於冇用。已刪 UI、`prefs.theme`、`dataset.theme` 同 5 個顏色 block（連 dark 版）。要換色改 `--accent*` 或加 skin。
- **兩個步行上限加「預設」掣**（1000／1000），跟轉車站半徑、地名半徑同一做法。
- **移除「目的地」設定行**：caption 睇唔明，而且路線規劃頁本身可以設定／清除（`dest` 狀態保留，只係唔再喺設定頁顯示）。

## 路線規劃顯示「目前定位」（v166）
起點卡同旅程卡第一行由「起點：我而家位置（GPS）」改成**目前定位：近 <最接近站名>（<距離>）**，第二行加：區名 · 座標 · ±準確度 · 幾時定位 · 「喺地圖睇」（Google Maps universal link，唔需要 key）。
- 站名：用本地 `GROUPS`（巴士＋小巴），離線都用得；香港嘅站名本身就係街道／樓宇名，比純街道級 geocode 更準
- 區名：`api.bigdatacloud.net/data/reverse-geocode-client`（免費、無 key、CORS `*`），每 ~110 米一格快取 30 日（`buseta.rgeo.v2`）。**官方 Nominatim 唔發 CORS header，瀏覽器用唔到**
- 準確度：`getPosition()` 而家會傳 `p.coords.accuracy`，`setGeo`／`saveGeo`／`readGeo` 一路帶住
- 排版：`.geoline` 用 inline-flex + `white-space:nowrap` 逐段換行，避免「喺地圖睇」被逐字斷開（320px 實測）

## 改名「出行通HK」（v165）
`index.html`（`<title>`、`apple-mobile-web-app-title`、`.wordmark`）、`manifest.webmanifest`（`name`／`short_name`）全部由「巴士到 by BM」改成「出行通HK by BM」。320px 窄機冇溢出（`by BM` 由 CSS 收埋）。

## 兩個 v164 帶落嘅 bug（v165 修好）
**1. 小巴路線收藏重開就消失**
`readSaved()` 原本用 `GROUP_BY_KEY.has(x.k)` 過濾，但小巴係首屏之後**背景**併入，開機嗰刻 `GROUP_BY_KEY` 未有 `G` 站 → 收藏被當成失效丟棄；之後任何一次 `writeSaved()`（例如再加一個收藏）就永久寫走。
修法：`readSaved()` **唔再按 key 存在與否丟棄**（只驗結構），畫嘅時候先跳過未識別嘅；`loadGmb()` 成功併入之後補 `rk` 再 prune 真正失效嘅收藏，然後 `route()` 重畫。

**2. 路線規劃直達全部變 0**
`planJourneys()` 取「最近 12 個站」做上／落車候選，小巴 4,726 個站好密，12 個位全部被小巴站霸佔 → `board`／`alight` 只有小巴站，而 planner 又唔用小巴 → 直達 0 條。v163 對照：5／1／0／2 條；加咗小巴後變 0／0／0／0。
修法：候選站 `GROUPS.filter(g => g.lat && g.co !== 'G')`（同 planner 嘅 `usable` 用同一把尺）。修好後 `#/selftest` 回到 **4/4**、直達 5／1／0／2。

## 綠色專線小巴（GMB ETA）

TD 嘅專線小巴實時到站 API（`https://data.etagmb.gov.hk`），同巴士共用一套 UI。

**資料**：`scripts/fetch_gmb.py` → `data/gmb.json`（手動 refresh）
- `/route/{HKI|KLN|NT}` 取路線號 → `/route/{reg}/{code}` 取 `route_id`、方向、班次表（headway）
- `/route-stop/{route_id}/{route_seq}` 取站序同站名；`/stop/{stop_id}` 取 WGS84 座標
- 輸出 `{v, stops:[[id,name,en,lat,lon]], routes:[{k,id,s,r,reg,o,d,hw,p}]}`

**App 併入方式**：`loadGmb()` 喺**首屏畫完之後**背景載入 → 併入同一套 `STOPS`／`ROUTES`（`co='G'`）→ `buildGroups()` 重建 → 重畫。所以附近、搜尋、站頁、方向分段、收藏、兩地搜尋全部自動支援。
- 小巴 badge 綠色（`.co.gmb` / `.badge.gmb`）
- 路線號搜尋每個公司上限 20 條，小巴再收窄到 10（`Search.rank({capByCo:{G:10}})`），唔會淹沒巴士
- 班次：`gmbLine()` 讀 headway 表 →「約 X 分鐘一班」／服務時段
- ETA：站頁用 `/eta/stop/{stop_id}`（一次拎晒該站所有小巴線）；路線頁用 `/eta/route-stop/{rid}/{seq}/{stop_seq}`（API 冇「整條線」版本，會回 500）

**注意**
- 呢個 API 有 WAF：短時間大量請求會全站 403（HTML 錯誤頁）幾分鐘至幾十分鐘。腳本已加全域節流（0.35s／請求）、每回應 cache（`~/.cache/gmb_raw`）、403 退避重試；重跑先用 cache。
- urllib 會被 TLS 指紋擋（403），腳本改用 `curl`。
- v1 **唔加入「路線規劃／轉車」**（`usable` 過濾咗 `co==='G'`），避免 1,000+ 變體拖慢配對。

## 地名搜尋層（v162）

**問題**：站名 ≠ 地名。`屯門公路轉車站 尖沙咀` 搵唔到 260X（佢屯門→紅磡方向嘅尖沙咀落車站叫「廣東道,新港中心」）；`長沙灣 樂富` 搵唔到 2B／2F（佢哋停「橫頭磡邨」）。

**做法**
- `scripts/build_places.py` → `data/places.json`（87 個地名，7.4 KB）：中心點＝站名含該詞嘅站平均；另存 `geo` 旗標、別名關鍵字（尖沙咀→尖東、樂富→橫頭磡…）、直名站數 `s`、範圍內站數 `in`
- `p90 > 1500m` 嘅大區（屯門、大埔、沙田等 16 個）設 `geo:false`，只用站名＋別名，唔做距離擴展
- `lib/place.js`：`build / lookup / resolve / label`，`resolve()` 回傳 `{ strict, geo, set }`
- 兩地搜尋 `routesTouching(sets, strictSets)`：`set = strict ∪ geo`；**站名直接命中排先**（`loose` 計數），之後才比車站序／距離
- UI：結果頂 `.placerow`「尖沙咀：連方圓 450 米內 106 個站」＋「只搜站名」toggle（`prefs.placeOn`）；兩個詞重疊 ≥60% 出「係同一個地方」提示
- 設定頁「地名搜尋半徑」（`prefs.placeM`，預設 **450**，200–1500，附「預設」掣）

**實測**：`屯門公路轉車站 尖沙咀` → 260X（上車 #11 → 落車 廣東道,新港中心 #16）；`長沙灣 樂富` → 2F／2B／A23（落車 嘉強苑）；`node --test` 57 pass。

## P8 分頁改 rubber segment（v160）

參考 [React Bits · Rubber Segment](https://reactbits.dev/micro/rubber-segment)，純 CSS/JS 重寫（app 無 React／無 build step）：

- 白 thumb 喺 track 上滑動；轉分頁時先**拉長**覆蓋「起點 → 終點」兩個 tab（42% 時間），再用 `easeOutBack` **彈返**目標（有 overshoot，約 265 呢個位掠過再落 254）
- 分頁文字：20px（原本 13.5px 的 1.5 倍）、**置中**（`text-align:center` + `justify-content:center`），track padding 11px；320px 寬仍唔會斷行
- 幾何用 `getBoundingClientRect()` 相對 track 量，`:root` token `--seg-bg / --seg-thumb / --seg-radius` 跟 skin 變（default 12px、Chase 6px、Wise 999px pill）
- **先寫死最終位置**再播動畫；動畫用**幀數計**（唔靠 `performance.now()`／rAF），另加 900ms 保險 → 被 throttle／凍結都唔會卡喺半途
- `prefers-reduced-motion: reduce` → 直接跳位，唔播
- 實測（390px）：`17/304 → 17/354（最長）→ 131/242 → 248/125 → 265/108（overshoot）→ 254/119` 對齊目標

## P8 附近：三大類改成分頁（v157）

- `洗手間｜食肆｜泊車` 由三個大方塊掣 → **tab bar**（底線指示，active 用 `--accent-ink` 2px underline）
- 分頁內嘅子分類（泊車車種 `私家車／電單車／輕型貨車`）搬入**該分頁嘅卡片裏面**（`.subtabs`，pill 樣）
- `.seg / .segbtn` 已移除，改用 `.tabs/.tab` + `.subtabs/.subtab`

## 所有站都標方向（v156）

- 唔再理有冇同名站：**每個站行都顯示方向**（`海栢花園 [南行]`、`尖沙咀警署, 彌敦道 [北行]`）
- 標籤計法：**各月台方向嘅眾數**（唔用路線平均方位）——合併兩邊月台嘅站平均會變「中間方向」（南＋東→東南），同段頭唔一致
- 月台一半一半（打和）或者完全計唔到 → 唔標（寧願唔講）
- P3 卡頭：冇過濾時顯示本站方向，過濾時顯示過濾嘅方向

## 單月台同名站都標方向（v155）

- 之前只喺「同一個名有 2+ 個站」時標。而家連**單月台 + 個名喺全港（跨公司）有重複**都標
- 例：`沙田第一城`（九巴／城巴各一個）→ `東北行` / `西行` / `東行`；`將軍澳站` → `西北行` / `東行`
- 覆蓋：363 個單月台同名站 → 357 個有標籤（98%）；個名獨一無二就唔標（例如 `海栢花園`、`尖沙咀警署, 彌敦道`）

## 同名站分辨：方向標籤（v146）

唔同位置但同一個名嘅站（相隔 >150 m，唔會合併）以前只靠站名分唔清。而家會標 `北行／東南行…`：

```
九巴  花墟公園 [東行]     1A · 6E · 6P · 6D · 20A +8      320 米
九巴  花墟公園 [南行]     42 · 46 · 81C                   410 米
```

- 計算方法：每條經呢個站嘅路線，由本站去**下一站**嘅方位角，做圓平均 → 8 方位
- **信心規則**：先睇圓平均集中度 r；r < 0.55（大型轉車站幾十條線四散）就改用「眾數 45° 格」，要該方位 ≥50% 路線先算
- 同一個名嘅每個 cluster 都要有方向**而且彼此唔同**，先會標；否則唔顯示（191 組同名站入面 154 組有標籤，81%）
- 兩個站同方向＝唔係同一條馬路兩邊（只係同名唔同位置），唔標方向，靠距離／站 ID 分辨
- 位置：**P2 路線行「上車」站**（v148，最直接就係喺你要上車嗰度睇到）、P2 車站行、P2 兩地搜尋、最近嘅站、P3 站名
- 唔會標總站（路線四散）→ 寧願唔講，好過講錯

## 車站頁（P3）的站 ID（v145）

站名下面（英文名隔籬）有一行 `站 ID 100FBBA946264714`：

- 顯示嘅係營運商官方 stop id（九巴 16 位 hex、城巴 6 位數字），方便對官方 API／報問題
- **撳一下即複製**（會閃「已複製」，1.2 秒復原）
- 一個「站」可能合併幾個月台（例如屯門公路轉車站 12 個），預設只顯示第一個 + `＋N 個`，撳開睇全部
- 冇 id 就唔顯示（唔會出空框）

## 路線 row 的上車站（v143，Template B）

路線結果行的排版固定為三層：**路線→方向**、**tag＋班次**、**上車站**（最底一行，用分隔線隔開）。

```
九巴  260X　紅磡站 → 屯門(寶田邨)
     特別班次
     星期六 05:10–00:40 · 約 7 分鐘
     ────────────────────────
     上車   柯士甸道              151 米 · 3 分鐘
```

- 上車站＝離你最近的站（打地名時＝命中嗰個站），標籤固定寫「上車」，唔再只寫「近」
- 右邊數字右對齊（tabular）：`距離 · 步行分鐘`；步行分鐘 = 直線距離 × 1.25（繞路）÷ `prefs.walkSpeed`（預設 1.0 m/s，設定頁可改）；超過 1.5 公里唔出分鐘
- 窄機（≤380px）只出「N 分鐘」，慳位畀站名；站名可以換行，唔會 ellipsis 截斷
- 兩地搜尋用同一個 block：`上車 … 距離 · 分鐘` / `落車 … #站序`

## 撳搜尋結果會去邊

- **路線結果**：去「你最近嗰個站」嘅站頁（唔係成條線嘅站序），該路線一行會 highlight 並捲到中間，即刻睇到距離同班次
- **車站結果**：去該站頁
- 更新掣（⟳）喺搜尋頁會**重新讀一次位置**先至重繪，所以距離會更新

## 兩地搜尋

搜尋框打兩個地名（空格、逗號、全角逗號、頓號分隔，例如「屯門 美孚」）會列出**同時途經兩地**嘅路線，
而家同單字詞搜尋用**同一個 row**（v141／v142）：公司 chip、路線號、起→終、tag（循環線／特別班次／通宵線）、班次行、`★` 收藏路線；
共同資料下面用一條分隔線隔開，逐行顯示**上車／（途經）／落車**站（`#13` = 第 13 站，距離只出上車站）：

```
上車　屯門公路轉車站 #13 · 23.2 公里
落車　美孚轉車站 #24
```

- 多個關鍵字命中同一個站會**合併成一行**（打「k11 musea」唔會出兩次），角色由輸入次序決定（第一個＝上車、最後一個＝落車）
- 只列出站序**跟輸入次序**（非遞減）嘅方向；反方向配對＝搭唔到，直接過濾（循環線例外）
- 站名長都唔會截斷：呢兩行可以自由換行，唔會再出現 ellipsis

- 段落同單字詞搜尋一致：**路線**＋**車站**（兩個地名各自命中嘅站，按距離排，最多 12）
- 排序：行車方向同你輸入次序一致優先 → 上車站距離 → 路線號；同線同方向去重，最多 40 條（標題顯示總數）
- 撳入去路線頁時會 highlight 第一個地名嗰個站；`★` 同單字詞搜尋共用同一個 `lib/route` row renderer（`routeRowHtml()`）

## 去邊度（地址 → 落車站 → 步行）

### 轉車次數（轉兩次車暫時停用）

分三節顯示，按實際 ETA 總時間由短至長排：

- **一程車** — 直達
- **轉一次車** — 兩條線，一個轉車站
- **轉兩次車** — 暫時停用（`ALLOW_TRIPLE = false`）；準確度未夠，等 Bn 再開（例：馬鞍山市中心 → 掃管笏 = 40X → 城門隧道轉車站 → 263 → 屯門公路轉車站 → 252）

轉兩次車嘅候選按「實際時間估算」排序（步行 + 車程 + 每次轉車 8 分鐘罰分），
並優先普通路線（唔用 263C／252S 等特別班次變體）；總站數上限 70、每次轉車步行上限 500 米。
每逢到轉車站時已經冇已知 ETA，會用觀察到嘅班距推下一班，並標明「（按班距估）」。


搜尋頁「地址」掣（或設定 → 目的地）→ 輸入地址：

- 地址搜尋：Photon（komoot/OSM），CORS 開放、免 key、支援中文
- **本地站名優先**：打嘅字如果對得上 app 自己嘅站名（例如「樂富」「橫頭磡」「荃灣」），即刻用「最多站嗰一帶」做中心點出結果，唔等 Photon；Photon 返嚟先補街名／門牌結果
- Photon 連唔到（timeout 4 秒、429）**唔會**再變「搵地址失敗」：有本地站名結果就照出，下面加一句提示 +「再試」；連本地都對唔上才出錯誤畫面
- 每次輸入有次序保護：慢咗返嚟嘅舊 request 唔會蓋走新結果（之前打「樂富」會突然變「搵唔到」就係呢個 race）
- 揀中之後，以**目的地為中心**列出最近 6 個站，逐個用 OSRM 步行路由計**真實步行距離／時間**（唔係直線）
- 每行有「路線」掣，直接開 Google Maps 步行路線（`dir/?api=1&travelmode=walking`）
- 落車站建議只喺 **P5 去邊度**（旅程卡）；P4 路線頁唔會再出建議卡，避免重複

公共伺服器（Photon、OSRM）係 fair-use，逐次查詢冇問題，唔好做批量。

## 版本號同步

每次改版跑 `python3 scripts/bump_version.py 64`（換數字），佢會一次過更新：
`app.js` 嘅 BUILD、`index.html` 嘅 `app-build` meta、`app.css?v=` / `app.js?v=` / `lib/fare.js?v=` 快取參數、`sw.js` 嘅 cache 名。
咁 GitHub Pages 嘅 10 分鐘 HTTP 快取同舊 SW 都唔會留住舊檔。

（手改都得，但四處要一致。）

## 版本號同步（舊筆記）

`app.js` 嘅 `const BUILD` 同 `index.html` 嘅 `<meta name="app-build">` 要一齊改。

- 頂部 `v##` 由 JS 寫入；未載入到就唔顯示（唔會再出 `v??`）
- 如果快取嘅 shell 同 app.js 版本唔同，會自動清 cache 同 reload 一次（`buseta.healed` 防無限循環）

## 頁面編號

頂部右邊有個細細嘅編號牌，話俾你知而家邊一頁（方便同 Hermes 講「P5 有問題」）：

- **P1** 我嘅站（首頁／收藏）
- **P2** 搜尋
- **P3** 車站頁
- **P4** 路線頁（站序）
- **P5** 去邊度（地址 → 落車站）
- **P6** 設定
- **P7** 路線自測
- **P8** 附近（洗手間／食肆／泊車／加油站）

設定頁底部有同樣嘅對照表。

## 附近（P8）

底部第 4 個 tab「附近」，頂部四個分頁：**洗手間 ｜ 食肆 ｜ 泊車 ｜ 加油站**。

### 洗手間

食環署（FEHD）公廁 + 港鐵站內洗手間，按步行距離排序（2 km 內最多 40 個；少於 5 個就 fallback 顯示最近 10 個），每行有 Google Maps 步行「路線」掣。資料係**手動更新嘅快照**：

```bash
python3 scripts/fetch_toilets.py   # 約 2 分鐘（第一次要逐站 Nominatim geocode）
```

FEHD 域名冇 CORS，所以一定要 build-time 轉做 `data/toilets.json`（~85 KB，已加入 `sw.js` precache 可離線）。Geocode 結果 cache 喺 `scripts/.cache/nominatim.json`，重跑唔會再打 Nominatim；發現某站座標錯就手改 cache 再重跑。

### 持牌食肆

食環署食肆牌照（普通食肆 / 小食食肆 / 水上食肆），按步行距離排序；輸入店名（中／英）或地址即全港搜尋。資料同樣係**手動更新嘅快照**：

```bash
python3 scripts/fetch_restaurants.py          # 用 cache（已下載過就唔再拉）
python3 scripts/fetch_restaurants.py --refresh # 重新由 CSDI 拉 20 MB GeoJSON
```

- 來源：CSDI（data.gov.hk 同一份 FEHD 牌照資料嘅空間版，帶座標），每次 query 都要 build-time 轉檔，因為要精簡 17,153 筆做 `data/restaurants.json`
- 檔案：~1.9 MB raw / 655 KB gzip；放喺 `sw.js` 獨立 `buseta-food-v1` cache（**版本升級唔會重新下載**，stale-while-revalidate 更新），第一次安裝時預先下載，所以離線都開得
- 欄位：`[店名, 地址, 類型代碼, lat, lon, tags, 英文名?]`；類型代碼 普／小／水，tags = 露天座位／卡拉OK／刺身／壽司等 FEHD INFO code
- 限制：呢個係**牌照名冊**，冇菜系、評分、營業時間；大型商場多間鋪可能共用同一座標點；簡體輸入未支援（資料只有繁中＋英文）
- 測試：`node --test tests/food.test.mjs`

### 泊車

運輸署／數字政策辦公室的停車場資料：位置、限高、收費文字、設施（EV 充電、傷健位、上落貨…）係**手動快照**；**實時空位**每次開頁／每分鐘向 `api.data.gov.hk/v1/carpark-info-vacancy?data=vacancy` 拿（CORS 開放，約 99 KB）。

```bash
python3 scripts/fetch_carparks.py     # 重新抓停車場基本資料
```

- 檔案：`data/carparks.json`（590 個場，115 KB raw / 26 KB gzip，已加入 `sw.js` precache）
- 三個車種 filter：私家車（577 個場有實時數據）、電單車（85）、輕型貨車；其餘車種太少唔顯示
- 空位徽章：`8 位`／`滿`／`有車位`／`關閉`／`未提供`；`title` 顯示「8 個空位 · 5 分鐘前更新」
- 每 60 秒只更新徽章，唔重繪列表（保留 scroll 位同已算好嘅步行距離）
- 離線：用 `localStorage`（`buseta.parkvac.v1`）最後一份空位，頁腳標明「連唔到更新，顯示上次結果」
- 限制：只覆蓋 TD／DPO 合作停車場（私人場唔包）；唔係每個場每個車種都有數據（營運商可回 `-1`）；**總車位數只有 25 個場有公佈**，所以徽章多數係「剩 X 位」而唔係「X／總數」
- 測試：`node --test tests/parking.test.mjs`

### 加油站

消費者委員會「油價資訊通」油站名冊：全港 178 個加油站（165 個有汽油、166 個有柴油、64 個有石油氣 —— 其中 12 個係專用石油氣站），每個都有繁中地址、座標、電話、營業時間、公司、油種。資料係**手動更新嘅快照**：

```bash
python3 scripts/fetch_fuel.py           # 用 cache
python3 scripts/fetch_fuel.py --refresh # 重新由消委會 API 拉
python3 scripts/fetch_fuel.py --check   # 順便印出交叉核對數字（唯讀）
```

- 來源：`https://oil-price.consumer.org.hk/tc/api/station/station-info`（197 KB JSON，免 key、CORS 開放，但 app 用快照）
- 檔案：`data/fuel.json`（178 行，~21 KB raw / 6.5 KB gzip，已加入 `sw.js` precache）；欄位 `[站名, 地址, lat, lon, 公司, 油種, 營業時間, 電話]`，油種 `g`=汽油 `d`=柴油 `l`=石油氣
- 交叉核對（`--check`）：hongkongdir.hk 黃頁「油站」186 條目錄 = 舊資料（144 個電話對得上，其餘係換咗營運商／已結業／3 條易高共用同一個電話）；機電署石油氣加氣站 CSV 66 行有 61 行喺 150 米內對得上我哋 64 個 LPG 站（其餘係同一站座標差異）。消防處「持牌加油站」空間數據（原定 2026-12 推出）未見上架，所以以消委會名冊為主
- UI：油種 filter（全部／汽油／柴油／石油氣，同泊車車種一樣放喺卡片裏面）；3 公里內最多 20 個，少過 3 個就 fallback 最近 10 個；每行有公司 chip、油種 tag、營業時間 tag、地址、直線距離，同 Google Maps「駕車」掣；唔計步行時間（揸車去嘅）
- 限制：快照唔含油價（油價常變，另見消委會「油價資訊通」）；「專用石油氣站」只賣石油氣；部分站冇營業時間（97 個）
- 測試：`node --test tests/fuel.test.mjs`

### 九天天氣預報（P9）

頂部天氣 chip（例如 `☂ 沙田 21°C 大雨 ›`）就係入口，撳一下入 `#/weather`。九日逐日顯示：今天／明天／星期X、日期、圖示、天氣描述、溫度（最低–最高）、濕度、顯著降雨概率（只有中／中高／高才出 chip）。

- 資料：香港天文台開放數據 `dataType=fnd&lang=tc`（CORS 開放，約 4 KB，每次開頁抓一次，記憶體 cache 30 分鐘）
- 離線：最後一份存 `localStorage['buseta.fnd.v1']`，頁面標明「連唔到，顯示 HH:MM 嘅資料」
- 頁內 `更新` 掣會強制重抓；長按每日可睇風勢（`title`）
- 程式碼：`lib/weather.js`（parse／圖示表／`今天·明天` 判斷／溫度濕度格式化，UMD + `node --test tests/weather.test.mjs`），`app.js` 的 `loadFnd()` / `renderWeather()`

### 路線班次（P2 搜尋結果）

搜尋路線號之後，每行會多一行班次：`平日 05:30–00:18 · 約 8 分鐘`（按今日星期幾揀平日／星期六／星期日；長按見到全日範圍，例如 `4–12 分鐘`）。行內亦會標 `循環線`／`特別班次`，右邊 `★` 可以收藏成條路線。

```bash
python3 scripts/fetch_schedules.py            # 用 cache
python3 scripts/fetch_schedules.py --refresh  # 重新由 TD 拉 GTFS（含 51 MB stop_times）
```

- 來源：TD「公共交通服務班次資料」GTFS（`static.data.gov.hk/td/pt-headway-tc/`，**冇 CORS** → build-time snapshot）
- 算法：有 `frequencies.txt` 嘅 trip 按窗格展開班次；純時間表 trip 用 `stop_times.txt` 第一個站嘅開出時間。日別由 `calendar.txt` 決定（TD 會將星期一至四、星期五拆做唔同 service_id，所以用「任何一日」而唔係「全部星期一二三四五」）
- 檔案：`data/schedules.json`（1,047 條路線，102 KB raw / 22 KB gzip，已加入 precache）；覆蓋我哋 1,171 條路線 key 嘅 **1,039 條（89%）**
- 班次 = 相鄰開出時間差距的中位數（3–60 分鐘之間；3 分鐘以下視為兩個 trip pattern 重疊嘅假象，>60 分鐘視為休息）
- 限制：呢個係**官方編定時間表**，唔係實時；脫班／加班唔會反映。約 11% 路線（46R、887、R42、PB5 等特別／馬場線）冇班次資料，行內就唔顯示
- 收藏路線存喺 `buseta.saved.v2` 嘅 `{t:'route', k:'K:87D:O:1'}`，喺「我嘅班次」最上面「收藏路線」卡顯示班次＋最近站
- 測試：`node --test tests/schedule.test.mjs`

## 測試模式：模擬位置

喺「去邊度」地址欄打 `[地點] 目的地`，例如 `[荔景] 掃管笏`：

- 方括號內嘅地名會 geocode 做**模擬起點**，該次同之後嘅旅程規劃都用佢，唔用你手機 GPS
- 頂部會出「模擬位置（測試模式）」卡，`清除` 就回復用真實定位
- 只影響「去邊度」嘅旅程規劃；「附近」同「我嘅班次」照用真實位置
- 存喺 `buseta.origin.v1`，重開 app 仍然生效（方便連續測試）

## 車費

- 路線頁（P4）每個站右邊顯示「喺呢個站上車」嘅**分段車費**，頁頭有「全程 $X」
- 旅程卡（P5）右上角有 **合計車費**（第一程上車價 + 轉車後上車價）
- 資料來源：九巴官網 `getstops` API（CORS 開放），按路線＋方向快取 7 日
- **只有九巴有**；城巴冇公開車費介面，暫時唔顯示（唔會顯示 $0 誤導）
- 只計成人八達通上車票價：優惠、轉乘折扣、長者／小童票價唔計
- 設定 → **顯示車費** 可以整個關掉（唔會發任何 request）
- 轉車方案如果有城巴段（冇車費資料），合計會寫成 `$X+`，表示未包全部路段
- ⚠️ 車費 API 係九巴**官網內部**端點，唔係 data.gov.hk 官方 feed；有一日唔work就會靜靜咁唔顯示（唔會顯示錯價）
- 單元測試：`node --test tests/fare.test.mjs`（目前 6 個測試）

## 全程時間排序

每程車分兩行顯示：**上車**（行幾遠／下班幾分鐘）同**落車**（車程／落車後行幾遠），最後一行係「全程約 N 分鐘」。

- 第二程嘅等車時間係**由你到達轉車站嗰刻起計**（唔係由而家計）；ETA 唔夠遠就用班距估算並標明「按班距估」
- 全程 ＝ 行去上車站 + 等車（實時 ETA）+ 車程（估算每站 1.5 分）+ 轉車站步行 + 第二程等車＋車程 + 落車後步行（每分鐘 72 米）
- 方案**按全程時間排序**，唔係單靠步行距離；「而家冇班次」嘅方案另列並註明未計班次
- 等車時間來自實時 ETA；查唔到就當 5 分鐘並標「班次未確認」

## 而家開唔開

旅程會逐段查實時 ETA：

- 上車（轉車就加埋第二程上車）嗰條線**而家冇 ETA**（例如 252S 只開平日兩班）→ 該方案會移去「而家冇班次（時段限定，唔好用）」並標紅 `而家冇班次`
- 仲有服務嘅排前面
- 查唔到（網絡問題）就當可用，唔會亂隱藏

## 地圖

站名右邊有「地圖」掣（細地圖釘圖示），開 Google Maps universal link
（`google.com/maps/search/?api=1&query=<lat>,<lng>`，取同一站組各月台嘅中心點），
手機上會直接開 Google Maps app。

## 更新路線資料

```bash
python3 build_data.py     # 約 2 分鐘，重新寫 data/index.json
```

巴士路線改動唔頻密，一年跑幾次就夠。

## 未包括

- 綠色小巴（data.etagmb.gov.hk 冇 `Access-Control-Allow-Origin`，瀏覽器直接打唔到）
- 港鐵、輕鐵、渡輪
- 九巴 MTR 轉乘／票價

要加小巴就要一個自家 proxy（例如 Cloudflare Worker）幫手加 CORS header。

## 部署

任何靜態 HTTPS host 都可以（GitHub Pages / Cloudflare Pages / Netlify / Vercel）。
`sw.js` 對同源檔案採網絡優先，所以重新部署後用戶即刻拿到新版，唔會卡住舊 cache。
