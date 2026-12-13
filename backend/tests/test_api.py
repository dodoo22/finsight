"""End-to-end API flow on a fresh temporary database seeded with the simulated dataset."""

import csv
import io
import math

import pytest
from fastapi.testclient import TestClient

from app import db
from app.indicators.dataset import invalidate_dataset


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "test.db"
    db.configure(f"sqlite:///{path}")
    invalidate_dataset()
    from app.main import app

    with TestClient(app) as c:
        yield c
    invalidate_dataset()


DEF = {"root": {"kind": "group", "id": "root", "logic": "AND", "children": [
    {"kind": "compare", "id": "a", "type": "hard", "left": {"type": "metric", "metric": "roe"}, "operator": ">=",
     "right": {"type": "constant", "value": 30}},
    {"kind": "compare", "id": "b", "type": "soft", "weight": 2, "left": {"type": "metric", "metric": "debt_ratio"},
     "operator": "<", "right": {"type": "constant", "value": 40}},
]}}


def test_meta_and_dataset_labelled_simulated(client):
    d = client.get("/api/meta/dataset").json()
    assert d["is_simulated"] is True and d["company_count"] == 63
    assert d["ai"]["mode"] in ("demo", "llm")
    m = client.get("/api/meta/metrics").json()["metrics"]
    assert any(x["key"] == "roic" and "NOPAT" in x["formula"] for x in m)
    assert "$defs" in client.get("/api/meta/rule-schema").json()["schema"]


def test_strategy_crud_versions_and_run(client):
    presets = client.get("/api/strategies").json()["strategies"]
    assert len(presets) == 4
    r = client.post("/api/strategies", json={"name": "測試", "description": "", "definition": DEF})
    assert r.status_code == 201
    sid = r.json()["id"]
    d2 = {**DEF, "root": {**DEF["root"], "children": DEF["root"]["children"][:1]}}
    assert client.put(f"/api/strategies/{sid}", json={"name": "測試", "description": "改", "definition": d2}).json()["version"] == 2
    vs = client.get(f"/api/strategies/{sid}/versions").json()["versions"]
    assert [v["version"] for v in vs] == [2, 1]
    assert client.post(f"/api/strategies/{sid}/restore/1").json()["version"] == 3
    run = client.post(f"/api/strategies/{sid}/run").json()
    assert run["summary"]["universe_size"] == 63
    assert sum(run["summary"]["counts"].values()) == 63
    assert client.get(f"/api/runs/{run['id']}").json()["strategy_version"] == 3
    dup = client.post(f"/api/strategies/{sid}/duplicate").json()
    assert dup["name"].endswith("（複本）")
    assert client.delete(f"/api/strategies/{dup['id']}").status_code == 204
    assert client.get(f"/api/strategies/{dup['id']}").status_code == 404


def test_invalid_definition_rejected_on_save(client):
    bad = {"root": {"kind": "group", "id": "root", "children": [
        {"kind": "compare", "id": "x", "left": {"type": "metric", "metric": "nope"}, "operator": ">",
         "right": {"type": "constant", "value": 1}}]}}
    r = client.post("/api/strategies", json={"name": "x", "definition": bad})
    assert r.status_code == 422
    assert r.json()["detail"]["validation"]["errors"]


def test_preview_diagnose_explain(client):
    p = client.post("/api/screen/preview", json={"definition": DEF}).json()
    assert p["validation"]["valid"] and p["universe_size"] == 63
    full = [r for r in p["results"] if r["classification"] == "full"]
    for r in full:
        assert all(c["status"] == "pass" for c in r["conditions"])
    dg = client.post("/api/screen/diagnose", json={"definition": DEF}).json()
    assert "suggestions" in dg and dg["note"]
    code = p["results"][0]["code"]
    ex = client.post("/api/screen/explain", json={"definition": DEF, "code": code}).json()
    assert ex["explanation"]["items"][0]["trace"]["formula"]
    assert "模擬資料" in ex["explanation"]["disclaimer"]


