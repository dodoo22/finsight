from app.llm.intent import build_response
from app.llm.demo_parser import demo_parse

AVAIL = {"annual": 7, "quarterly": 11}


def parse(text):
    return build_response(demo_parse(text), AVAIL, "demo", None)


def test_examples_from_brief_produce_valid_nodes():
    out = parse("找出近五年營收持續成長的企業。ROE 必須大於 15%，且不能單純依靠高財務槓桿。營業現金流應持續為正。"
                "公司負債比率不能高於同產業平均。近三年毛利率不能持續下降。本益比不能明顯高於自身歷史水準。"
                "排除獲利主要來自一次性業外收益的企業。")
    assert out["mode"] == "demo" and out["requires_confirmation"]
    kinds = [(n.get("kind"), (n.get("left") or {}).get("metric")) for n in out["nodes"]]
    assert ("trend", "revenue") in kinds
    assert ("compare", "roe") in kinds
    assert ("compare", "operating_cash_flow") in kinds
    assert ("compare", "debt_ratio") in kinds
    neg = [n for n in out["nodes"] if n["kind"] == "group"]
    assert neg and neg[0]["negate"] is True
    qs = " ".join(q["question"] for q in out["clarifications"])
    assert "槓桿" in qs and "明顯" in qs and "業外" in qs
    for q in out["clarifications"]:
        assert all(o["nodes"] for o in q["options"]), q["question"]
    roe = next(n for n in out["nodes"] if (n.get("left") or {}).get("metric") == "roe")
    assert roe["right"]["value"] == 15 and roe["operator"] == ">"


def test_ambiguous_stable_growth_asks_instead_of_deciding():
    out = parse("我想找營收穩定成長的公司")
    assert out["nodes"] == []
    assert len(out["clarifications"]) == 1 and len(out["clarifications"][0]["options"]) == 3


def test_unparseable_sentence_reported():
    out = parse("董事長要很帥")
    assert out["nodes"] == [] and out["unsupported"]


def test_soft_preference_keyword():
    out = parse("殖利率最好高於 4%")
    n = out["nodes"][0]
    assert n["type"] == "soft" and n["left"]["metric"] == "dividend_yield" and n["right"]["value"] == 4
