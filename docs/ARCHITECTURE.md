# 系統架構

## 總覽

```
┌──────────────────────── 前端 Next.js（瀏覽器）────────────────────────┐
│ Dashboard · 我的分析策略 · AI 策略建立 · 企業探索 · 財報分析 · 企業比較 │
│ 收藏清單 · 分析紀錄 · 系統設定                                         │
└───────────────┬──────────────────────────────────────────────────────┘
                │ /api/*（Next.js rewrites → BACKEND_URL）
┌───────────────▼──────────────────── 後端 FastAPI ─────────────────────┐
│ api/          路由與 Pydantic 驗證                                     │
│  ├─ llm/      LLM Provider 介面 ─ ClaudeProvider ─ 示範解析器 ─ 摘要    │
│  │            （只產生「規則提案」與文字；不碰數字）                     │
│  ├─ rules/    Schema ─ Validator ─ 安全公式 ─ RuleEngine               │
│  ├─ indicators/ 指標登錄表 + Dataset（對齊期間、快取）                  │
│  ├─ screening/  篩選、分類、排序、風險訊號                              │
│  ├─ explain/    逐條件解釋與追溯                                        │
│  ├─ interaction/ 條件影響分析、放寬建議（只回傳提案）                   │
│  ├─ strategies/ 策略 CRUD、版本、預設策略                               │
│  └─ research/   研究紀錄（需同意）、敏感度分析                           │
│ data/         模擬資料產生器、資料來源清單、seed                        │
└───────────────┬──────────────────────────────────────────────────────┘
                │ SQLAlchemy 2
          SQLite（backend/data/finsight.db；可換 PostgreSQL）
```

### 責任分界：AI vs 程式

| 由 LLM 負責 | 由程式負責 |
|---|---|
| 把自然語言轉成**結構化規則提案**（必須通過 JSON Schema + 後端驗證） | 所有指標計算、基準統計、篩選、分數 |
| 條件不明確時產生澄清問題與選項 | 判定每個條件、群組邏輯、公司分類 |
| 根據程式算好的事實寫摘要（不得新增數字、不得給買賣建議） | 解釋文字中的每個數字、修正建議與其影響家數 |

