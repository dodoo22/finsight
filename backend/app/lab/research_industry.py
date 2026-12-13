"""Research industries for the industry study.

Version 2 (``industry-v2-2026-12-13``) keeps the v1 groups unchanged (半導體製造 / IC 設計 / 食品工業), adds
IC 封裝測試 (TPEx node D900, same exclusivity rule) and makes every other official industry category its own
research industry (key ``tw:<official name>``). Version 1 rows stay in the table untouched.

The listed-company industry category (``companies.industry``, TWSE/TPEx via FinMind ``TaiwanStockInfo``) puts
wafer makers and IC designers together in 半導體業, so the study adds a separate, versioned research
classification instead of changing that column:

* 半導體製造 (``semi_mfg``): listed under TPEx 產業價值鏈資訊平台 node D300「IC/晶圓製造」(sub-chains 晶圓製造,
  DRAM製造, 其他IC/二極體製造) and **not** under D100「IC設計」, and in 半導體業.
* IC 設計 (``ic_design``): listed under D100「IC設計」 and **not** under D300, and in 半導體業.
* 食品工業 (``food``): the official industry category 食品工業.
* IC 封裝測試 (``semi_pkg``, v2): listed under D900「IC封裝測試」, not under D100 / D300, and in 半導體業.
* every other official category (v2): ``tw:<category>``. A company outside 半導體業 that the platform lists under
  an IC node follows its official category (the platform membership is kept in the note).

Mutually exclusive by construction: a company under both D100 and D300 is *unclassified* (not guessed);
packaging & testing (D900), equipment (D400/D600), materials, distribution (DB00) and IP / design services
(DC00) are *excluded*; a company the platform lists under D100/D300 whose official category is not 半導體業
is *unclassified* in v1 and follows its official category in v2. Names are never used to classify.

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
VERSION = "industry-v2-2026-12-13"
OFFICIAL_PREFIX = "tw:"
INDUSTRIES = {
    "semi_mfg": {"name": "半導體製造", "raw": "半導體業",
                 "definition": "櫃買中心產業價值鏈「IC/晶圓製造」（晶圓製造、DRAM製造、其他IC/二極體製造），"
                               "且未同時列於「IC設計」；官方產業別為半導體業。不含封裝測試、設備、材料、通路。"},
    "ic_design": {"name": "IC 設計", "raw": "半導體業",
                  "definition": "櫃買中心產業價值鏈「IC設計」（各子類 IC），且未同時列於「IC/晶圓製造」；官方產業別為半導體業。"
                                "不含 IP 設計／IC 設計代工服務。"},
    "semi_pkg": {"name": "IC 封裝測試", "raw": "半導體業",
                 "definition": "櫃買中心產業價值鏈「IC封裝測試」，且未同時列於「IC設計」或「IC/晶圓製造」；官方產業別為半導體業。"},
    "food": {"name": "食品工業", "raw": "食品工業",
             "definition": "證交所／櫃買中心官方產業別「食品工業」（FinMind TaiwanStockInfo）。"},
}
ORDER = ["semi_mfg", "ic_design", "food"]  # the default selection of a study
FIXED_ORDER = ["semi_mfg", "ic_design", "semi_pkg", "food"]
BROAD = {"其他", "其他電子業"}  # official catch-all categories: very heterogeneous


def official_key(industry: str) -> str:
    return "food" if industry == "食品工業" else OFFICIAL_PREFIX + industry


def info(key: str) -> dict:
    """Name and definition of a research industry key (fixed groups or ``tw:<official category>``)."""
    if key in INDUSTRIES:
        return INDUSTRIES[key]
    if key.startswith(OFFICIAL_PREFIX) and len(key) > len(OFFICIAL_PREFIX):
        name = key[len(OFFICIAL_PREFIX):]
        d = f"證交所／櫃買中心官方產業別「{name}」（FinMind TaiwanStockInfo）。"
        if name in BROAD:
            d += "此為綜合類別，組內企業業務差異大，產業內排名的解讀需特別小心。"
        return {"name": name, "raw": name, "definition": d}
    raise KeyError(key)


def is_key(key: str) -> bool:
    """Well-formed research-industry key (whether it has companies is checked against the classification)."""
    return key in INDUSTRIES or (key.startswith(OFFICIAL_PREFIX) and len(key) > len(OFFICIAL_PREFIX))
LIMITATIONS = [
    "研究次產業採目前的分類（櫃買中心產業價值鏈資訊平台 2026-12-13 讀取、官方產業別為 FinMind 目前資料），"
    "沒有歷史時點分類；過去曾轉型或改列的企業，歷史期間仍以現行分類歸屬。",
    "同時列於 IC 設計與 IC/晶圓製造的企業標記為未分類，不納入任一組；不依公司名稱推測分類。",
    "半導體業中屬設備、材料、通路、IP／設計服務等其他環節的企業不納入任何研究產業；"
    "其他產業直接採官方產業別（同一官方類別內業務仍可能差異很大，例如「其他」「其他電子業」）。",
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
        in_design, in_mfg, in_pkg = "D100" in parents, "D300" in parents, "D900" in parents
        base = {"code": code, "name": name, "raw_industry": industry, "source_nodes": nodes, "valid_from": retrieved}
        src = {"source": snap["source"], "source_url": snap["url"]}
        if industry != "半導體業":
            if not industry:
                rows.append({**base, "research_industry": None, "status": "unclassified", "source": FOOD_SOURCE,
                             "source_url": "", "rule": "沒有官方產業別", "note": "", "valid_from": None})
                continue
            ic_note = (f"產業價值鏈平台另列於：{'、'.join(m['title'] for m in nodes)}（不影響歸類）"
                       if in_design or in_mfg else "")
            rows.append({**base, "research_industry": official_key(industry), "status": "classified",
                         "source": FOOD_SOURCE, "source_url": "", "rule": f"官方產業別為{industry}",
                         "note": ic_note, "valid_from": None})
            continue
        if in_design and in_mfg:
            rows.append({**base, **src, "research_industry": None, "status": "unclassified",
                         "rule": "同時列於 IC設計 與 IC/晶圓製造（無法互斥歸類）",
                         "note": "、".join(m["title"] for m in nodes)})
        elif in_mfg:
            rows.append({**base, **src, "research_industry": "semi_mfg", "status": "classified",
                         "rule": "列於 IC/晶圓製造，未列於 IC設計", "note": "、".join(m["title"] for m in nodes)})
        elif in_design:
            rows.append({**base, **src, "research_industry": "ic_design", "status": "classified",
                         "rule": "列於 IC設計，未列於 IC/晶圓製造", "note": "、".join(m["title"] for m in nodes)})
        elif in_pkg:
            rows.append({**base, **src, "research_industry": "semi_pkg", "status": "classified",
                         "rule": "列於 IC封裝測試，未列於 IC設計 與 IC/晶圓製造", "note": "、".join(m["title"] for m in nodes)})
        else:
            rows.append({**base, **src, "research_industry": None,
                         "status": "excluded" if nodes else "unclassified",
                         "rule": ("屬半導體產業鏈其他環節（設備、材料、通路、IP／設計服務等），不納入"
                                  if nodes else "半導體業，但產業價值鏈資訊平台未列出（無法確認）"),
                         "note": "、".join(m["title"] for m in nodes)})
    return rows


def ensure_loaded(session: Session, version: str = VERSION, path: Path = SNAPSHOT) -> int:
    """Classify every real-data company of `version` that has no row yet (append-only).

    Rows already written are never changed, so a finished study can always be traced to the same rows; companies
    imported later are added with the same rules and snapshot. v1 is frozen (it predates the official groups)."""
    have = set(session.scalars(select(ResearchClassification.code).where(ResearchClassification.version == version)))
    if have and version != VERSION:
        return 0
    cos = [tuple(c) for c in session.execute(select(Company.code, Company.name, Company.industry)
                                             .where(Company.data_source == "finmind")).all() if c[0] not in have]
    if not cos:
        return 0
    rows = classify(cos, _snapshot(path))
    for r in rows:
        session.add(ResearchClassification(version=version, **r))
    session.commit()
    return len(rows)


def mapping(session: Session, version: str = VERSION) -> dict[str, list[str]]:
    """research industry -> sorted company codes (classified only)."""
    ensure_loaded(session, version)
    out: dict[str, list[str]] = {}
    for code, ind in session.execute(select(ResearchClassification.code, ResearchClassification.research_industry)
                                     .where(ResearchClassification.version == version,
                                            ResearchClassification.status == "classified")).all():
        if ind and is_key(ind):
            out.setdefault(ind, []).append(code)
    return {k: sorted(out[k]) for k in ordered(out)}


def ordered(groups: dict[str, list]) -> list[str]:
    """Fixed groups first, then official categories by company count (desc), name."""
    rest = sorted((k for k in groups if k not in INDUSTRIES), key=lambda k: (-len(groups[k]), k))
    return [k for k in FIXED_ORDER if k in groups] + rest


def report(session: Session, version: str = VERSION) -> dict:
    ensure_loaded(session, version)
    rows = session.scalars(select(ResearchClassification).where(ResearchClassification.version == version)
                           .order_by(ResearchClassification.code)).all()
    groups: dict[str, list] = {}
    for r in rows:
        if r.status == "classified" and r.research_industry and is_key(r.research_industry):
            groups.setdefault(r.research_industry, []).append(r.code)
    snap = _snapshot()
    return {"version": version,
            "industries": [{"key": k, **info(k), "count": len(groups[k]),
                            "group": "sub" if k in INDUSTRIES and k != "food" else "official",
                            "broad": k[len(OFFICIAL_PREFIX):] in BROAD if k.startswith(OFFICIAL_PREFIX) else False}
                           for k in ordered(groups)],
            "sources": [{"name": snap["source"], "url": snap["url"], "retrieved": snap["retrieved"]},
                        {"name": FOOD_SOURCE, "url": "", "retrieved": None}],
            "status_counts": {s: sum(r.status == s for r in rows) for s in ("classified", "excluded", "unclassified")},
            "limitations": LIMITATIONS,
            "companies": [{"code": r.code, "name": r.name, "raw_industry": r.raw_industry,
                           "research_industry": r.research_industry, "status": r.status, "rule": r.rule,
                           "note": r.note} for r in rows]}
