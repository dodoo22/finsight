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
