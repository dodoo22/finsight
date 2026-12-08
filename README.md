# FinSight 財報決策｜個人化 AI 財報分析與決策支援系統

讓使用者用**自然語言或視覺化編輯器**定義自己的財報篩選與評分標準，由**程式化規則引擎**計算每家台灣上市櫃公司的符合程度、個人化分數、風險與理由。

> AI 只負責「理解使用者的意圖」並轉成結構化規則；所有財務數字、指標、篩選與分數皆由後端程式計算，可追溯到原始資料。

**兩種資料來源，一次分析一種**（系統設定 → 分析資料來源）：

- **FinMind 真實財報**：台灣上市櫃公司（非金融業）2018 年起的損益表、資產負債表、現金流量表、股價與股利，由 FinMind API 匯入，介面標示「FinMind 真實資料」。
- **模擬資料**（預設）：63 家虛構企業（代號 `S0101`–`S1006`），介面各處標示「模擬資料」，不代表任何真實公司。

詳見 [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md)。

本系統僅供研究與分析參考，不構成任何投資建議。

---

## 功能（Phase 1 已完成並測試）

| 模組 | 內容 |
|---|---|
| AI 策略建立 | 自然語言 → 結構化規則；條件不明確時提出澄清問題；**一律需使用者確認後才加入策略** |
| 視覺化條件編輯器 | 指標、運算子（> ≥ < ≤ = ≠ 介於）、門檻、期間與轉換（平均、中位數、最小、CAGR…）、比較基準（產業/全市場平均、中位數、百分位、自身歷史）、權重、AND / OR / NOT、巢狀群組、硬性 / 軟性條件、趨勢條件、安全公式 |
| 策略管理 | 新增、複製、編輯、刪除、重新執行；每次儲存產生版本，可還原舊版本；4 個預設範例策略 |
| 財報資料庫 | 公司基本資料、損益表、資產負債表、現金流量表、50 個指標（含公式、期間、缺值處理）；FinMind 真實資料匯入（單季化、年度彙總、單位換算）與資料來源切換 |
| 規則引擎 | 獨立模組；JSON Schema 驗證；三值邏輯（符合 / 不符合 / 資料不足）；白名單公式解析器，**不執行任何 LLM 產生的程式碼** |
| 篩選與排序 | 完全符合 / 部分符合 / 資料不足 / 不符合；每個條件的狀態與數值；個人化分數；理由；缺漏資料；可排序與篩選的結果表 |
| 企業分析頁 | 策略符合度、逐條件追溯（公式、原始輸入、期間、資料來源）、同產業百分位雷達圖、趨勢折線圖、長條圖、風險提醒、摘要 |
| 互動式修正建議 | 每個條件單獨/移除後的影響、最嚴格條件、條件衝突、門檻放寬建議——全部由實際資料重新計算，**套用前需使用者確認** |
| 企業比較 | 最多 5 家並列比較指標、雷達圖、優勢與風險；不提供買賣建議 |
| 模擬交易 | 紙上交易：在分析結果表、企業頁或模擬交易頁「模擬買入」（以最新收盤價成交，先顯示委託預覽），存成模擬持股，之後回來看賺了多少；從分析結果買入的持股會記下來源策略、當時的判定與評分，方便回頭檢驗策略選股的表現；可買多檔、隨時以最新收盤價「模擬賣出」或取消賣出。開啟頁面時自動向 FinMind 更新持股的股價（快取超過 3 小時才重抓；額度用完時沿用快取並標示股價日期）。每筆與整體的已實現／未實現損益、報酬率、最大跌幅都用真實收盤價與除權息紀錄重新計算；可選計入手續費／證交稅與股利。僅限真實資料（模擬資料不提供），不會真的下單，不構成投資建議 |
| 策略研究（Research Lab） | 用歷史資料檢驗自己的策略，只使用 FinMind 真實資料，數字全部由後端計算。<br>• **歷史策略驗證**：選股只使用當時可取得的財報（法定申報期限的保守假設）；自訂入選方式、資金、配置、交易成本與股利；可批次跑多期。結果包括累積報酬、年化報酬、最大回撤、波動率、Sharpe 與大盤含息報酬；分數與後續報酬、隔年 ROE 的 Spearman 相關（附 n 與 p 值）；高中低分組與分數區間比較，以及 Kruskal–Wallis、Mann–Whitney 檢定。<br>• **多策略比較**：可比較已存策略與 Piotroski F-Score 基準，項目包括 Jaccard 重疊熱度圖、產業分布與財務特性；入選太少只標示，不補入其他企業。<br>• **條件影響分析**：移除條件、調整門檻、改變趨勢嚴格度、硬軟互換；變體可另存為新策略，原策略不變。<br>• **權重敏感度分析**：可做單一或多個權重調整、蒙地卡羅（可設定種子）與三種給分方式比較，並明確區分「排名穩定度」與「投資風險」。<br>• **資料品質**：缺失率與原因、完整度、異常值、無股價企業；另有缺失資料處理方式實驗。<br>• **實驗紀錄**：自動保存完整設定與結果，可重新執行、複製設定、兩兩比較；可匯出 CSV、JSON、Markdown 報告，圖表可下載 SVG／PNG。<br>方法與限制見 [docs/RESEARCH_LAB.md](docs/RESEARCH_LAB.md)。 |
| 其他頁面 | 總覽 Dashboard、企業探索、收藏清單、分析紀錄、系統設定（研究紀錄同意、匯出、刪除；FinMind 可依股票代號或產業匯入，已快取的公司不會重複請求） |
| 研究擴充 | 權重敏感度分析 API；經同意的互動紀錄（預設關閉、匿名化匯出 JSON/CSV、可全部刪除） |

