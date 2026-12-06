"""Evaluation Logger — interaction logging for user studies.

* Disabled by default; events are only stored after the user opts in (Settings → 研究紀錄).
* No personal data is collected: the session id is a random UUID generated in the browser.
* Export pseudonymises session ids (salted hash) and can be downloaded as JSON or CSV.
* All events can be deleted at any time.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import secrets

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AppSetting, ResearchEvent

EVENT_TYPES = {
    "nl_request",          # 原始自然語言需求
    "ai_rules_generated",  # AI / 示範解析產生的規則
    "clarification_answered",
    "rule_edited",         # 使用者修改條件
    "suggestion_applied",  # 套用條件修正建議
    "strategy_saved",
    "strategy_run",
    "comparison_viewed",
    "company_viewed",
    "task_started",
    "task_completed",
}
MAX_PAYLOAD_BYTES = 64_000


def get_setting(session: Session, key: str, default: dict) -> dict:
    row = session.get(AppSetting, key)
    return dict(row.value) if row else dict(default)


def set_setting(session: Session, key: str, value: dict) -> dict:
    row = session.get(AppSetting, key)
    if row is None:
        session.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    session.commit()
    return value


def research_settings(session: Session) -> dict:
    s = get_setting(session, "research", {"consent": False, "salt": None})
    if not s.get("salt"):
        s["salt"] = secrets.token_hex(8)
        try:
            set_setting(session, "research", s)
        except IntegrityError:  # concurrent first request created the row; use theirs
            session.rollback()
            return get_setting(session, "research", s)
    return s


def log_event(session: Session, session_id: str, event_type: str, payload: dict) -> bool:
    if not research_settings(session).get("consent"):
        return False
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unknown event type {event_type}")
    blob = json.dumps(payload, ensure_ascii=False)
    if len(blob.encode()) > MAX_PAYLOAD_BYTES:
        payload = {"truncated": True, "size": len(blob)}
    session.add(ResearchEvent(session_id=session_id[:64], event_type=event_type, payload=payload))
    session.commit()
    return True


def _pseudo(salt: str, sid: str) -> str:
    return hashlib.sha256((salt + sid).encode()).hexdigest()[:12]


def export_events(session: Session, fmt: str = "json") -> tuple[str, str]:
    salt = research_settings(session)["salt"]
    rows = session.scalars(select(ResearchEvent).order_by(ResearchEvent.id)).all()
    records = [{"id": r.id, "participant": _pseudo(salt, r.session_id), "event_type": r.event_type,
                "created_at": r.created_at.isoformat(), "payload": r.payload} for r in rows]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["id", "participant", "event_type", "created_at", "payload"])
        for r in records:
            w.writerow([r["id"], r["participant"], r["event_type"], r["created_at"],
                        json.dumps(r["payload"], ensure_ascii=False)])
        return buf.getvalue(), "text/csv"
    return json.dumps(records, ensure_ascii=False, indent=2), "application/json"


def delete_events(session: Session) -> int:
    n = session.execute(delete(ResearchEvent)).rowcount
    session.commit()
    return n or 0


def stats(session: Session) -> dict:
    rows = session.scalars(select(ResearchEvent)).all()
    by_type: dict[str, int] = {}
    for r in rows:
        by_type[r.event_type] = by_type.get(r.event_type, 0) + 1
    return {"total": len(rows), "by_type": by_type, "participants": len({r.session_id for r in rows})}
