"""Research sub-industries for the industry study (半導體製造 / IC 設計 / 食品工業).

The listed-company industry category (``companies.industry``, TWSE/TPEx via FinMind ``TaiwanStockInfo``) puts
wafer makers and IC designers together in 半導體業, so the study adds a separate, versioned research
classification instead of changing that column:

* 半導體製造 (``semi_mfg``): listed under TPEx 產業價值鏈資訊平台 node D300「IC/晶圓製造」(sub-chains 晶圓製造,
  DRAM製造, 其他IC/二極體製造) and **not** under D100「IC設計」, and in 半導體業.
* IC 設計 (``ic_design``): listed under D100「IC設計」 and **not** under D300, and in 半導體業.
* 食品工業 (``food``): the official industry category 食品工業.

Mutually exclusive by construction: a company under both D100 and D300 is *unclassified* (not guessed);
packaging & testing (D900), equipment (D400/D600), materials, distribution (DB00) and IP / design services
(DC00) are *excluded*; a company the platform lists under D100/D300 whose official category is not 半導體業
is *unclassified*. Names are never used to classify.

Limitation: the platform publishes the current chain only, so every period of a study uses today's
classification (no point-in-time classification).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Company, ResearchClassification

SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "research" / "tpex_ic_D000_2026-12-13.json"
VERSION = "industry-v1-2026-12-13"
INDUSTRIES = {
    "semi_mfg": {"name": "半導體製造", "raw": "半導體業",
                 "definition": "櫃買中心產業價值鏈「IC/晶圓製造」（晶圓製造、DRAM製造、其他IC/二極體製造），"
                               "且未同時列於「IC設計」；官方產業別為半導體業。不含封裝測試、設備、材料、通路。"},
    "ic_design": {"name": "IC 設計", "raw": "半導體業",
                  "definition": "櫃買中心產業價值鏈「IC設計」（各子類 IC），且未同時列於「IC/晶圓製造」；官方產業別為半導體業。"
                                "不含 IP 設計／IC 設計代工服務。"},
    "food": {"name": "食品工業", "raw": "食品工業",
             "definition": "證交所／櫃買中心官方產業別「食品工業」（FinMind TaiwanStockInfo）。"},
}
ORDER = ["semi_mfg", "ic_design", "food"]
LIMITATIONS = [
    "研究次產業採目前的分類（櫃買中心產業價值鏈資訊平台 2026-12-13 讀取、官方產業別為 FinMind 目前資料），"
    "沒有歷史時點分類；過去曾轉型或改列的企業，歷史期間仍以現行分類歸屬。",
    "同時列於 IC 設計與 IC/晶圓製造的企業標記為未分類，不納入任一組；不依公司名稱推測分類。",
]
FOOD_SOURCE = "證交所／櫃買中心官方產業別（FinMind TaiwanStockInfo industry_category）"


def _snapshot(path: Path = SNAPSHOT) -> dict:
    return json.loads(path.read_text())


def _memberships(snap: dict) -> dict[str, list[dict]]:
    """code -> [{node, title}] over every node / sub-chain of the value chain."""
    out: dict[str, list[dict]] = {}
    for nid, n in snap["nodes"].items():
        groups = n.get("subchains") or [{"node": nid, "title": n["title"], "companies": n.get("companies", [])}]
        for g in groups:
            for c in g["companies"]:
                out.setdefault(c["code"], []).append({"node": g["node"], "parent": nid,
                                                      "title": f"{n['title']}／{g['title']}" if g["node"] != nid else n["title"]})
    return out


def classify(companies: list[tuple[str, str, str]], snap: dict) -> list[dict]:
    """companies: (code, name, official industry). Returns one row per relevant company."""
    mem = _memberships(snap)
    retrieved = date.fromisoformat(snap["retrieved"])
    rows = []
    for code, name, industry in companies:
        nodes = mem.get(code, [])
        parents = {m["parent"] for m in nodes}
        in_design, in_mfg = "D100" in parents, "D300" in parents
        base = {"code": code, "name": name, "raw_industry": industry, "source_nodes": nodes, "valid_from": retrieved}
        if industry == "食品工業":
            rows.append({**base, "research_industry": "food", "status": "classified", "source": FOOD_SOURCE,
                         "source_url": "", "rule": "官方產業別為食品工業", "note": "", "valid_from": None})
            continue
        if industry != "半導體業" and not (in_design or in_mfg):
            continue
        src = {"source": snap["source"], "source_url": snap["url"]}
        if industry != "半導體業":
            rows.append({**base, **src, "research_industry": None, "status": "unclassified",
                         "rule": "列於 IC設計／IC/晶圓製造，但官方產業別不是半導體業",
                         "note": f"官方產業別：{industry}；平台節點：{'、'.join(m['title'] for m in nodes)}"})
        elif in_design and in_mfg:
            rows.append({**base, **src, "research_industry": None, "status": "unclassified",
                         "rule": "同時列於 IC設計 與 IC/晶圓製造（無法互斥歸類）",
                         "note": "、".join(m["title"] for m in nodes)})
        elif in_mfg:
            rows.append({**base, **src, "research_industry": "semi_mfg", "status": "classified",
                         "rule": "列於 IC/晶圓製造，未列於 IC設計", "note": "、".join(m["title"] for m in nodes)})
        elif in_design:
            rows.append({**base, **src, "research_industry": "ic_design", "status": "classified",
                         "rule": "列於 IC設計，未列於 IC/晶圓製造", "note": "、".join(m["title"] for m in nodes)})
        else:
            rows.append({**base, **src, "research_industry": None,
                         "status": "excluded" if nodes else "unclassified",
                         "rule": ("屬半導體產業鏈其他環節（封裝測試、設備、材料、通路、IP／設計服務等），不納入"
                                  if nodes else "半導體業，但產業價值鏈資訊平台未列出（無法確認）"),
                         "note": "、".join(m["title"] for m in nodes)})
    return rows


def ensure_loaded(session: Session, version: str = VERSION, path: Path = SNAPSHOT) -> int:
    """Write the classification of `version` once (idempotent). Rows of an existing version are never changed."""
    if session.scalar(select(func.count()).select_from(ResearchClassification)
                      .where(ResearchClassification.version == version)):
        return 0
    cos = session.execute(select(Company.code, Company.name, Company.industry)
                          .where(Company.data_source == "finmind")).all()
    if not cos:
        return 0
    rows = classify([tuple(c) for c in cos], _snapshot(path))
    for r in rows:
        session.add(ResearchClassification(version=version, **r))
    session.commit()
    return len(rows)


def mapping(session: Session, version: str = VERSION) -> dict[str, list[str]]:
    """research industry -> sorted company codes (classified only)."""
    ensure_loaded(session, version)
    out: dict[str, list[str]] = {k: [] for k in INDUSTRIES}
    for code, ind in session.execute(select(ResearchClassification.code, ResearchClassification.research_industry)
                                     .where(ResearchClassification.version == version,
                                            ResearchClassification.status == "classified")).all():
        if ind in out:
            out[ind].append(code)
    return {k: sorted(v) for k, v in out.items()}


def report(session: Session, version: str = VERSION) -> dict:
    ensure_loaded(session, version)
    rows = session.scalars(select(ResearchClassification).where(ResearchClassification.version == version)
                           .order_by(ResearchClassification.code)).all()
    counts = {k: sum(r.research_industry == k for r in rows) for k in INDUSTRIES}
    snap = _snapshot()
    return {"version": version, "industries": [{"key": k, **INDUSTRIES[k], "count": counts[k]} for k in ORDER],
            "sources": [{"name": snap["source"], "url": snap["url"], "retrieved": snap["retrieved"]},
                        {"name": FOOD_SOURCE, "url": "", "retrieved": None}],
            "status_counts": {s: sum(r.status == s for r in rows) for s in ("classified", "excluded", "unclassified")},
            "limitations": LIMITATIONS,
            "companies": [{"code": r.code, "name": r.name, "raw_industry": r.raw_industry,
                           "research_industry": r.research_industry, "status": r.status, "rule": r.rule,
                           "note": r.note} for r in rows]}
