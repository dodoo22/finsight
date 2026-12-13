"""Strategy Manager — CRUD with versioning.

Every save that changes the name, description or definition creates a new immutable
StrategyVersion; previous versions can be inspected and restored.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Strategy, StrategyVersion, utcnow
from app.rules.schema import StrategyDefinition


def normalise(definition: dict) -> dict:
    """Validate structurally and return the canonical JSON form (defaults filled in)."""
    return StrategyDefinition.model_validate(definition).model_dump(mode="json")


def strategy_public(s: Strategy, with_definition: bool = True) -> dict:
    d = s.definition or {}
    out = {
        "id": s.id,
        "name": s.name,
        "description": s.description,
        "category": s.category,
        "version": s.version,
        "industries": (d.get("universe") or {}).get("industries", []),
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        "condition_count": _count(d.get("root", {})),
        "research": s.research,
    }
    if with_definition:
        out["definition"] = d
    return out


def _count(node: dict) -> int:
    if not node:
        return 0
    if node.get("kind") == "group":
        return sum(_count(c) for c in node.get("children", []))
    return 1


def create(session: Session, name: str, description: str, definition: dict, category: str = "custom",
           change_note: str = "建立策略") -> Strategy:
    d = normalise(definition)
    s = Strategy(name=name, description=description, category=category, definition=d, version=1)
    session.add(s)
    session.flush()
    session.add(StrategyVersion(strategy_id=s.id, version=1, name=name, description=description, definition=d,
                                change_note=change_note))
    session.commit()
    return s


def update(session: Session, s: Strategy, name: str, description: str, definition: dict,
           change_note: str = "") -> Strategy:
    d = normalise(definition)
    if name == s.name and description == s.description and d == s.definition:
        return s
    s.version += 1
    s.name, s.description, s.definition = name, description, d
    s.updated_at = utcnow()
    session.add(StrategyVersion(strategy_id=s.id, version=s.version, name=name, description=description,
                                definition=d, change_note=change_note or f"更新為第 {s.version} 版"))
    session.commit()
    return s


def duplicate(session: Session, s: Strategy) -> Strategy:
    return create(session, f"{s.name}（複本）", s.description, s.definition, s.category,
                  change_note=f"複製自「{s.name}」第 {s.version} 版")


def derive(session: Session, s: Strategy, name: str, research_industries: list[str], hypothesis: str, reason: str,
           exploratory: bool) -> Strategy:
    """A copy of the current version of `s` that remembers where it came from. The definition is copied unchanged:
    any threshold or condition change is made by the researcher afterwards, never generated here."""
    from app.lab.research_industry import info as industry_info
    new = create(session, name, s.description, s.definition, "custom",
                 change_note=f"衍生自「{s.name}」第 {s.version} 版（定義相同，尚未修改）")
    new.research = {"parent_id": s.id, "parent_name": s.name, "parent_version": s.version,
                    "research_industries": research_industries,
                    "research_industry_names": [industry_info(k)["name"] for k in research_industries],
                    "hypothesis": hypothesis, "reason": reason, "source": f"衍生自「{s.name}」第 {s.version} 版",
                    "exploratory": exploratory, "created_from": "derived"}
    session.commit()
    return new


def set_research_note(session: Session, s: Strategy, hypothesis: str | None, reason: str | None,
                      research_industries: list[str] | None, source: str | None = None) -> Strategy:
    """Research notes of a strategy (source, rationale, applicable industries). The definition is not touched."""
    from app.lab.research_industry import info as industry_info
    r = dict(s.research or {})
    if source is not None:
        r["source"] = source
    if hypothesis is not None:
        r["hypothesis"] = hypothesis
    if reason is not None:
        r["reason"] = reason
    if research_industries is not None:
        r["research_industries"] = research_industries
        r["research_industry_names"] = [industry_info(k)["name"] for k in research_industries]
    s.research = r
    session.commit()
    return s


def versions(session: Session, strategy_id: int) -> list[dict]:
    rows = session.scalars(select(StrategyVersion).where(StrategyVersion.strategy_id == strategy_id)
                           .order_by(StrategyVersion.version.desc())).all()
    return [{"version": v.version, "name": v.name, "description": v.description, "definition": v.definition,
             "change_note": v.change_note, "created_at": v.created_at.isoformat()} for v in rows]
