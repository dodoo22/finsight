# 資料來源研究與模擬資料說明

研究日期：2026-12-07。狀態說明：**已實測**＝實際呼叫或檢查過端點；**依文件**＝只看了官方文件或資料集頁面，未實際呼叫；**未整合**＝尚未接入系統。

本系統不假設任何 API 欄位：以下內容只記錄已確認的部分，其餘標示為待確認。

## 候選來源

### 臺灣證券交易所 OpenAPI — 已實測

- 位址：`https://openapi.twse.com.tw/v1`（Swagger：`/v1/swagger.json`）
- 內容：上市公司基本資料（`t187ap03_L`）；綜合損益表 `t187ap06_L_*`、資產負債表 `t187ap07_L_*`，依產業別分表（一般業 ci、金融業 basi、金控 fh、保險 ins、證券期貨 bd、異業 mim）；個股本益比／殖利率／股價淨值比 `BWIBBU_ALL`。
- **限制（已實測）**：財報端點沒有查詢參數，只回傳**最新一季**（實測時為民國 115 年第 3 季）；季報為**年初至今累計數**；金額單位千元；年度欄位為民國年。**沒有現金流量表端點，也沒有歷史財報。**
- 授權：政府資料開放授權條款－第 1 版，免費。

### 證券櫃檯買賣中心 OpenAPI — 已檢查 Swagger

- 位址：`https://www.tpex.org.tw/openapi`
- 內容：上櫃公司損益表／資產負債表（`mopsfin_t187ap06_O_*`、`mopsfin_t187ap07_O_*`）、本益比分析（`tpex_mainboard_peratio_analysis`）、基本資料（`mopsfin_t187ap03_O`）。`mopsfin_t187ap08_O` 的內容待確認。
- 限制：與 TWSE 相同，只有最新一期。
- 授權：政府資料開放授權條款－第 1 版。

### 公開資訊觀測站（MOPS）— 未整合

- 有完整歷史財報（含現金流量表），但沒有官方 API，只能以表單查詢；頻繁請求可能被封鎖。不建議作為自動化的主要來源。

### FinMind — 已整合（真實資料）

- `https://api.finmindtrade.com/api/v4/data`。不帶 token 也可呼叫（每小時額度較低）；設定 `FINMIND_TOKEN` 後以 `Authorization: Bearer` 送出。有每小時請求上限，連續 4xx 錯誤會暫時封鎖 IP。使用條款請以官網為準。
- 2026-12-07 以 2330 實測確認：

| 資料集 | 格式 | 確認事項 |
|---|---|---|
| `TaiwanStockFinancialStatements` | 長表（date, type, value, origin_name），單位元 | **單季**數值（2025-03-31 營收 8,393 億＝第一季營收） |
| `TaiwanStockBalanceSheet` | 同上，另有 `*_per` 共同比列（忽略） | 時點數值 |
| `TaiwanStockCashFlowsStatement` | 同上 | **年初至今累計**（營業現金流 6,256 → 11,226 → 15,495 → 22,750 億）；購置不動產廠房設備為負值 |
| `TaiwanStockPrice` | 每日 OHLC | 取期末日（含）之前最後一個收盤價 |
| `TaiwanStockDividend` | 每次分配一列 | `year` 為盈餘所屬期間（民國，「114年第1季」或「113年」） |
| `TaiwanStockInfo` | 代號、名稱、產業、twse/tpex/emerging | 同一檔可有多個產業列（例如「半導體業」與「電子工業」），取較具體者 |

- 與 TSMC 公開數字比對：FY2024 營收 2 兆 8,943 億、歸屬母公司淨利 1 兆 1,733 億、營業現金流 1 兆 8,262 億、FY2023 現金股利 13 元，皆一致。

#### 欄位對應與轉換（`backend/app/data/finmind.py`）

