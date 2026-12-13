# 研究腳本：產業研究逐家策略條件匯出

`export_exp26_conditions.py`：匯出產業研究實驗中，某個規則策略在研究母體每家企業、每個期間的逐條件判定結果。以下以實際匯出的實驗 #26（A–E 原始規則量化版，策略 8 v1）說明。

## 實驗 #26 逐家策略條件資料

實驗 #26「EXP02_三產業_統一選股比例比較」**沒有保存逐家、逐條件的判定結果**：實驗只保存每家企業的策略總分（`result.panel`）與條件的彙總統計（`result.periods[].industries[].conditions`）。匯出的條件結果是用本腳本**重新評估**的，輸入全部取自實驗 #26 保存的內容：

- 策略定義：`meta.strategies` 中 s8 的快照（與資料庫目前的策略 8 v1 定義逐字相同，SHA-256 前 12 碼 `3494dbf86416`）。
- 研究母體：`meta.classification.codes`（半導體製造 24、食品工業 37、IC 設計 88，共 149 家）。
- 選股日：`params.periods`（2023-07-01、2024-07-01、2025-07-01），以 `pit_dataset` 截斷為選股日當時已公告的財報。
- 評估函式：`app.lab.selection.score_strategy`，與研究引擎（`app/lab/industry.py`）相同。

重新評估的總分與實驗保存的分數 **447／447 筆一致**（容許 0.01，保存值為小數 2 位）；分類（full／partial）也全部一致。

腳本只讀取資料庫，沒有修改策略、公式、回測邏輯或歷史實驗。

## 重現方式

前提：本機資料庫（`backend/data/finsight.db`，或 `.env` 的 `DATABASE_URL` 指定的 SQLite）中有實驗 #26，且資料來源為 FinMind 真實資料（腳本會檢查）。在 `backend/` 目錄執行：

```bash
uv run python scripts/research/export_exp26_conditions.py            # 預設：實驗 26、項目 s8
uv run python scripts/research/export_exp26_conditions.py 26 s8 --out /path/to/dir
```

- 參數：`[實驗ID] [策略項目key] [--out 輸出目錄]`。實驗須為產業研究（`kind = industry`）；項目 key 為 `s<策略ID>`，須是該實驗的規則策略。腳本沒有寫死策略或產業，其他產業研究實驗也可用同一方式匯出。
- 預設輸出到專案根目錄的 `exports/exp{實驗ID}_conditions/`。`exports/` 已列入 `.gitignore`：匯出的資料留在本機，不提交到 GitHub；版本控制只保存腳本與本說明。
- 執行約 20 秒（三個選股日各截斷一次資料並評分）。結束時印出檢查摘要，完整結果寫在 `*_check_report.json`；`issues` 為空代表所有分數與分類都與實驗保存的一致。
- 重新評估使用目前資料庫中的財報；若之後重新匯入財報導致歷史資料變動，`score_match` 會出現 False 並列在 `issues`。

## 檔案

| 檔案 | 內容 |
|---|---|
| `exp26_s8_conditions_wide.csv` | 一列＝一家企業 × 一個期間（447 列；唯一鍵 `code`＋`research_industry`＋`period_start`） |
| `exp26_s8_conditions_long.csv` | 一列＝一家企業 × 一個期間 × 一項條件（447 × 14 = 6,258 列） |
| `exp26_s8_condition_list.csv` | 14 項條件的群組、名稱、類型、權重、缺值政策與說明 |
| `exp26_s8_check_report.json` | 筆數、唯一鍵、分數一致性、各條件狀態與缺值原因統計 |

CSV 為 UTF-8（含 BOM，Excel 可直接開啟）；`pandas.read_csv(..., encoding="utf-8-sig")`。

## 條件判定與計分（重要）