def test_company_detail_compare_watchlist(client):
    lst = client.get("/api/companies", params={"industry": "半導體業"}).json()["companies"]
    code = lst[0]["code"]
    d = client.get(f"/api/companies/{code}").json()
    assert d["company"]["is_simulated"] and d["annual"]["metrics"]["roe"]
    assert client.get(f"/api/companies/{code}/summary").json()["mode"] == "template"
    cmp_ = client.post("/api/compare", json={"codes": [lst[0]["code"], lst[1]["code"]], "definition": DEF}).json()
    assert len(cmp_["companies"]) == 2 and "strategy" in cmp_["companies"][0]
    assert client.post("/api/watchlist", json={"code": code}).status_code == 201
    assert client.get("/api/watchlist").json()["items"][0]["code"] == code
    assert client.delete(f"/api/watchlist/{code}").status_code == 204


def test_ai_parse_demo_mode_never_saves(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "anthropic_api_key", "")
    before = len(client.get("/api/strategies").json()["strategies"])
    out = client.post("/api/ai/parse", json={"text": "ROE 大於 15%，營收穩定成長"}).json()
    assert out["mode"] == "demo" and out["requires_confirmation"]
    assert out["nodes"] and out["clarifications"]
    assert len(client.get("/api/strategies").json()["strategies"]) == before


def test_research_logging_requires_consent(client):
    ev = {"session_id": "abcdefgh-1234", "event_type": "rule_edited", "payload": {"x": 1}}
    assert client.post("/api/research/events", json=ev).json()["stored"] is False
    client.put("/api/settings/research", json={"consent": True})
    assert client.post("/api/research/events", json=ev).json()["stored"] is True
    exp = client.get("/api/research/export").json()
    assert exp[0]["participant"] != "abcdefgh-1234"  # pseudonymised
    assert client.delete("/api/research/events").json()["deleted"] == 1
    client.put("/api/settings/research", json={"consent": False})


def test_data_sources_are_isolated_and_switchable(client):
    from datetime import date

    from app.models import Company, FinancialStatement

    # before any real data: switching is refused
    assert client.put("/api/data/source", json={"source": "finmind"}).status_code == 409
    with db.SessionLocal() as s:
        s.add(Company(code="9901", name="真實測試", industry="半導體業", market="上市", is_simulated=False,
                      data_source="finmind"))
        s.add(FinancialStatement(company_code="9901", period_type="annual", fiscal_year=2025, fiscal_quarter=0,
                                 period_end=date(2025, 12, 31), data_source="finmind", is_simulated=False,
                                 revenue=100.0, net_income=10.0))
        s.commit()
    # still on simulated data: the real company is not mixed into the dataset
    d = client.get("/api/meta/dataset").json()
    assert d["source"] == "simulated" and d["company_count"] == 63
    src = client.get("/api/data/sources").json()
    assert {x["key"]: x["company_count"] for x in src["sources"]} == {"simulated": 63, "finmind": 1}

    assert client.put("/api/data/source", json={"source": "finmind"}).status_code == 200
    d = client.get("/api/meta/dataset").json()
    assert d["source"] == "finmind" and d["is_simulated"] is False and d["company_count"] == 1
    assert d["source_label"].startswith("FinMind")
    assert client.put("/api/data/source", json={"source": "nope"}).status_code == 422
    assert client.put("/api/data/source", json={"source": "simulated"}).status_code == 200
    assert client.get("/api/meta/dataset").json()["company_count"] == 63


def test_pnl_needs_real_prices_and_validates(client, monkeypatch):
    from app.api import companies as api_companies

    code = client.get("/api/companies").json()["companies"][0]["code"]
    r = client.get(f"/api/companies/{code}/pnl", params={"buy": "2024-01-02", "amount": 100000})
    assert r.status_code == 409 and "模擬資料" in r.json()["detail"]  # simulated data never gets a P&L

    prices = [{"date": "2024-01-02", "close": 100.0}, {"date": "2025-01-02", "close": 120.0}]
    monkeypatch.setattr(api_companies, "_market_rows", lambda c, fresh=False: (prices, []))
    assert client.put("/api/data/source", json={"source": "finmind"}).status_code == 200
    try:
        r = client.get("/api/companies/9901/pnl", params={"buy": "2024-01-02", "shares": 1000, "fees": False})
        assert r.status_code == 200
        d = r.json()
        assert d["pnl"] == 20000 and d["is_simulated"] is False and d["company"]["code"] == "9901"
        bad = client.get("/api/companies/9901/pnl", params={"buy": "2025-06-01", "shares": 10})
        assert bad.status_code == 422 and "晚於最後一筆" in bad.json()["detail"]
    finally:
        client.put("/api/data/source", json={"source": "simulated"})


