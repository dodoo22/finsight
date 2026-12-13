"""Company-level selection detail and the company × item matrix of an industry study (read from stored results)."""

import csv
import io
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import db
from app.indicators.dataset import invalidate_dataset
from app.lab import industry, industry_detail
from app.models import Experiment
from tests.test_research_settings import DEFN, ds  # noqa: F401  (fixture)

A, B = "tw:鋼鐵工業", "tw:水泥工業"


def _study(ds):  # noqa: F811
    items = {
        "s99": industry.Item("s99", "通用測試策略", "rules", DEFN, strategy_id=99, version=1),
        "metric:gross_margin": industry.Item("metric:gross_margin", "毛利率", "metric", metric="gross_margin",
                                             direction="desc"),
        "metric:roe": industry.Item("metric:roe", "ROE", "metric", metric="roe", direction="desc"),
        "metric:debt_ratio": industry.Item("metric:debt_ratio", "負債比率", "metric", metric="debt_ratio",
                                           direction="none"),
    }
    spec = {"s99": {"mode": "pass"}, "metric:gross_margin": {"mode": "threshold", "threshold": 1000},  # nobody
            "metric:roe": {"mode": "top_pct", "top_pct": 20}, "metric:debt_ratio": {"mode": "none"}}
    for k, it in items.items():
        it.selection_default = spec[k]
        it.selection = spec[k] if spec[k]["mode"] != "none" else None
    codes = {A: [f"X{i}" for i in range(10)], B: [f"X{i}" for i in range(10, 20)]}
    p = industry.StudyParams(industries=[A, B], codes=codes, periods=[(date(2023, 7, 1), date(2024, 6, 30))],
                             items=items, per_industry={A: list(items), B: ["s99", "metric:gross_margin", "metric:roe"]},
                             common_sample=True)
    return json.loads(json.dumps(industry.run(ds, p), default=str))   # as stored in the experiments table


def test_detail_matches_the_stored_portfolio(ds):  # noqa: F811
    r = _study(ds)
    per = r["periods"][0]["start"]
    for ind in (A, B):
        for k in r["periods"][0]["industries"][ind]["items"]:
            d = industry_detail.selection_detail(r, per, ind, k, "all")
            pf = r["periods"][0]["industries"][ind]["items"][k].get("portfolio") or {}
            sm = d["summary"]
            assert sm["consistent"], (ind, k, sm)
            if sm["selects"]:
                assert sm["selected"] == pf["selected"] and sm["in_backtest"] == pf["invested_count"]
                assert sorted(x["code"] for x in d["rows"] if x["status"] == "selected") == sorted(pf["codes"])
    roe = industry_detail.selection_detail(r, per, B, "metric:roe", "selected")
    assert len(roe["rows"]) == 2 and all(x["status"] == "selected" and x["in_backtest"] for x in roe["rows"])  # ⌈20%×10⌉
    assert [x["rank"] for x in sorted(roe["rows"], key=lambda x: x["rank"])] == [1, 2]


def test_zero_selection_stats_only_and_not_applicable(ds):  # noqa: F811
    r = _study(ds)
    per = r["periods"][0]["start"]
    zero = industry_detail.selection_detail(r, per, A, "metric:gross_margin", "all")
    assert zero["summary"]["selected"] == 0 and zero["summary"]["consistent"]
    assert all(x["status"] == "not_selected" and "未達本次選股規則" in x["reason"] for x in zero["rows"])
    assert industry_detail.selection_detail(r, per, A, "metric:gross_margin", "selected")["rows"] == []
    stats = industry_detail.selection_detail(r, per, A, "metric:debt_ratio", "all")
    assert stats["summary"]["selects"] is False
    assert {x["status"] for x in stats["rows"]} == {"stats_only"} and all(x["rank"] is None for x in stats["rows"])
    na = industry_detail.selection_detail(r, per, B, "metric:debt_ratio", "all")
    assert na["not_applicable"] and na["rows"] == []
    rules = industry_detail.selection_detail(r, per, A, "s99", "all")
    failed = [x for x in rules["rows"] if x["status"] == "not_selected"]
    assert failed and all("硬性條件" in x["reason"] for x in failed)       # X0..X4: gross margin < 25