- 每項條件三種狀態：`pass`（通過）、`fail`（未通過）、`missing`（無法評估）。**`missing` 不是未通過**：不計分，也不計入分母。
- 本策略 14 項都是軟性條件、權重 1，計分方式 `binary`：通過 satisfaction = 1，未通過 = 0。
- `{條件}_points` ＝ 權重 × satisfaction；`missing` 時空白。
- 策略總分 ＝ 100 × Σ points ÷ Σ（可評估條件的權重）。可評估條件數為 0 時沒有分數（本實驗 9 筆）。
- `missing_code`：`not_reported`（該年度沒有財報資料）、`missing_input`（所需科目缺值）、`not_applicable`（不適用，例如沒有符合前提的年度；本實驗 2 筆）。

## 欄位（wide）

| 欄位 | 說明 |
|---|---|
| experiment_id | 實驗 ID（26） |
| code, company_name | 股票代號；公司名稱（取自目前的公司資料表，只作識別） |
| research_industry, research_industry_name | 研究產業代碼與名稱 |
| period_start, period_end | 選股日、觀察期間結束日 |
| base_fiscal_year | 選股日已可取得的最新年報年度 |
| next_fiscal_year | 次年 ROE／ROA 的年度（空白＝觀察期結束前尚無該年報） |
| strategy_id, strategy_version, strategy_name | 8、1、A–E 原始規則量化版 |
| `{cid}_status` | 條件 cid 的判定：pass／fail／missing（cid 見 condition_list，c1f…c7p） |
| `{cid}_satisfaction` | 1／0；missing 空白 |
| `{cid}_points` | 實際得分＝權重 × satisfaction；missing 空白 |
| `{cid}_missing_code`, `{cid}_missing_reason` | 無法評估的原因代碼與中文說明 |
| hard_status | 硬性條件狀態（本策略沒有硬性條件，一律 pass） |
| classification | 重新評估的分類：full（14 項全部通過）／partial |
| classification_stored | 實驗保存的分類 |
| score_recomputed | 重新評估的策略總分（0–100） |
| score_from_points | 由本檔 points 欄位自行加總算出的總分（供核對公式） |
| score_stored | 實驗 #26 保存的總分 |
| score_match | score_recomputed 與 score_stored 是否一致 |
| score_formula_match | score_from_points 與 score_recomputed 是否一致 |
| score_coverage | 可評估條件權重 ÷ 全部條件權重 |
| conditions_total / _evaluable / _pass / _fail / _missing | 條件數（14）、可評估、通過、未通過、無法評估數 |
| weight_evaluable, points_total | 可評估條件的權重和、得分和 |
| evaluable_stored | 實驗保存：是否可評估（有分數且非資料不足） |
| eligible_stored | 實驗保存：是否進入選股母體 |
| exclusion_reason | 實驗保存：無法評估的原因 |
| industry_pct_rank, quintile | 實驗保存：同產業同期間分數百分位、五分位組別 |
| selected | 實驗保存：是否入選投資組合（並已與保存的入選名單核對，447 筆一致） |
| in_portfolio_pool | 是否屬於投資組合的共同可評估母體（該產業所有選股項目都可評估） |
| in_common_roe_next / _roa_next / _return | 是否屬於各評估目標的共同有效樣本（所有可分析項目都有值且該目標有值） |
| roe_next, roa_next | 次年 ROE、ROA（%） |
| return_pct | 觀察期間股票總報酬（%，含現金股利，未扣交易成本） |
| return_missing_reason | 沒有報酬的原因 |
| return_flags | 報酬警示（疑似分割減資、現金增資、股價中斷等） |

long 檔的欄位同義，另有 `group_id`、`group_label`、`condition_id`、`condition_label`、`condition_type`、`weight`。

## 注意

- 公司名稱與研究產業分類是目前的資料（沒有時點版本），只作識別。
- 9 筆（6 家）在選股日時 14 項條件全部無法評估（上市櫃時間短、財報年度不足），沒有分數，也不在選股母體；實驗保存的分類仍為 partial（引擎在沒有硬性條件時的分類規則），以 `evaluable_stored = False` 判斷。
- 相關不代表因果；本資料只供研究，不構成投資建議。

