"""SQLite store: every opportunity, its score and its decision history."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import FitScore, Opportunity

SCHEMA = """
CREATE TABLE IF NOT EXISTS opportunities (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    sender TEXT NOT NULL,
    company TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    received_at TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    score INTEGER NOT NULL,
    band TEXT NOT NULL,
    lead_project TEXT,
    matched_skills TEXT NOT NULL DEFAULT '[]',
    reasons TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'new',
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    opp_id TEXT NOT NULL,
    action TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    at TEXT NOT NULL
);
"""

STATUSES = ("new", "alerted", "approved", "rejected", "delivered")


class StoreError(RuntimeError):
    """Raised for invalid store operations (e.g. unknown id or status)."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def upsert(self, opportunity: Opportunity, fit: FitScore) -> bool:
        """Insert a new opportunity or refresh a seen one. Returns True when it is new."""
        now = _utc_now()
        existing = self.get(opportunity.id)
        if existing is not None:
            self.conn.execute(
                "UPDATE opportunities SET score = ?, band = ?, lead_project = ?, "
                "matched_skills = ?, reasons = ?, last_seen_at = ? WHERE id = ?",
                (
                    fit.total,
                    fit.band,
                    fit.lead_project,
                    json.dumps(fit.matched_skills),
                    json.dumps([r.to_dict() for r in fit.reasons]),
                    now,
                    opportunity.id,
                ),
            )
            self.conn.commit()
            return False
        self.conn.execute(
            "INSERT INTO opportunities (id, source, sender, company, title, text, received_at, "
            "url, score, band, lead_project, matched_skills, reasons, status, first_seen_at, last_seen_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)",
            (
                opportunity.id,
                opportunity.source,
                opportunity.sender,
                opportunity.company,
                opportunity.title,
                opportunity.text,
                opportunity.received_at,
                opportunity.url,
                fit.total,
                fit.band,
                fit.lead_project,
                json.dumps(fit.matched_skills),
                json.dumps([r.to_dict() for r in fit.reasons]),
                now,
                now,
            ),
        )
        self.conn.commit()
        return True

    def get(self, opp_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM opportunities WHERE id = ?", (opp_id,)
        ).fetchone()
        return dict(row) if row else None

    def list(
        self, status: str | None = None, min_score: int | None = None
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM opportunities"
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if min_score is not None:
            clauses.append("score >= ?")
            params.append(min_score)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY score DESC, id ASC"
        rows = self.conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def set_status(self, opp_id: str, status: str, note: str = "") -> None:
        if status not in STATUSES:
            raise StoreError(f"unknown status '{status}' (one of {', '.join(STATUSES)})")
        if self.get(opp_id) is None:
            raise StoreError(f"no opportunity with id '{opp_id}'")
        self.conn.execute(
            "UPDATE opportunities SET status = ? WHERE id = ?", (status, opp_id)
        )
        self.log_action(opp_id, status, note)
        self.conn.commit()

    def log_action(self, opp_id: str, action: str, note: str = "") -> None:
        self.conn.execute(
            "INSERT INTO actions (opp_id, action, note, at) VALUES (?, ?, ?, ?)",
            (opp_id, action, note, _utc_now()),
        )
        self.conn.commit()

    def actions_for(self, opp_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT action, note, at FROM actions WHERE opp_id = ? ORDER BY id ASC",
            (opp_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def has_action(self, opp_id: str, action: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM actions WHERE opp_id = ? AND action = ? LIMIT 1",
            (opp_id, action),
        ).fetchone()
        return row is not None

    def counts(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for row in self.conn.execute(
            "SELECT status, COUNT(*) AS n FROM opportunities GROUP BY status"
        ).fetchall():
            result[row["status"]] = int(row["n"])
        return result