LLM 的輸出永遠只是「提案」：前端顯示後由使用者確認才加入策略；後端不執行任何 LLM 產生的 SQL、程式碼或字串公式（公式只經過白名單解析器，見 [RULES_AND_SCORING.md](RULES_AND_SCORING.md#6-安全公式)）。

### LLM Provider

`backend/app/llm/provider.py` 定義 `LLMProvider` 介面（`complete_json(system, messages, schema)`、`complete_text(system, messages)`）。目前實作 `GeminiProvider`（Gemini API REST，經 `httpx`；`responseJsonSchema` 結構化輸出，被拒時改以提示要求 JSON）與 `ClaudeProvider`（`anthropic` SDK，結構化輸出 + adaptive thinking）。`LLM_PROVIDER` 指定使用哪個；留空時有哪把 Key 就用哪個（Gemini 優先）。兩者都不設定時 `get_provider()` 回傳 `None`，系統改用示範解析器與規則式摘要，畫面明確標示「非 AI」。

## 資料流程：從一句話到排序結果

1. `POST /api/ai/parse` — 自然語言 → `{conditions, clarifications, notes, mode}`。後端以 Schema 驗證每個條件，不合法的條件會被剔除並回報原因。回應永遠帶 `requires_confirmation: true`。
2. 使用者在前端確認 / 回答澄清 → 條件加入編輯器中的策略草稿。
3. 編輯過程中，前端持續呼叫 `POST /api/screen/preview`（即時篩選）與 `POST /api/screen/diagnose`（條件影響分析）。
4. 儲存：`POST /api/strategies`（或 `PUT` 產生新版本）。
5. 執行：`POST /api/strategies/{id}/run` → `AnalysisRun` 保存當時的策略定義與結果快照。
6. 企業頁：`POST /api/companies/{code}/evaluation` 取得逐條件解釋與追溯資料。

## 資料庫 Schema

```
companies (code PK, name, industry, market, description, is_simulated, data_source)
   │ 1
   │ *
financial_statements (id PK, company_code FK, period_type annual|quarterly,
                      fiscal_year, fiscal_quarter (0=年度), period_end, announce_date,
                      data_source, is_simulated,
                      26 個財報欄位：revenue … cash_dividend_per_share（皆可為 NULL）)
   UNIQUE(company_code, period_type, fiscal_year, fiscal_quarter)

strategies (id PK, name, description, category, definition JSON, version, created_at, updated_at)
   │ 1
   │ *
strategy_versions (id PK, strategy_id FK, version, name, description, definition JSON, change_note, created_at)

analysis_runs (id PK, strategy_id FK NULL, strategy_name, strategy_version,
               definition JSON, summary JSON, results JSON, dataset_label, run_at)

watchlist (code PK/FK, note, added_at)
paper_trades (id, code, name, buy_date, shares, include_fees, include_dividends, sell_date?, note, run_id?, strategy_name, classification, score?, created_at)  -- 只存輸入，損益每次由真實股價重算；不設 FK，重新匯入公司不會刪掉模擬持股
experiments (id PK, kind, name, params JSON, meta JSON, summary JSON, result JSON, seed?, duration_s, created_at)  -- 策略研究實驗；meta 含資料來源與策略版本、完整定義
research_events (id PK, session_id 隨機匿名, event_type, payload JSON, created_at)
app_settings (key PK, value JSON)            例：research = {consent, salt}
data_sync_logs (id PK, source, status, message, record_count, finished_at)
```

- 財報金額單位為新台幣千元；EPS、股價、股利為元；股數為千股。
- 欄位為 NULL 代表「財報未提供」，不是 0。
- 指標不存進資料庫，由 `indicators/dataset.py` 在啟動後計算並快取（資料量小，重算約數百毫秒；資料更新後呼叫 `invalidate_dataset()`）。
- 換成 PostgreSQL：設定 `DATABASE_URL`；所有欄位型別皆為 SQLAlchemy 通用型別（JSON 欄位在 PostgreSQL 會是 `JSON`）。

## API 一覽

互動式文件：啟動後端後開啟 `http://127.0.0.1:8000/docs`。

| 路由 | 說明 |
|---|---|
| `GET /api/health` | 健康檢查 |
| `GET /api/meta/metrics` · `/rule-schema` · `/dataset` | 指標清單、規則 JSON Schema、資料集與 AI 狀態、資料來源 |
| `GET /api/companies` · `GET /api/companies/{code}` | 公司清單（含關鍵指標）、公司詳細資料（序列、產業位置、雷達、同業） |
| `POST /api/companies/{code}/evaluation` | 以指定策略評估單一公司（含逐條件解釋） |
| `GET /api/companies/{code}/summary?ai=` | 摘要（AI 或規則式） |
| `POST /api/compare` | 多公司比較 |
| `GET/POST /api/strategies` · `GET/PUT/DELETE /api/strategies/{id}` | 策略 CRUD（PUT 產生新版本） |
| `POST /api/strategies/{id}/duplicate` · `GET …/versions` · `POST …/restore/{v}` | 複製、版本、還原 |
| `POST /api/strategies/{id}/run` · `GET /api/runs` · `GET/DELETE /api/runs/{id}` | 執行與分析紀錄 |
| `POST /api/rules/validate` | 驗證策略（錯誤與警告） |
| `POST /api/screen/preview` · `/diagnose` · `/explain` · `/sensitivity` | 即時篩選、條件影響與建議、單一公司解釋、權重敏感度 |
| `GET /api/ai/status` · `POST /api/ai/parse` | AI 狀態、自然語言解析 |
| `GET/POST /api/watchlist` · `DELETE /api/watchlist/{code}` | 收藏 |
| `GET/POST /api/paper/trades`（以最新收盤價買進；可帶 `run_id` 記錄來源分析；`preview: true` 只預覽不存）· `GET/DELETE /api/paper/trades/{id}` · `POST /api/paper/trades/{id}/sell`（以最新收盤價賣出） · `POST /api/paper/trades/{id}/reopen` | 模擬交易（紙上持股；僅限 FinMind 真實資料） |
| `GET /api/dashboard` | 總覽資料 |
| `GET /api/lab/meta` · `/quality` · `/pit?as_of=` · `/companies/{code}/raw?as_of=` | 策略研究：可選策略與基準、產業、期間與股價範圍；資料品質報告；某日可取得的財報；某日當時的原始財報 |
| `POST /api/lab/experiments`（`kind` = backtest／compare／conditions／weights／missing）· `GET/DELETE /api/lab/jobs/{id}` | 送出實驗（背景工作）、查詢進度、取消 |
| `GET /api/lab/experiments` · `GET/DELETE /api/lab/experiments/{id}` · `GET …/{id}/export?format=json\|md\|csv&table=` | 實驗紀錄與匯出 |
| `GET /api/data/finmind/catalog` · `POST /api/data/finmind/import`（`codes`、`industries`） | 可匯入的產業清單（已匯入／已快取家數）、依代號或產業匯入 |
| `GET/PUT /api/settings/research` · `POST/DELETE /api/research/events` · `GET /api/research/export` | 研究紀錄同意、事件、匿名化匯出 |

## 前端

- Next.js 16（App Router、`cacheComponents`）、React 19、TypeScript、Tailwind CSS v4、Recharts 3、lucide-react。
- 頁面（`src/app/**/page.tsx`）只是薄薄一層 server component，實際畫面在 `src/components/views/*`（client components）。
- `src/components/rules/` — 策略建立器（三欄：AI 對話／條件編輯器／即時結果與影響分析）。
- `src/components/charts/` — 折線、長條、分組長條、百分位雷達（最多 3 組）、比例條；配色依 `globals.css` 的 `--color-series-*`，狀態色（綠/黃/紅）一律搭配圖示與文字。
- `src/lib/` — API 用戶端、型別、格式化、規則樹操作、Context（指標中繼資料、比較清單）。
- 所有對 Claude 的呼叫都在後端；前端程式碼與瀏覽器不會接觸 API Key。

## 研究擴充點

| 功能 | 狀態 |
|---|---|
| 互動紀錄（需同意、匿名化匯出、刪除） | 已實作：`research/logger.py`、系統設定頁 |
| 權重敏感度分析 | 已實作：策略研究頁（`app/lab/weights.py`），舊的 `POST /api/screen/sensitivity` 保留 |
| 歷史驗證、多策略比較、條件影響、資料品質、實驗紀錄 | 已實作：`app/lab/`、`/lab`，見 [RESEARCH_LAB.md](RESEARCH_LAB.md) |
| 偏好學習、不確定性分析、適應式提問 | 未實作；事件紀錄格式已可作為資料來源 |