---

# 研究腳本：混合評分模型回測（EXP04）

`mixed_score_backtest.py`（流程與核對）＋ `mixed_score.py`（混合分數純函式）＋ `exp04_config.json`（模型定義）。
程式不寫死任何策略或指標：保留哪些既有項目、混合模型由哪些項目以什麼權重組成、來源實驗與預期家數，都寫在設定檔。

```bash
# 在 backend/ 目錄
uv run python scripts/research/mixed_score_backtest.py scripts/research/exp04_config.json --dry-run   # 只重算與核對
uv run python scripts/research/mixed_score_backtest.py scripts/research/exp04_config.json             # 寫入實驗紀錄與檔案
uv run python scripts/research/mixed_score_backtest.py scripts/research/exp04_config.json --only main
```

## EXP04 設定（已完成：主要實驗 #29、敏感度實驗 #30）

產業：IC 設計；期間 2023/07/01–2024/06/30、2024/07/01–2025/06/30、2025/07/01–2026/06/30；統一前 20% 選股；初始資金 100 萬元、計入交易成本與股利、無風險利率 1.5%（其餘回測設定沿用來源實驗）。

| 模型 | 定義 |
|---|---|
| M0 | 策略 ID 8 v1（A–E 原始規則量化版） |
| M1 | 策略 ID 9 v2（C3 權重加倍） |
| M3 | 策略 ID 11 v2（移除 C6） |
| H3 | 0.5 × pct(M0 評分) ＋ 0.5 × pct(營業利益率) |
| H6 | 0.5 × pct(M3 評分) ＋ 0.5 × pct(營業利益率) |
| H9 | 0.5 × pct(M1 評分) ＋ 0.5 × pct(營業利益率) |
| 比較基準 | Piotroski F-Score、ROE、ROA、ROIC、營業利益率、IC 設計產業等權重基準（定義沿用來源實驗，不因固定母體改變） |

- **混合評分公式**：pct(x)＝在同一選股日、同一產業、固定共同母體內，x 的平均名次 ÷ 母體家數（同值取平均名次；＝ pandas `rank(method="average", pct=True)`）；所有組成訊號都是數值越高越優先；權重固定 50：50，未做權重最佳化。
- **固定共同可評估母體來源**：主要實驗沿用 #27 實際使用的母體（2023：67、2024：76、2025：77 家，共 220 筆）；敏感度實驗沿用 #28（14 項條件齊全樣本；57、61、66 家，共 184 筆）。腳本逐期以股票代號核對，並保存在實驗紀錄 `meta.mixed_scores.fixed_pool`。共同可評估母體不同於共同有效報酬樣本：缺少後續報酬的企業仍參與評分與選股，只在計算 Rank IC 時排除。
- **缺失值規則**：固定母體中任何企業缺少任一組成訊號 → 停止該次實驗並回報（不視為 0、不以平均值填補、不依剩餘訊號重新分配權重、不縮小母體）；A–E 內部缺失條件的計分方式維持原策略（缺失條件不計分、不計入分母）。本次兩個實驗的固定母體均無缺值。
- **同分**：沿用既有確定性規則（數值由高至低，同值依股票代號由小到大），不使用後續報酬；門檻值、門檻同分家數與入選家數見 `summary.csv`。
- 再次執行會新增實驗紀錄；EXP04 的正式結果為 #29、#30，研究已結束，不再新增實驗或搜尋其他權重。

### 研究限制（EXP04）