def test_matrix_statuses_and_counts(ds):  # noqa: F811
    r = _study(ds)
    per = r["periods"][0]["start"]
    m = industry_detail.selection_matrix(r, per, B)
    cols = {c["key"]: c for c in m["items"]}
    assert cols["metric:debt_ratio"]["applicable"] is False
    assert all(row["cells"]["metric:debt_ratio"]["status"] == "not_applicable" for row in m["rows"])
    for k, c in cols.items():
        if c["applicable"] and c["portfolio_selected"] is not None:
            assert c["matrix_selected"] == c["portfolio_selected"], k
    for row in m["rows"]:
        assert row["n_selected"] == sum(v["status"] == "selected" for v in row["cells"].values())
    ma = industry_detail.selection_matrix(r, per, A)
    only = industry_detail.selection_matrix(r, per, A, only_selected=True)
    assert only["rows"] and all(x["n_selected"] >= 1 for x in only["rows"]) and len(only["rows"]) < len(ma["rows"])
    assert {row["cells"]["metric:debt_ratio"]["status"] for row in ma["rows"]} == {"stats_only"}


def test_old_experiments_report_missing_fields_instead_of_recomputing(ds):  # noqa: F811
    r = _study(ds)
    per = r["periods"][0]["start"]
    cols = r["panel"]["columns"]
    j = cols.index("selected")
    old = {**r, "panel": {"columns": [c for c in cols if c != "selected"],
                          "rows": [row[:j] + row[j + 1:] for row in r["panel"]["rows"]]}}
    d = industry_detail.selection_detail(old, per, A, "metric:roe", "all")
    assert d["missing_fields"] == ["selected"] and d["rows"] == []
    no_panel = {k: v for k, v in r.items() if k != "panel"}
    assert industry_detail.selection_matrix(no_panel, per, A)["missing_fields"] == ["panel（逐家資料）"]
    # an older panel without selection_rule still works: the rule comes from the stored portfolio
    k = cols.index("selection_rule")
    older = {**r, "panel": {"columns": [c for c in cols if c != "selection_rule"],
                            "rows": [row[:k] + row[k + 1:] for row in r["panel"]["rows"]]}}
    d = industry_detail.selection_detail(older, per, A, "metric:roe", "all")
    assert not d["missing_fields"] and d["rule"] and d["summary"]["consistent"]


@pytest.fixture
def client(tmp_path):
    db.configure(f"sqlite:///{tmp_path / 'detail.db'}")
    invalidate_dataset()
    from app.main import app

    with TestClient(app) as c:
        yield c
    invalidate_dataset()


def test_api_detail_matrix_and_csv(client, ds):  # noqa: F811
    r = _study(ds)
    per = r["periods"][0]["start"]
    with db.SessionLocal() as s:
        e = Experiment(kind="industry", name="明細測試", params={}, meta={}, summary={}, result=r)
        s.add(e)
        s.commit()
        eid = e.id
    base = f"/api/lab/experiments/{eid}/industry"
    d = client.get(f"{base}/selection", params={"period": per, "industry": B, "item": "metric:roe"}).json()
    assert d["summary"]["selected"] == 2 and len(d["rows"]) == 2
    allrows = client.get(f"{base}/selection", params={"period": per, "industry": B, "item": "metric:roe",
                                                      "scope": "all"}).json()
    assert len(allrows["rows"]) == 10
    t = client.get(f"{base}/selection", params={"period": per, "industry": B, "item": "metric:roe", "scope": "all",
                                                "format": "csv"})
    assert t.status_code == 200 and "attachment" in t.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(t.text)))
    assert len(rows) == 10 and {"code", "value", "rank", "selected", "in_backtest", "reason"} <= set(rows[0])
    mx = client.get(f"{base}/selection-matrix", params={"period": per, "industry": A, "format": "csv"})
    mrows = list(csv.DictReader(io.StringIO(mx.text)))
    assert len(mrows) == 10 and mrows[0]["metric:debt_ratio"] == "stats_only"
    assert client.get(f"{base}/selection", params={"period": "1999-01-01", "industry": A, "item": "s99"}).status_code == 404
    with db.SessionLocal() as s:
        other = Experiment(kind="compare", name="x", params={}, meta={}, summary={}, result={})
        s.add(other)
        s.commit()
        oid = other.id
    assert client.get(f"/api/lab/experiments/{oid}/industry/selection-matrix",
                      params={"period": per, "industry": A}).status_code == 422
    assert client.get(f"/api/lab/experiments/{eid}/export", params={"format": "panel"}).status_code == 200