def test_paper_trading_buy_now_check_later(client, monkeypatch):
    from app.api import companies as api_companies

    assert client.get("/api/paper/trades").status_code == 409  # simulated data: no paper trading
    prices = [{"date": "2024-01-02", "close": 100.0}]  # "today" is the last close; the list grows as time passes
    calls = []
    monkeypatch.setattr(api_companies, "_market_rows", lambda c, fresh=False: (calls.append(fresh), (list(prices), []))[1])
    assert client.put("/api/data/source", json={"source": "finmind"}).status_code == 200
    try:
        body = {"code": "9901", "amount": 10_000, "include_fees": False}
        pv = client.post("/api/paper/trades", json={**body, "preview": True}).json()
        assert pv["saved"] is False and pv["order"]["date"] == "2024-01-02" and pv["order"]["shares"] == 100
        assert calls[-1] is True  # a buy refreshes prices first
        assert client.get("/api/paper/trades").json()["trades"] == []  # a preview saves nothing

        a = client.post("/api/paper/trades", json=body).json()["trade"]
        b = client.post("/api/paper/trades", json={**body, "shares": 50, "amount": None}).json()["trade"]
        assert a["status"] == "open" and a["pnl"] == 0 and a["holding_days"] == 0  # just bought, no fees here
        assert a["source"] is None
        fee_body = {**body, "include_fees": True, "amount": None, "shares": 1000}
        f = client.post("/api/paper/trades", json=fee_body).json()["trade"]
        # bought just now: only the buy fee actually paid; selling costs wait for a sale
        assert f["pnl"] == -f["buy"]["fee"] == -142
        assert f["if_sold"]["pnl"] == -(142 + 142 + 300) and f["if_sold"]["tax"] == 300
        assert client.delete(f"/api/paper/trades/{f['id']}").status_code == 204

        sid = client.get("/api/strategies").json()["strategies"][0]["id"]
        run = client.post(f"/api/strategies/{sid}/run").json()  # a run on the (patched) FinMind dataset
        hit = next(x for x in client.get(f"/api/runs/{run['id']}").json()["results"] if x["code"] == "9901")
        c = client.post("/api/paper/trades", json={**body, "run_id": run["id"]}).json()["trade"]
        assert c["source"]["run_id"] == run["id"] and c["source"]["classification"] == hit["classification"]
        assert c["source"]["score"] == hit["score"] and c["source"]["strategy_name"]
        assert client.post("/api/paper/trades", json={**body, "run_id": 999999}).status_code == 404
        assert client.delete(f"/api/paper/trades/{c['id']}").status_code == 204

        prices.append({"date": "2024-06-03", "close": 80.0})  # later: come back and look
        s = client.post(f"/api/paper/trades/{b['id']}/sell").json()["trade"]
        assert s["status"] == "closed" and s["sell"]["date"] == "2024-06-03" and s["pnl"] == -1000
        assert client.post(f"/api/paper/trades/{b['id']}/sell").status_code == 409

        prices.append({"date": "2025-01-02", "close": 120.0})  # even later
        t = client.get("/api/paper/trades").json()
        assert next(x for x in t["trades"] if x["id"] == a["id"])["pnl"] == 2000
        tt = t["totals"]
        assert (tt["open_count"], tt["closed_count"]) == (1, 1)
        assert tt["unrealized_pnl"] == 2000 and tt["realized_pnl"] == -1000 and tt["pnl"] == 1000
        assert tt["cost"] == 15_000 and tt["open_value"] == 12_000 and tt["as_of"] == "2025-01-02"

        d = client.get(f"/api/paper/trades/{a['id']}").json()
        assert d["is_simulated"] is False and d["series"] and d["company"]["code"] == "9901"
        assert client.get(f"/api/paper/trades/{b['id']}").json()["sell"]["date"] == "2024-06-03"  # sale is fixed

        assert client.post("/api/paper/trades", json={**body, "amount": 1}).status_code == 422
        assert client.post(f"/api/paper/trades/{b['id']}/reopen").status_code == 200
        for x in (a, b):
            assert client.delete(f"/api/paper/trades/{x['id']}").status_code == 204
        assert client.get("/api/paper/trades").json()["trades"] == []
    finally:
        client.put("/api/data/source", json={"source": "simulated"})


