"""Draft a short reply from the profile and the match — always for approval, never auto-sent."""
from __future__ import annotations

from .models import FitScore, Opportunity, Profile


def first_name(sender: str) -> str:
    text = " ".join(sender.split())
    if not text:
        return "there"
    return text.split()[0]


def draft_subject(opportunity: Opportunity, profile: Profile) -> str:
    company = f" — {opportunity.company}" if opportunity.company else ""
    return f"Re: {opportunity.title}{company}"


def _skill_phrase(fit: FitScore, profile: Profile) -> str:
    skills = fit.matched_skills or profile.skills[:3]
    if not skills:
        return ""
    if len(skills) == 1:
        return skills[0]
    return ", ".join(skills[:-1]) + " and " + skills[-1]


def draft_reply(
    opportunity: Opportunity, profile: Profile, fit: FitScore
) -> str:
    """A short, editable reply. Deterministic template; the owner edits before sending."""
    greeting = first_name(opportunity.sender)
    company = opportunity.company or "your team"
    title = opportunity.title

    lines: list[str] = [f"Hi {greeting},", ""]
    lines.append(f"Thanks for reaching out about the {title} role at {company}.")

    skills = _skill_phrase(fit, profile)
    if skills and profile.headline:
        lines.append(f"I'm a {profile.headline}. My hands-on work covers {skills}.")
    elif skills:
        lines.append(f"My hands-on work covers {skills}.")

    project = next(
        (p for p in profile.projects if p.name == fit.lead_project), None
    )
    if project is not None:
        if project.summary:
            lines.append(
                f"One project that lines up well is {project.name} — {project.summary}."
            )
        else:
            lines.append(f"One project that lines up well is {project.name}.")

    if profile.portfolio_url:
        lines.append(
            f"I'd be glad to share more or set up a short call — my work is at {profile.portfolio_url}."
        )
    else:
        lines.append("I'd be glad to share more or set up a short call.")

    lines += ["", "Best,", profile.name]
    return "\n".join(lines) + "\n"
