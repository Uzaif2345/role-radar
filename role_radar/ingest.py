"""Load opportunities from JSON, JSONL or CSV feeds.

Feeds are whatever you can export or collect: a LinkedIn data export, a saved
recruiter email, a JSON list built by hand. Column names are mapped flexibly
(see FIELD_ALIASES), so the same parser takes all of them.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

from .models import Opportunity

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "id": ("id", "opportunity_id"),
    "source": ("source",),
    "sender": ("sender", "from", "recruiter", "sender_name"),
    "company": ("company", "organisation", "organization", "employer"),
    "title": ("title", "role", "position", "role_title", "subject"),
    "text": ("text", "body", "message", "content", "snippet"),
    "received_at": ("received_at", "received", "date", "sent_at"),
    "url": ("url", "link"),
}

SUPPORTED_SUFFIXES = (".json", ".jsonl", ".csv")


class IngestError(ValueError):
    """Raised when a feed cannot be read or a row is missing required fields."""


def _pick(row: dict[str, Any], field: str) -> str:
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for alias in FIELD_ALIASES[field]:
        value = lowered.get(alias)
        if value is not None:
            text = str(value).strip()
            if text:
                return text
    return ""


def make_id(source: str, sender: str, company: str, title: str, text: str) -> str:
    """Stable id from the message content, so re-importing the same feed never re-alerts."""
    payload = f"{source}|{sender}|{company}|{title}|{text[:200]}"
    return "opp-" + hashlib.sha1(payload.encode("utf-8")).hexdigest()[:10]


def parse_rows(rows: Iterable[Any], default_source: str = "feed") -> list[Opportunity]:
    opportunities: list[Opportunity] = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise IngestError(f"row {index}: expected an object, got {type(row).__name__}")
        title = _pick(row, "title")
        text = _pick(row, "text")
        if not title:
            raise IngestError(f"row {index}: missing title (looked for title/role/position)")
        if not text:
            raise IngestError(f"row {index}: missing text (looked for text/body/message/content)")
        source = _pick(row, "source") or default_source
        sender = _pick(row, "sender")
        company = _pick(row, "company")
        received_at = _pick(row, "received_at")
        url = _pick(row, "url")
        opp_id = _pick(row, "id") or make_id(source, sender, company, title, text)
        opportunities.append(
            Opportunity(
                id=opp_id,
                source=source,
                sender=sender,
                company=company,
                title=title,
                text=text,
                received_at=received_at,
                url=url,
            )
        )
    return opportunities


def load_opportunities(path: str | Path) -> list[Opportunity]:
    """Read one feed file into opportunities."""
    p = Path(path)
    if not p.exists():
        raise IngestError(f"feed not found: {p}")
    suffix = p.suffix.lower()
    if suffix == ".json":
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise IngestError(f"{p.name}: invalid JSON ({exc})") from exc
        if isinstance(data, dict):
            data = data.get("opportunities", [])
        if not isinstance(data, list):
            raise IngestError(f'{p.name}: expected a list, or {{"opportunities": [...]}}')
        return parse_rows(data, p.stem)
    if suffix == ".jsonl":
        rows: list[Any] = []
        for lineno, line in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise IngestError(f"{p.name}: line {lineno}: invalid JSON") from exc
        return parse_rows(rows, p.stem)
    if suffix == ".csv":
        with p.open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames:
                raise IngestError(f"{p.name}: empty CSV (no header row)")
            return parse_rows(list(reader), p.stem)
    raise IngestError(
        f"{p.name}: unsupported feed type '{suffix}' (use .json, .jsonl or .csv)"
    )
