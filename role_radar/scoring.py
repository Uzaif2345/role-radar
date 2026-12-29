"""Explainable keyword scoring: every point in a fit score has a reason.

The scoring is deliberately deterministic: same profile + same message = same score.
No model, no network. It is a first filter that says *why* a message is worth your time.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .models import FitScore, Opportunity, Profile, Reason

HOT_BAND = 70
WARM_BAND = 40

ROLE_TITLE_POINTS = 25
ROLE_TITLE_PARTIAL_POINTS = 12
SKILL_POINTS = 8
MAX_SKILL_MATCHES = 5  # 40 points at most
REMOTE_POINTS = 10
LOCATION_POINTS = 10
RECENT_7D_POINTS = 5
RECENT_30D_POINTS = 2
SENIORITY_MATCH_POINTS = 5
SENIORITY_GAP_POINTS = -10
DEALBREAKER_POINTS = -40

LEVEL_ORDER = ["intern", "junior", "mid", "senior", "staff"]
SENIORITY_WORDS: dict[str, list[str]] = {
    "intern": ["intern", "internship", "entry level", "entry-level", "graduate"],
    "junior": ["junior", "jr", "entry level", "entry-level", "associate"],
    "mid": ["mid", "mid-level", "mid level", "intermediate"],
    "senior": ["senior", "sr"],
    "staff": ["staff", "lead", "principal", "head of", "architect", "director"],
}


def normalise(text: str) -> str:
    return " ".join(text.lower().split())


def phrase_in(phrase: str, text: str) -> bool:
    """Whole-phrase match on word boundaries: 'sql' does not match 'nosql'.

    A trailing plural 's' is accepted, so 'agent' matches 'agents' and 'llm' matches 'llms'.
    """
    p = normalise(phrase)
    if not p:
        return False
    pattern = r"(?<![a-z0-9])" + re.escape(p) + r"s?(?![a-z0-9])"
    return re.search(pattern, text.lower()) is not None


def parse_date(value: str) -> datetime | None:
    """Parse an ISO date or datetime; return an aware UTC datetime or None."""
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(raw[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def detect_seniority(text: str) -> str | None:
    """Return the highest seniority level mentioned in the text, if any."""
    found: list[int] = []
    for level, words in SENIORITY_WORDS.items():
        if any(phrase_in(w, text) for w in words):
            found.append(LEVEL_ORDER.index(level))
    if not found:
        return None
    return LEVEL_ORDER[max(found)]


def _title_match(profile: Profile, title: str) -> Reason | None:
    for role in profile.roles:
        if phrase_in(role, title):
            return Reason("role title", ROLE_TITLE_POINTS, f"title matches your '{role}' target")
    title_tokens = set(re.findall(r"[a-z0-9+#]+", title.lower()))
    for role in profile.roles:
        role_tokens = [t for t in re.findall(r"[a-z0-9+#]+", role.lower()) if len(t) >= 4]
        common = [t for t in role_tokens if t in title_tokens]
        if common:
            return Reason(
                "role title (partial)",
                ROLE_TITLE_PARTIAL_POINTS,
                f"title shares '{common[0]}' with your '{role}' target",
            )
    return None


def pick_lead_project(opportunity: Opportunity, profile: Profile) -> str | None:
    combined = f"{opportunity.title}\n{opportunity.text}"
    best_name: str | None = None
    best_hits = 0
    for project in profile.projects:
        hits = sum(1 for kw in project.keywords if phrase_in(kw, combined))
        if phrase_in(project.name, combined):
            hits += 2
        if hits > best_hits:
            best_name, best_hits = project.name, hits
    return best_name


def score_opportunity(
    opportunity: Opportunity, profile: Profile, now: datetime | None = None
) -> FitScore:
    """Score one message against the profile. Deterministic and explained."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    combined = f"{opportunity.title}\n{opportunity.text}"
    reasons: list[Reason] = []

    title_reason = _title_match(profile, opportunity.title)
    if title_reason:
        reasons.append(title_reason)

    matched = [skill for skill in profile.skills if phrase_in(skill, combined)]
    matched = matched[:MAX_SKILL_MATCHES]
    if matched:
        reasons.append(
            Reason("skills", SKILL_POINTS * len(matched), ", ".join(matched))
        )

    profile_level = profile.seniority if profile.seniority in LEVEL_ORDER else None
    mentioned_level = detect_seniority(combined)
    if profile_level and mentioned_level:
        if mentioned_level == profile_level:
            reasons.append(
                Reason(
                    "seniority match",
                    SENIORITY_MATCH_POINTS,
                    f"asks for {mentioned_level}, which is your level",
                )
            )
        elif LEVEL_ORDER.index(mentioned_level) > LEVEL_ORDER.index(profile_level):
            reasons.append(
                Reason(
                    "seniority gap",
                    SENIORITY_GAP_POINTS,
                    f"asks for {mentioned_level}; your profile is {profile_level}",
                )
            )

    if phrase_in("remote", combined):
        reasons.append(Reason("remote", REMOTE_POINTS, "mentions remote work"))
    else:
        hit = next((loc for loc in profile.locations if phrase_in(loc, combined)), None)
        if hit:
            reasons.append(Reason("location", LOCATION_POINTS, f"mentions {hit}"))

    received = parse_date(opportunity.received_at)
    if received:
        days = max(0.0, (now - received).total_seconds() / 86400.0)
        day_label = "today" if days < 1 else f"{int(days)}d old"
        if days <= 7:
            reasons.append(Reason("recent", RECENT_7D_POINTS, day_label))
        elif days <= 30:
            reasons.append(Reason("recent", RECENT_30D_POINTS, day_label))

    for blocker in profile.dealbreakers:
        if phrase_in(blocker, combined):
            reasons.append(Reason("dealbreaker", DEALBREAKER_POINTS, f"mentions '{blocker}'"))

    total = max(0, min(100, sum(reason.points for reason in reasons)))
    if total >= HOT_BAND:
        band = "hot"
    elif total >= WARM_BAND:
        band = "warm"
    else:
        band = "cold"

    return FitScore(
        total=total,
        band=band,
        reasons=reasons,
        matched_skills=matched,
        lead_project=pick_lead_project(opportunity, profile),
    )