def test_research_lab_needs_real_data_and_records_experiments(client):
    from app.lab import jobs

    body = {"kind": "conditions", "name": "API 測試", "params": {"strategy": {"definition": DEF}}}
    r = client.post("/api/lab/experiments", json=body)
    assert r.status_code == 409 and "模擬資料" in r.json()["detail"]  # never on simulated data
    assert client.get("/api/lab/meta").json()["real_data"] is False
    assert client.put("/api/data/source", json={"source": "finmind"}).status_code == 200
    try:
        bad = client.post("/api/lab/experiments", json={**body, "params": {"strategy": {"baseline": "piotroski"}}})
        assert bad.status_code == 422  # condition experiments need an editable strategy
        r = client.post("/api/lab/experiments", json=body)
        assert r.status_code == 202
        j = jobs.wait(r.json()["job_id"], timeout=30)
        assert j["status"] == "done", j.get("error")
        eid = j["experiment_id"]
        e = client.get(f"/api/lab/experiments/{eid}").json()
        assert e["kind"] == "conditions" and e["name"] == "API 測試"
        assert e["params"]["strategy"]["definition"] == DEF  # full settings stored for re-running
        assert e["meta"]["data_source"] == "finmind" and e["result"]["variants"][0]["key"] == "base"
        assert any(x["id"] == eid for x in client.get("/api/lab/experiments").json()["experiments"])
        md = client.get(f"/api/lab/experiments/{eid}/export", params={"format": "md"}).text
        assert "API 測試" in md and "因果" in md
        csv = client.get(f"/api/lab/experiments/{eid}/export", params={"format": "csv"})
        assert csv.status_code == 200 and csv.text.startswith("﻿")
        assert client.get(f"/api/lab/experiments/{eid}/export", params={"format": "xml"}).status_code == 422
        assert client.delete(f"/api/lab/experiments/{eid}").status_code == 204
        assert client.get(f"/api/lab/experiments/{eid}").status_code == 404
        assert client.get("/api/lab/jobs/nope").status_code == 404
    finally:
        client.put("/api/data/source", json={"source": "simulated"})


