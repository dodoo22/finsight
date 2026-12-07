"""Data source registry — what was verified about each candidate source (2026-12-07).

Shown in the UI (系統設定 → 資料來源) and documented in docs/DATA_SOURCES.md.
Status values: integrated (imported into the app), verified (endpoint checked), documented (from official docs /
dataset pages, not called), not_integrated (not wired into the app yet).
"""

DATA_SOURCES = [
    {
        "key": "simulated",
        "name": "模擬資料集",
        "status": "integrated",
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
        "status": "integrated",
        "coverage": "TaiwanStockFinancialStatements、TaiwanStockBalanceSheet、TaiwanStockCashFlowsStatement、"
                    "股價、股利等歷史資料",
        "history": "已實測（2330）：損益表為單季數值、現金流量表為年初至今累計、單位元；匯入 2018 年起資料",
        "license": "需註冊取得 token；使用條款與商業用途限制請以官網為準",
        "limits": "有每小時請求上限（未設定 token 時較低）；連續 4xx 會暫時封鎖 IP；已整合：uv run python -m app.data.finmind",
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


# ------------------------------------------------------------------ active dataset
# The app analyses one source at a time, so simulated companies never mix into real-data benchmarks.
SOURCE_LABELS = {
    "simulated": "模擬資料（非真實財務數據）",
    "finmind": "FinMind（真實財報資料）",
}
DEFAULT_SOURCE = "simulated"


def source_label(key: str) -> str:
    return SOURCE_LABELS.get(key, key)


def get_active_source(session) -> str:
    from app.models import AppSetting

    row = session.get(AppSetting, "dataset")
    src = (row.value or {}).get("source") if row else None
    return src if src in SOURCE_LABELS else DEFAULT_SOURCE


def set_active_source(session, source: str) -> str:
    from app.indicators.dataset import invalidate_dataset
    from app.research.logger import set_setting

    if source not in SOURCE_LABELS:
        raise ValueError(f"unknown data source {source}")
    set_setting(session, "dataset", {"source": source})
    invalidate_dataset()
    return source
