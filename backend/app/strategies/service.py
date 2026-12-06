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


def versions(session: Session, strategy_id: int) -> list[dict]:
    rows = session.scalars(select(StrategyVersion).where(StrategyVersion.strategy_id == strategy_id)
                           .order_by(StrategyVersion.version.desc())).all()
    return [{"version": v.version, "name": v.name, "description": v.description, "definition": v.definition,
             "change_note": v.change_note, "created_at": v.created_at.isoformat()} for v in rows]