**尚未完成 / 未驗證**（請見 [PLAN.md](PLAN.md)）：

- 真實資料目前只接 FinMind；金融業財報、實際公告日（研究功能以法定申報期限保守假設代替）、定期自動更新尚未支援。
- 策略研究的報酬使用未還原股價：減資、分割、現金增資只標示不調整；樣本有存活者偏誤（已下市企業不在資料中）。
- **Claude API 路徑尚未以真實 API Key 測試過**。程式已實作（結構化輸出 + JSON Schema 驗證 + 失敗時回退），但在沒有 Key 的開發環境中只驗證了示範模式。
- 偏好學習、適應式提問等研究功能只預留介面。

---

## 系統需求

- Python 3.12+ 與 [uv](https://docs.astral.sh/uv/)
- Node.js 20+ 與 npm

## 安裝

```bash
git clone <this repo>
cd finance

# 後端
cd backend
uv sync                                  # 安裝 Python 套件（含測試工具）
uv run python -m app.data.seed           # 建立 SQLite 資料庫並寫入模擬資料與預設策略
cd ..

# 前端
cd frontend
npm install
cd ..

# 設定檔（可選，沒有也能以示範模式執行）
cp .env.example .env

# 匯入 FinMind 真實財報並切換過去（可選；約 4 分鐘，也可在「系統設定」頁操作）
cd backend && uv run python -m app.data.finmind --activate && cd ..
```

`FINMIND_TOKEN`（選填，在 FinMind 官網註冊取得）可提高每小時請求額度；未設定也能匯入預設的 36 家。

## 啟動

開兩個終端機：

```bash
# 1) 後端 API — http://127.0.0.1:8000 （API 文件：/docs）
cd backend
uv run uvicorn app.main:app --port 8000

# 2) 前端 — http://localhost:3000
cd frontend
npm run dev
```

前端會把 `/api/*` 代理到 `BACKEND_URL`（預設 `http://127.0.0.1:8000`）。後端首次啟動時若資料庫是空的，也會自動建立模擬資料。

重設資料庫（清除所有策略、紀錄並重新產生模擬資料）：

```bash
cd backend && uv run python -m app.data.seed --reset
```

## 設定 AI（選用：Gemini 或 Claude）

1. 取得 API Key：Gemini 在 [Google AI Studio](https://aistudio.google.com/)；Claude 在 [Claude Console](https://platform.claude.com/)。
2. 寫進專案根目錄的 `.env`（此檔已被 `.gitignore` 排除，**不要提交到 Git**）：

   ```env
   LLM_PROVIDER=gemini          # 或 claude；留空＝有哪把 Key 就用哪個（Gemini 優先）
   GEMINI_API_KEY=...
   GEMINI_MODEL=gemini-3.8-flash
   # ANTHROPIC_API_KEY=sk-ant-...
   # ANTHROPIC_MODEL=claude-opus-5-5
   ```

3. 重新啟動後端。頁首右上角會由「AI：示範模式」變為「AI：Gemini」或「AI：Claude」。

API Key 只由後端讀取，不會傳到瀏覽器。

**沒有 API Key 時（示範模式）**：自然語言解析改用關鍵字規則解析器，介面標示「示範模式（非 AI）」，僅支援常見句型（例如「ROE 大於 15%」「營收持續成長」「毛利率不能持續下降」「負債比低於產業平均」）；摘要改用規則式模板，標示「規則式摘要（非 AI）」。其他功能（規則引擎、篩選、評分、修正建議、比較）不依賴 AI，完全可用。

## 測試

```bash
cd backend && uv run pytest          # 119 個測試：指標計算、公式解析、規則驗證、規則引擎、篩選、示範解析器、FinMind 轉換、模擬交易、策略研究（PIT 截斷與防資料外洩、Piotroski、投資組合與股利、統計、變體、權重、缺失處理）、API
cd frontend && npx tsc --noEmit && npm run lint && npm run build
```

另以 Playwright 跑過完整操作流程（自然語言 → 確認 → 澄清 → 儲存執行 → 結果表 → 企業頁追溯 → 比較 → 修正建議 → 設定；策略研究：兩期回測、原始財報抽屜、多策略比較、資料品質、SVG／PNG 匯出、取消工作、條件變體另存新策略、從紀錄開啟與複製設定），未出現前端或主控台錯誤。

## 專案結構

```
backend/            FastAPI + SQLAlchemy + Pydantic
  app/indicators/   指標定義與計算（registry.py：公式與缺值處理）
  app/rules/        規則 Schema、驗證、安全公式解析、規則引擎
  app/screening/    篩選、排序、風險訊號
  app/explain/      逐條件解釋與追溯
  app/interaction/  條件影響分析與修正建議
  app/llm/          LLM Provider 介面、Claude 實作、示範解析器、摘要
  app/research/     研究紀錄、敏感度分析
  app/lab/          策略研究：PIT 資料、投資組合、Piotroski、回測、比較、條件與權重實驗、資料品質、背景工作、匯出
  app/data/         模擬資料產生器、資料來源清單、seed
  tests/
frontend/           Next.js 16 + React 19 + TypeScript + Tailwind v4 + Recharts
docs/               架構、資料來源、規則與評分說明
PLAN.md             開發計畫與進度
CLAUDE.md           專案規範（給開發者與 AI 協作工具）
```

## 文件

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — 系統架構、資料庫 Schema、API 一覽
- [docs/RULES_AND_SCORING.md](docs/RULES_AND_SCORING.md) — 規則格式、判定邏輯、評分與缺值規則、指標公式
- [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) — 台灣財報資料來源研究結果與模擬資料說明
- [docs/RESEARCH_LAB.md](docs/RESEARCH_LAB.md) — 策略研究的方法、統計檢定、資料限制與實驗紀錄格式

## 技術選擇的說明

- **UI 元件**：自建的 Tailwind 元件（`frontend/src/components/ui`），視覺走低調高級感（小圓角卡片與髮絲邊框、文字導覽列、克制的 `motion` 動畫），支援淺色／深色與五種配色（預設「極簡白」：黑灰白，白底；系統設定 → 外觀）。未使用 shadcn CLI：專案沒有 `components.json`，元件直接放在 `src/components/ui`。
- **資料處理**：資料量小（63 家 × 數十期），以 NumPy 與純 Python 計算即可，未引入 Pandas/Polars。
- **資料庫**：SQLite；透過 SQLAlchemy，設定 `DATABASE_URL` 即可改用 PostgreSQL。
