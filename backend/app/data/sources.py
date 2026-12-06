"""Data source registry — what was verified about each candidate source (2026-12-07).

Shown in the UI (系統設定 → 資料來源) and documented in docs/DATA_SOURCES.md.
Status values: verified (endpoint checked), documented (from official docs / dataset pages, not
called), not_integrated (not wired into the app yet).
"""

DATA_SOURCES = [
    {
        "key": "simulated",
        "name": "模擬資料集（目前使用中）",
        "status": "active",
        "coverage": "63 家虛構企業、10 個產業；年度 FY2019–FY2025、季度 2024Q1–2026Q3",
        "history": "可重現（固定亂數種子）",
        "license": "本專案自行產生，非真實財務數據",
        "limits": "代號以 S 開頭（不存在於證交所／櫃買中心），所有畫面皆標示「模擬資料」",
    },
    {
        "key": "twse_openapi",
        "name": "臺灣證券交易所 OpenAPI（openapi.twse.com.tw/v1）",
        "status": "verified",
        "coverage": "上市公司基本資料（t187ap03_L）、綜合損益表／資產負債表（t187ap06_L_*／t187ap07_L_*，依一般業、金融業、"
                    "金控業、保險業、證券期貨業、異業分表）、個股日本益比／殖利率／股價淨值比（BWIBBU_ALL）",
        "history": "已實測：財報端點無查詢參數，只回傳最新一季（例：民國 115 年第 3 季，累計數，單位千元）；不提供歷史財報",
        "license": "政府資料開放授權條款－第 1 版（data.gov.tw/license），免費",
        "limits": "無現金流量表端點；季報為年初至今累計數，需自行拆分單季；產業別欄位格式不同需分別對應",
    },
    {
        "key": "tpex_openapi",
        "name": "證券櫃檯買賣中心 OpenAPI（www.tpex.org.tw/openapi）",
        "status": "verified",
        "coverage": "上櫃公司綜合損益表／資產負債表（mopsfin_t187ap06_O_*／t187ap07_O_*）、上櫃個股本益比／殖利率／股價淨值比"
                    "（tpex_mainboard_peratio_analysis）、上櫃股票基本資料（mopsfin_t187ap03_O）",
        "history": "已檢查 swagger：財報端點無期間參數，僅最新一期",
        "license": "政府資料開放授權條款－第 1 版",
        "limits": "同上；另有 mopsfin_t187ap08_O 端點待確認內容",
    },
    {
        "key": "mops",
        "name": "公開資訊觀測站（MOPS）",
        "status": "not_integrated",
        "coverage": "完整歷史財報（含現金流量表）",
        "history": "可查歷年",
        "license": "網站使用條款；無官方 API，需以表單查詢",
        "limits": "非 API、頻繁請求可能被封鎖；未實作，不建議作為自動化主要來源",
    },
    {
        "key": "finmind",
        "name": "FinMind（api.finmindtrade.com）",
        "status": "documented",
        "coverage": "TaiwanStockFinancialStatements、TaiwanStockBalanceSheet、TaiwanStockCashFlowsStatement、"
                    "股價、股利等歷史資料",
        "history": "提供多年歷史資料（實際起始年度依資料集而定，需以 token 實測）",
        "license": "需註冊取得 token；使用條款與商業用途限制請以官網為準",
        "limits": "有每小時請求上限（官方以 user_info 端點查詢額度）；連續 4xx 會暫時封鎖 IP；Phase 2 預計作為歷史資料主要來源",
    },
    {
        "key": "data_gov_tw",
        "name": "政府資料開放平臺（data.gov.tw）",
        "status": "documented",
        "coverage": "上市／上櫃財報資料集，實際內容即上列 TWSE／TPEx OpenAPI",
        "history": "同 TWSE／TPEx（最新一期）",
        "license": "政府資料開放授權條款－第 1 版",
        "limits": "多數資料集每 3 個月更新",
    },
]