| 系統欄位 | FinMind type | 備註 |
|---|---|---|
| 營業收入、營業成本、營業毛利、營業利益、營業外收支、稅前淨利、所得稅 | Revenue、CostOfGoodsSold、GrossProfit、OperatingIncome、TotalNonoperatingIncomeAndExpense、PreTaxIncome、TAX | 元 → 千元 |
| 稅後淨利 | EquityAttributableToOwnersOfParent（無則 IncomeAfterTaxes） | 歸屬母公司，與 EPS 同基礎 |
| 股東權益 | EquityAttributableToOwnersOfParent（無則 Equity） | 歸屬母公司 |
| 總資產、總負債、流動資產、流動負債、現金、存貨 | TotalAssets、Liabilities、CurrentAssets、CurrentLiabilities、CashAndCashEquivalents、Inventories | |
| 應收帳款 | AccountsReceivableNet + 關係人 + NotesReceivableNet | 有列示者加總 |
| 應付帳款 | AccountsPayable + AccountsPayableToRelatedParties | 有列示者加總，都未列示為缺值；FinMind 沒有應付票據科目，因此與應收帳款（含應收票據）口徑不完全對稱 |
| 不動產、廠房及設備淨額 | PropertyPlantAndEquipment | 未列示為缺值 |
| 有息負債 | 短期借款、應付短期票券、應付公司債、長期借款、一年內到期長期負債 | 有列示者加總；**都未列示視為 0** |
| 流通在外股數 | OrdinaryShare ÷ 面額 10 元 | 名稱帶「*」者（面額非 10 元，例如國巨*）改以 歸屬母公司淨利 ÷ EPS 估算 |
| 營業／投資／籌資現金流 | CashFlowsFromOperatingActivities、CashProvidedByInvestingActivities、CashFlowsProvidedFromFinancingActivities | 累計 → 單季：本季累計 − 上季累計；缺上季則該季為缺值 |
| 資本支出 | −PropertyAndPlantAndEquipment | 轉為正數 |
| 利息費用 | 現金流量表 InterestExpense（加回項） | FinMind 損益表無單獨利息費用列 |
| 期末收盤價 | TaiwanStockPrice | |
| 每股現金股利（年度） | 盈餘所屬年度的 CashEarningsDistribution + CashStatutorySurplus 加總 | 有股利資料但當年無分配 → 0 |

- 年度資料：損益項目＝四季加總（缺任一季 → 缺值）；EPS＝四季 EPS 加總（與公告年度 EPS 可能差 0.01 元）；現金流＝第四季累計值；資產負債＝第四季；尚未有第四季的年度不建立年度資料。
- 匯入 2018 年起資料（FY2018 作為 FY2019 成長率的基期）。公告日 FinMind 未提供，留空。
- **金融業暫不支援**（財報格式不同，沒有營業毛利等科目），匯入時自動略過並記錄原因。

### 政府資料開放平臺（data.gov.tw）— 依文件

- 上市／上櫃財報資料集，實際內容就是上面的 TWSE／TPEx OpenAPI（最新一期），多數每 3 個月更新。

## 結論與 Phase 1 決策

- 官方免費 OpenAPI **只有最新一季、沒有現金流量表**，無法支撐「近 5 年趨勢」「現金流持續為正」等核心需求。
- 有歷史資料的來源（FinMind）需要 token 與額度管理，且欄位需實測確認。
- 因此 Phase 1 先以模擬資料完成規則引擎、評分、解釋與介面；之後已接上 **FinMind** 作為真實資料來源（見上）。

## 切換資料來源

- 系統一次只分析一種來源（`app_settings.dataset.source`）：模擬資料或 FinMind。兩者不會混在同一個產業中位數或排名裡。
- 切換：系統設定 → 分析資料來源；或 API `PUT /api/data/source`。
- 匯入：系統設定頁的「開始匯入」，或指令列：

```bash
cd backend
uv run python -m app.data.finmind                       # 預設 36 家（各產業至少 3 家）
uv run python -m app.data.finmind --codes 2330 2317     # 指定公司
uv run python -m app.data.finmind --activate            # 匯入後切換為 FinMind
```

- 下載的原始回應快取在 `backend/data/finmind_cache/`（不提交到 Git），重新匯入不會重複消耗額度；加 `--refresh` 重新下載。每次匯入寫入 `data_sync_logs`。

## 模擬資料

- 產生器：`backend/app/data/mock_generator.py`，固定亂數種子（`MOCK_SEED`，預設 20251231），每次產生結果相同。
- 63 家**虛構**企業，分屬 10 個產業；代號 `S0101`–`S1006`（以 S 開頭，不存在於證交所／櫃買中心）；名稱也是虛構的。
- 年度資料 FY2019–FY2025；季度資料 2024Q1–2026Q3（損益與現金流為單季數值）。
- 每家公司依「型態」產生（穩定成長、高成長、景氣循環、高槓桿 ROE、價值高股息、衰退、一次性業外收益、虧損、現金流吃緊、一般），讓篩選結果有差異。
- **刻意製造的資料缺漏**（用來驗證「資料不足 ≠ 表現不佳」）：
  - `S0203`、`S0702`：FY2022 現金流量表缺漏
  - `S0605`：只有 FY2022 之後的年度資料
  - `S0402`：利息費用缺漏
  - `S0903`：尚無 FY2025 年報