- 三個期間的資料都曾參與先前的探索分析（EXP01–EXP03B），本實驗屬於探索性績效驗證，不是獨立的樣本外驗證；只有三期，結果易受單一期間影響。
- 混合模型權重固定 50：50，沒有做權重最佳化；結果不論好壞全部保留，不依結果調整權重、條件或樣本。
- 研究目的是檢驗現金流訊號與營業利益率是否具互補價值，不假設混合模型一定優於比較基準；投資組合報酬差異沒有做統計檢定。
- 公司名稱與研究產業分類為目前資料（無時點版本），只作識別。
- 本研究只供學術研究，不構成投資建議。

## 方法

1. **重現來源實驗**：讀取來源實驗（#27、#28）保存的參數、策略定義快照、項目設定與研究母體，以既有引擎 `app.lab.industry.run` 完整重算，逐項核對入選名單、總報酬、年化報酬、波動率、Sharpe、最大回撤、超額報酬、Rank IC（ρ、n、p、q）與產業基準；任何差異即停止。
2. **固定共同可評估母體**：由來源實驗保存的逐家資料（所有選股項目都可評估的企業）逐期取得股票代號集合，並與重算結果核對。
3. **混合分數**：各組成訊號在固定母體內的平均名次百分位（同值取平均名次，＝ pandas `rank(method="average", pct=True)`），乘上固定權重後相加；數值越高越優先。以分數（Fraction）精確計算，數學上同分者浮點數也完全相同。固定母體中任何企業缺少任一組成訊號 → 停止（不補 0、不補平均、不重新分配權重）；母體外企業不計分。
4. **選股、回測與統計**：混合分數只在固定母體內有值，以「數值越高越好」的項目交給既有引擎；選股（統一前 X%、同分依股票代號）、回測（資金、交易成本、股利、無風險利率）、Rank IC、BH 校正、逐家 panel 全部是既有函式。因為混合項目只在固定母體內可評估，引擎的「共同可評估母體」（所有選股項目的交集）就等於固定母體，並逐期核對股票代號。
5. **核對**：既有項目的入選名單與各項績效、Rank IC（ρ、n、p）與來源實驗相同；q 值因檢定組數不同而重新校正。混合分數以 scipy `rankdata` 獨立重算並核對入選名單。評分與選股只用選股日可得的分數與指標值，後續報酬只在選股完成後用於 Rank IC 與績效。
6. **輸出**：寫入實驗紀錄（kind = industry，網站結果頁與匯出端點可直接使用），並在 `<repo>/exports/exp04/<label>/` 匯出（不納入版本控制）：

| 檔案 | 內容 |
|---|---|
| `exp{ID}_full.json` | 完整實驗（參數、方法、母體、驗證紀錄、所有結果） |
| `exp{ID}_report.md` | Markdown 研究報告（既有報告＋混合評分驗證、各期結果表、研究限制） |
| `exp{ID}_summary.csv` | 模型 × 期間：總報酬、相對產業基準、年化、波動率、Sharpe、最大回撤、相對大盤、共同有效樣本 Rank IC（ρ、n、p、q）、入選門檻值、門檻同分家數與入選家數、入選家數不足、無法計入報酬家數、報酬警示 |
| `exp{ID}_selections.csv` | 模型 × 期間 × 母體企業：池內名次、值、是否入選、是否為門檻同分、後續報酬與警示 |
| `exp{ID}_companies.csv` | 期間 × 產業全部企業：是否在固定母體、各模型值／池內名次／是否入選、組成訊號百分位、次年 ROE／ROA、後續報酬、缺值原因與警示 |
| `exp{ID}_nav_daily.csv` | 每日淨值（各模型與產業基準） |
| `exp{ID}_panel_long.csv` | 既有逐家長表（與網站「逐家資料 CSV」同格式） |

## 限制

- 網站的「重新執行」「複製設定」不會重建混合模型與固定母體；要重現請執行本腳本。
- 規則策略與 F-Score 的分數是離散值，門檻同分很常見；同分一律依股票代號（既有確定性規則），不使用後續報酬，但入選名單會受代號順序影響（見 `summary.csv` 的同分欄位）。