def test_industry_meta_preferences_and_study_flow(client):
    from app.lab import jobs

    m = client.get("/api/lab/industry/meta").json()
    lib = {x["key"]: x for x in m["metric_library"]}
    assert lib["debt_ratio"]["direction"] == "none" and lib["pe"]["direction"] == "asc"
    assert lib["rd_ratio"]["data_status"] == "unsupported"
    # generic defaults: no research case (industries, strategies, indicators) is built in
    assert m["defaults"]["industries"] == [] and m["defaults"]["strategies"] == []
    assert m["defaults"]["common_metrics"] == [] and m["defaults"]["comparison_mode"] == "default"
    assert "common_strategy_ids" not in m["defaults"]
    # preferences: every change is a new version; restoring the default is a new version too
    v0 = client.get("/api/lab/metric-preferences").json()["version"]
    assert client.post("/api/lab/metric-preferences", json={"metric": "debt_ratio", "direction": "range",
                                                             "range": [60, 20]}).status_code == 422
    s1 = client.post("/api/lab/metric-preferences", json={"metric": "debt_ratio", "direction": "asc"}).json()
    assert s1["version"] == v0 + 1 and s1["overrides"]["debt_ratio"]["direction"] == "asc"
    s2 = client.post("/api/lab/metric-preferences", json={"metric": "debt_ratio", "direction": None}).json()
    assert s2["version"] == v0 + 2 and "debt_ratio" not in s2["overrides"]
    assert len(client.get("/api/lab/metric-preferences").json()["history"]) >= 2

    period = [{"start": "2026-04-01", "end": "2026-12-01"}]  # the test DB holds FY2025 real data only
    assert client.put("/api/data/source", json={"source": "finmind"}).status_code == 200
    try:
        from datetime import date

        from app.models import Company, FinancialStatement
        with db.SessionLocal() as s_:  # a company imported after the classification was first written
            s_.add(Company(code="9902", name="真實測試二", industry="鋼鐵工業", market="上市", is_simulated=False,
                           data_source="finmind"))
            s_.add(FinancialStatement(company_code="9902", period_type="annual", fiscal_year=2025, fiscal_quarter=0,
                                      period_end=date(2025, 12, 31), data_source="finmind", is_simulated=False,
                                      revenue=80.0, net_income=4.0))
            s_.commit()
        invalidate_dataset()
        cls = client.get("/api/lab/industry/classification").json()
        assert any(c["code"] == "9902" and c["research_industry"] == "tw:鋼鐵工業" for c in cls["companies"])
        have = [i["key"] for i in cls["industries"] if i["count"]]
        assert have and all(k in ("semi_mfg", "ic_design", "semi_pkg", "food") or k.startswith("tw:") for k in have)
        study_inds = list(dict.fromkeys([have[0], "food"]))  # one populated group plus a possibly empty one
        bad = client.post("/api/lab/experiments", json={"kind": "industry", "params": {
            "periods": period, "selection": {"mode": "full"}}})
        assert bad.status_code == 422
        bad2 = client.post("/api/lab/experiments", json={"kind": "industry", "params": {
            "periods": period, "strategies": [{"baseline": "metric:roe:desc"}]}})
        assert bad2.status_code == 422
        r = client.post("/api/lab/experiments", json={"kind": "industry", "name": "產業研究測試", "params": {
            "periods": period, "strategies": [{"baseline": "piotroski"}], "industries": study_inds,
            "selection": {"mode": "top_pct", "top_pct": 20}}})
        assert r.status_code == 202, r.text
        j = jobs.wait(r.json()["job_id"], timeout=60)
        assert j["status"] == "done", j.get("error")
        eid = j["experiment_id"]
        e = client.get(f"/api/lab/experiments/{eid}").json()
        assert e["kind"] == "industry" and "panel" not in e["result"]
        assert e["meta"]["metric_settings"]["config_version"] == "research-defaults-2026-12-13.2"
        assert e["meta"]["comparison_mode"] == "unified"          # params without a mode keep the old behaviour
        assert e["meta"]["classification"]["version"].startswith("industry-v2")
        assert set(e["tables"]) >= {"matrix", "effectiveness", "quintiles", "portfolio", "conditions", "coverage"}
        long = client.get(f"/api/lab/experiments/{eid}/export", params={"format": "panel"})
        assert long.status_code == 200 and long.text.startswith("experiment_id,period_start")
        cols = client.get(f"/api/lab/experiments/{eid}/export", params={"format": "panel_columns"}).text
        assert "industry_pct_rank" in cols and "#note" in cols
        q = client.get(f"/api/lab/experiments/{eid}/export", params={"format": "csv", "table": "quintiles"})
        assert q.status_code == 200 and not q.text.startswith("﻿")
        assert "產業 × 策略矩陣" in client.get(f"/api/lab/experiments/{eid}/export", params={"format": "md"}).text
        client.delete(f"/api/lab/experiments/{eid}")

        # a new rule strategy that has nothing to do with A–E: settings, mode A / B, condition analysis
        sid = client.post("/api/strategies", json={"name": "通用測試策略", "description": "", "definition": DEF}).json()["id"]
        st = client.get("/api/lab/research-settings").json()
        mine = next(x for x in st["strategies"] if x["id"] == sid)
        assert mine["selection"]["mode"] == "full" and mine["selection"]["origin"] == "strategy"
        assert st["piotroski"]["selection"] == {**st["piotroski"]["selection"], "mode": "threshold", "threshold": 8}
        bad3 = client.post("/api/lab/research-settings", json={"key": "piotroski", "selection": {"mode": "pass"}})
        assert bad3.status_code == 422
        v_before = st["version"]
        roic0 = next(x for x in st["metrics"] if x["key"] == "roic")["selection"]
        cap0 = next(x for x in st["metrics"] if x["key"] == "capex_to_revenue")["selection"]
        assert roic0["mode"] == "top_pct" and roic0["top_pct"] == 20 and roic0["origin"] == "system"
        assert cap0["mode"] == "none"
        # the custom strategy's own default: Top 10 (saved, versioned)
        st2 = client.post("/api/lab/research-settings", json={"key": f"strategy:{sid}", "selection": {
            "mode": "top_n", "top_n": 10}}).json()
        assert st2["version"] == v_before + 1
        assert next(x for x in st2["strategies"] if x["id"] == sid)["selection"]["top_n"] == 10
        base = {"periods": period, "industries": study_inds, "common_metrics": ["roic", "capex_to_revenue"],
                "strategies": [{"strategy_id": sid}, {"baseline": "piotroski"}], "conditions_strategy": sid,
                "common_sample": False}
        runs = {}
        for mode in ("default", "unified"):
            r = client.post("/api/lab/experiments", json={"kind": "industry", "params": {
                **base, "comparison_mode": mode, "selection": {"mode": "top_n", "top_n": 3}}})
            assert r.status_code == 202, r.text
            j = jobs.wait(r.json()["job_id"], timeout=60)
            assert j["status"] == "done", j.get("error")
            runs[mode] = client.get(f"/api/lab/experiments/{j['experiment_id']}").json()
        a, b = runs["default"]["result"]["items"], runs["unified"]["result"]["items"]
        sk = f"s{sid}"
        # mode A: four items in one experiment, each with its own rule
        assert a["piotroski"]["selection"]["mode"] == "threshold" and a["piotroski"]["selection"]["threshold"] == 8
        assert a["metric:roic"]["selection"]["mode"] == "top_pct" and a["metric:roic"]["selection"]["top_pct"] == 20
        assert a[sk]["selection"]["mode"] == "top_n" and a[sk]["selection"]["top_n"] == 10
        assert a["metric:capex_to_revenue"]["selects"] is False
        assert not any(a[k]["overridden"] for k in (sk, "piotroski", "metric:roic", "metric:capex_to_revenue"))

        for per in runs["default"]["result"]["periods"]:
            for ind in per["industries"].values():
                its = ind["items"]
                pr, rc, sp = its["piotroski"].get("portfolio"), its["metric:roic"].get("portfolio"), its[sk].get("portfolio")
                assert its["metric:capex_to_revenue"]["portfolio"]["status"] == "no_selection_rule"
                cap = its["metric:capex_to_revenue"]
                if cap["status"] == "ok":                       # statistics still run for a no-selection metric
                    assert "own" in cap and "quintiles" in cap
                if rc and rc.get("pool"):
                    assert rc["selected"] == min(rc["pool"], max(1, math.ceil(rc["pool"] * 0.2)))
                    assert rc["target"] == max(1, math.ceil(rc["pool"] * 0.2))
                if sp and sp.get("pool"):
                    assert sp["target"] == 10 and sp["selected"] == min(10, sp["pool"])
                if pr and pr.get("pool"):
                    assert pr["target"] is None and pr["selected"] <= pr["pool"]
        # per-company evidence from the long panel: every chosen Piotroski company has F >= 8
        panel = list(csv.DictReader(io.StringIO(client.get(
            f"/api/lab/experiments/{runs['default']['id']}/export", params={"format": "panel"}).text)))
        pio = [r for r in panel if r["item_key"] == "piotroski"]
        assert pio and all(float(r["value"]) >= 8 for r in pio if r["selected"] in ("1", "True", "true"))
        assert all(float(r["value"]) < 8 for r in pio if r["selected"] in ("0", "False", "false") and r["value"])
        assert all(r["selected"] == "" for r in panel if r["item_key"] == "metric:capex_to_revenue")
        # mode B: unified Top 3 overrides the rankable items only; defaults recorded, not changed
        for k in (sk, "piotroski", "metric:roic"):
            assert b[k]["selection"]["mode"] == "top_n" and b[k]["selection"]["top_n"] == 3 and b[k]["overridden"]
        assert b["metric:roic"]["selection_default"]["top_pct"] == 20 and b[sk]["selection_default"]["top_n"] == 10
        assert b["metric:capex_to_revenue"]["selects"] is False
        for per in runs["unified"]["result"]["periods"]:
            for ind in per["industries"].values():
                for k in (sk, "piotroski", "metric:roic"):
                    pf = ind["items"][k].get("portfolio")
                    if pf and pf.get("pool"):
                        assert pf["target"] == 3 and pf["selected"] == min(3, pf["pool"])
        # the unified run did not change the saved settings
        after = client.get("/api/lab/research-settings").json()
        assert after["version"] == st2["version"]
        assert next(x for x in after["strategies"] if x["id"] == sid)["selection"]["top_n"] == 10
        assert next(x for x in after["metrics"] if x["key"] == "roic")["selection"] == roic0
        assert after["piotroski"]["selection"]["threshold"] == 8
        # condition analysis on an arbitrary rule strategy, recorded by item key, never by name
        assert runs["default"]["meta"]["comparison_mode"] == "default"
        # templates: saved, reloaded, edited, deleted; a study works without any template
        tp = client.post("/api/lab/templates", json={"name": "測試範本", "params": {**base, "comparison_mode": "default"}})
        assert tp.status_code == 201, tp.text
        tid = tp.json()["id"]
        assert any(t["id"] == tid for t in client.get("/api/lab/templates").json())
        assert client.put(f"/api/lab/templates/{tid}", json={"name": "改名", "params": {**base, "industries": [have[0]]}}
                          ).json()["params"]["industries"] == [have[0]]
        assert client.post("/api/lab/templates", json={"name": "壞範本", "params": {"industries": []}}).status_code == 422
        client.delete(f"/api/lab/templates/{tid}")
        assert all(t["id"] != tid for t in client.get("/api/lab/templates").json())
        reset = client.post("/api/lab/research-settings", json={"key": f"strategy:{sid}", "reset": True}).json()
        assert next(x for x in reset["strategies"] if x["id"] == sid)["selection"]["mode"] == "full"
        assert reset["version"] == st2["version"] + 1
    finally:
        client.put("/api/data/source", json={"source": "simulated"})


def test_derive_strategy_keeps_parent_reference_and_definition(client):
    base = client.post("/api/strategies", json={"name": "原始", "description": "d", "definition": DEF}).json()
    r = client.post(f"/api/strategies/{base['id']}/derive", json={
        "name": "原始－衍生版", "research_industries": ["food"], "hypothesis": "假設", "reason": "原因"})
    assert r.status_code == 201
    d = r.json()
    assert d["research"]["parent_id"] == base["id"] and d["research"]["parent_version"] == 1
    assert d["research"]["exploratory"] is True and d["definition"] == base["definition"]
    assert d["research"]["research_industry_names"] == ["食品工業"] and "衍生自" in d["research"]["source"]
    assert client.get(f"/api/strategies/{base['id']}").json()["research"] is None      # original untouched
    assert client.post(f"/api/strategies/{base['id']}/derive", json={"name": "x", "research_industries": ["bank"]}).status_code == 422
    u = client.put(f"/api/strategies/{d['id']}/research", json={"reason": "新原因", "source": "自己的假設"}).json()
    assert u["research"]["reason"] == "新原因" and u["research"]["hypothesis"] == "假設"
    assert u["research"]["source"] == "自己的假設"
