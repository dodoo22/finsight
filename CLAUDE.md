# CLAUDE.md — 專案規範

個人化 AI 財報分析與決策支援系統（FinSight 財報決策）。使用者定義自己的財報篩選與評分標準；AI 只理解意圖，所有數字由程式計算。介面語言：繁體中文。對象：台灣上市櫃公司。

## 不可違反的限制

- API Key 不得寫入前端程式碼或提交至 Git（只放 `.env`，由後端 `app/config.py` 讀取）。
- 不可將模擬資料偽裝成真實財務資料（`is_simulated`、`data_source` 必須正確，介面必須標示）。
- 不要直接執行 LLM 生成的 SQL、Python 程式碼或任意字串公式（公式只能經過 `app/rules/formula.py` 的白名單解析器）。
- AI 不得自行捏造財務數據，也不得將資料缺失解釋為財務表現不佳。
- 系統不得在未取得使用者確認前，自動修改其分析策略（AI 解析結果與修正建議都只是提案）。
- AI 摘要不應直接要求使用者買入或賣出特定股票。
- 研究紀錄預設關閉，需使用者同意；不收集個人資料；可匯出（匿名化）與刪除。
- 不得宣稱未經測試的功能可正常運作。

## 架構

- `backend/` — Python 3.12、FastAPI、Pydantic v2、SQLAlchemy 2、SQLite（`uv` 管理）
  - `app/indicators/registry.py`：指標定義（公式字串、計算函式、缺值規則）。新增指標只改這裡。
  - `app/rules/`：`schema.py`（規則格式）、`validator.py`、`formula.py`、`engine.py`（規則引擎，與 API／LLM 無關）。
  - `app/screening/`、`app/explain/`、`app/interaction/`：篩選排序、解釋追溯、修正建議。
  - `app/llm/`：`provider.py` 介面與選擇（`LLM_PROVIDER`）；`gemini_provider.py`（預設，REST）；`claude_provider.py`；`demo_parser.py`（無 Key 時）；`intent.py`（LLM 輸出 → 驗證後的規則）；`summary.py`。
  - `app/lab/`：策略研究（PIT 截斷、投資組合、Piotroski、回測、比較、條件與權重實驗、資料品質、背景工作、匯出）；只用真實資料，方法與限制寫在 `docs/RESEARCH_LAB.md`。
  - `app/api/`：路由。
- `frontend/` — Next.js 16（App Router、`cacheComponents`）、React 19、TypeScript、Tailwind v4、Recharts。先讀 `frontend/AGENTS.md`：這版 Next.js 與舊版不同。
- 文件：`docs/ARCHITECTURE.md`、`docs/RULES_AND_SCORING.md`、`docs/DATA_SOURCES.md`、`docs/RESEARCH_LAB.md`；進度在 `PLAN.md`。

## 常用指令

```bash
cd backend && uv run uvicorn app.main:app --port 8000 --reload
cd backend && uv run pytest
cd backend && uv run python -m app.data.seed --reset
cd frontend && npm run dev
cd frontend && npx tsc --noEmit && npm run lint && npm run build
```

## 規範

- 三值判定：pass / fail / missing。缺值用 `MissingValue(reason, code)` 拋出，原因要是使用者看得懂的中文。不要把 missing 當成 0 或 fail（除非條件 `missing_policy = "exclude"`）。
- 金額單位：千元；比率指標以「百分比數值」儲存（15 = 15%）。
- 規則格式變更要同步：`schema.py` → `validator.py` → `engine.py` → `frontend/src/lib/types.ts` / `rules.ts` → `docs/RULES_AND_SCORING.md`；必要時調高 `SCHEMA_VERSION`。
- LLM 輸出一定要經過 JSON Schema 與 `validate_definition` 驗證；回應帶 `requires_confirmation: true`。
- 前端：頁面檔是薄的 server component；畫面放在 `src/components/views/*`。讀取 `params`／`searchParams` 的元件要包在 `<Suspense>` 中。避免在 effect 中直接 `setState`（用 `src/lib/hooks.ts` 的 `useAsync`）。
- 圖表：系列色依 `--color-series-1..6` 固定順序（深色模式用 dark steps，見 `charts/index.tsx`）；狀態色（good／warn／bad）一定搭配圖示與文字；單一 Y 軸；雷達圖最多 3 組。圖表資料色不隨配色主題改變。
- 介面風格（2026-12-08 使用者指定參考「AERIS」財務工作台截圖，要求認真照圖）：預設配色「霧光」（`mist`）— 滿版淡霧灰工作區（不要外框／浮動視窗：參考圖的外框只是兩張圖拼在一起）；頁首是粗體文字標誌＋灰色小字導覽（目前項目下方短藍條）＋安靜的圖示；頁首標題細體，接細分隔線與灰色小字說明；區塊標題小字、加寬字距；卡片白底、細線框、圓角 14px、極淡陰影；大數字一般字重；主要卡片右側淡水藍漸層；徽章為圓角膠囊加圓點；工作列為深色底白色按鈕；進度條細、藍→水藍；表格選取列深色底白字（`.row-selected`）。圖表（2026-12-09 使用者指定）：單一系列用使用者選的「高級感配色」寶藍 `#567FB8`→`#798DB7`、霧白 `#E0E8EA` 格線（`useSapphire`，在 `charts/index.tsx`）；重點那根（時間序列＝最新一期、排名＝最大值）實心寶藍加深色數值膠囊，其餘淡霧藍；上方大數字結論（`Headline`／`ChartFrame headline`，最新值與較上期變化，中性字色）；圓角長條、淡虛線格線、無軸線、平滑線加淡漸層；圖例文字用 ink。這組色彼此太接近（ΔE < 8），多系列圖仍用 `SERIES` 固定順序。字體為系統無襯線（SF／PingFang，使用者不要襯線）；動畫只用短距淡入與數字滾動，不做彈跳或逐字動畫（`motion`，遵守 prefers-reduced-motion）。不複製 AERIS 的名稱、標誌與照片。另有極簡白／粉彩／黑白／海洋／鼠尾草配色可在設定切換，全部由 `globals.css` 的 token 控制；元件只用 token class（`bg-glass-2`、`text-ink-2`、`bg-pill` …），不要寫死顏色。
- 修改後執行後端測試與前端 tsc／lint；改到流程時實際操作一次。