- 資料庫中每筆資料都帶 `is_simulated = true`、`data_source = "simulated"`；前端所有頁面顯示「模擬資料」標記，解釋追溯中的資料來源寫為「模擬資料（非真實財務數據）」。

## 模擬交易使用的資料

模擬交易（`/api/paper/*`）以最新一筆收盤價買進與賣出。持有中的部位與每次買進前，會先檢查該公司的股價／股利快取：超過 3 小時就向 FinMind 重抓（`app/api/companies.py` 的 `_refresh_market`）。抓取失敗、額度用完、或回傳筆數比快取少時，沿用原本的快取，不會覆蓋；介面一律顯示所用收盤價的日期。資料庫只存使用者的操作（公司、成交日、股數、選項、賣出日），損益每次重新計算。持有中部位的未實現損益 = 最新收盤市值 + 已領現金股利 − 買進成本（含買進手續費），不預扣賣出手續費與證交稅（模擬賣出時才扣；介面另列「若現在賣出」的淨損益）；已賣出部位的已實現損益則扣除全部交易成本。

以下為歷史損益的計算規則（模擬交易與 `GET /api/companies/{code}/pnl` 共用）：

`GET /api/companies/{code}/pnl` 讀取匯入時快取的 `TaiwanStockPrice`（每日收盤價）與 `TaiwanStockDividend`（除權息日、每股配發）。快取不存在時才向 FinMind 補抓一次。計算在 `app/backtest/pnl.py`：

- 以收盤價成交；非交易日順延（買進）或往前（賣出）。
- 手續費 0.1425%（最低 20 元）、證交稅 0.3%，無條件捨去；未計券商折讓。
- 現金股利：除息日落在 (買進日, 賣出日] 即計入；股票股利依面額 10 元換算配股（面額非 10 元的公司會加註提醒）。
- 股價為未還原收盤價；減資、現金增資、股利所得稅與二代健保不處理（單日漲跌超過 ±35% 且非除權日、或有現金增資紀錄時，結果會加註提醒）。
- 目前資料來源為模擬資料時回傳 409，不以假股價試算。

## 策略研究使用的資料

- 只讀本機快取（匯入時下載的 `TaiwanStockPrice`、`TaiwanStockDividend`），研究執行時不逐家向 FinMind 請求。
- 財報公告日：FinMind 沒有實際公告日，改用法定申報期限（Q1 5/15、Q2 8/14、Q3 11/14、年報 次年 3/31）作為「最早可取得日」，詳見 [RESEARCH_LAB.md](RESEARCH_LAB.md)。
- 現金股利只計入公告日（`AnnouncementDate`）不晚於選股日的紀錄。
- 大盤基準：`TaiwanStockTotalReturnIndex`（TAIEX 含息報酬指數），第一次使用時下載並快取；失敗後 10 分鐘內不再重試，期間結果會標示「無法取得」。
- 存活者偏誤：FinMind 的公司清單只有目前上市櫃的公司，已下市企業不在樣本中。
- 依產業匯入：`GET /api/data/finmind/catalog` 依 `TaiwanStockInfo` 分產業列出總數、已匯入數、已快取數；已快取的公司重新匯入不會再請求。

## 產業研究使用的資料

- 應付帳款、不動產廠房及設備淨額是 2026-12-13 新增的欄位。既有資料以 `python -m app.data.backfill_fields` 從本機 FinMind 快取重建：逐家重新解析，只有在既有欄位（營收、淨利、總資產等）與資料庫完全一致時才寫入新欄位；實際執行 2036 家、80,668 列更新、0 筆不一致，原有數值未改變。
- 研究產業分類：櫃買中心產業價值鏈資訊平台（https://ic.tpex.org.tw/introduce.php?ic=D000 ，2026-12-13 讀取）快照與 FinMind 官方產業別，見 [RESEARCH_LAB.md](RESEARCH_LAB.md) 第 9 節。
- 研發費用：FinMind 損益表只有營業費用合計，沒有研發費用科目，研發費用率標示「資料尚未支援」。

## 尚未處理

- 金融業（銀行、保險、證券、金控）財報。
- 實際公告日（目前以法定申報期限保守代替）。
- 已下市企業的財報與股價（存活者偏誤）；還原股價（減資、分割、現金增資）。
- 定期自動更新（目前為手動匯入）。
- 研發費用（需要 MOPS 財報附註或其他來源）。
- TWSE／TPEx OpenAPI 最新一季資料（可作為 FinMind 的交叉驗證）。
