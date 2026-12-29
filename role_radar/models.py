"""Typed shapes for the profile, incoming opportunities and fit scores."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class ProfileError(ValueError):
    """Raised when a profile file is malformed or missing required fields."""


@dataclass
class Project:
    name: str
    summary: str = ""
    keywords: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Project":
        name = str(raw.get("name", "")).strip()
        if not name:
            raise ProfileError("each project needs a name")
        keywords = raw.get("keywords") or []
        if not isinstance(keywords, list):
            raise ProfileError(f"project {name!r}: keywords must be a list")
        return cls(
            name=name,
            summary=str(raw.get("summary", "")).strip(),
            keywords=[str(k).strip().lower() for k in keywords if str(k).strip()],
        )

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "summary": self.summary, "keywords": list(self.keywords)}


@dataclass
class Profile:
    name: str
    headline: str = ""
    roles: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    seniority: str = ""
    locations: list[str] = field(default_factory=list)
    dealbreakers: list[str] = field(default_factory=list)
    projects: list[Project] = field(default_factory=list)
    portfolio_url: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Profile":
        if not isinstance(raw, dict):
            raise ProfileError("profile must be a JSON object")
        name = str(raw.get("name", "")).strip()
        if not name:
            raise ProfileError("profile needs a name")
        roles = _string_list(raw.get("roles"), "roles", required=True)
        skills = _string_list(raw.get("skills"), "skills", required=True)
        projects_raw = raw.get("projects") or []
        if not isinstance(projects_raw, list):
            raise ProfileError("projects must be a list")
        return cls(
            name=name,
            headline=str(raw.get("headline", "")).strip(),
            roles=[r.lower() for r in roles],
            skills=[s.lower() for s in skills],
            seniority=str(raw.get("seniority", "")).strip().lower(),
            locations=[l.lower() for l in _string_list(raw.get("locations"), "locations")],
            dealbreakers=[d.lower() for d in _string_list(raw.get("dealbreakers"), "dealbreakers")],
            projects=[Project.from_dict(p) for p in projects_raw if isinstance(p, dict)],
            portfolio_url=str(raw.get("portfolio_url", "")).strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "headline": self.headline,
            "roles": list(self.roles),
            "skills": list(self.skills),
            "seniority": self.seniority,
            "locations": list(self.locations),
            "dealbreakers": list(self.dealbreakers),
            "projects": [p.to_dict() for p in self.projects],
            "portfolio_url": self.portfolio_url,
        }


def _string_list(value: Any, field_name: str, required: bool = False) -> list[str]:
    if value is None:
        value = []
    if not isinstance(value, list):
        raise ProfileError(f"{field_name} must be a list of strings")
    items = [str(v).strip() for v in value if str(v).strip()]
    if required and not items:
        raise ProfileError(f"profile needs at least one entry in {field_name}")
    return items


@dataclass
class Opportunity:
    id: str
    source: str
    sender: str
    company: str
    title: str
    text: str
    received_at: str = ""
    url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "sender": self.sender,
            "company": self.company,
            "title": self.title,
            "text": self.text,
            "received_at": self.received_at,
            "url": self.url,
        }


@dataclass
class Reason:
    label: str
    points: int
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"label": self.label, "points": self.points, "detail": self.detail}


@dataclass
class FitScore:
    total: int
    band: str
    reasons: list[Reason]
    matched_skills: list[str]
    lead_project: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "band": self.band,
            "reasons": [r.to_dict() for r in self.reasons],
            "matched_skills": list(self.matched_skills),
            "lead_project": self.lead_project,
        }
