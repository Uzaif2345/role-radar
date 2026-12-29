"""Tests for the reply draft."""
from __future__ import annotations

import unittest

from role_radar.draft import draft_reply, draft_subject, first_name
from role_radar.models import FitScore, Opportunity, Profile


PROFILE = Profile.from_dict(
    {
        "name": "Ayesha Khan",
        "headline": "CS student building agentic AI tools",
        "roles": ["ai engineer"],
        "skills": ["python", "sqlite"],
        "seniority": "junior",
        "locations": ["karachi"],
        "projects": [
            {
                "name": "agent-guard",
                "summary": "a guarded tool-using agent loop",
                "keywords": ["agent"],
            }
        ],
        "portfolio_url": "https://example.com/portfolio",
    }
)


def make_opp(**overrides) -> Opportunity:
    raw = {
        "id": "opp-1",
        "source": "linkedin",
        "sender": "Priya Raman",
        "company": "Nimbus Labs",
        "title": "AI Engineer",
        "text": "Hello",
    }
    raw.update(overrides)
    return Opportunity(**raw)


def make_fit(**overrides) -> FitScore:
    raw = {
        "total": 77,
        "band": "hot",
        "reasons": [],
        "matched_skills": ["python", "sqlite"],
        "lead_project": "agent-guard",
    }
    raw.update(overrides)
    return FitScore(**raw)


class DraftTests(unittest.TestCase):
    def test_first_name(self) -> None:
        self.assertEqual(first_name("Priya Raman"), "Priya")
        self.assertEqual(first_name("  "), "there")

    def test_subject(self) -> None:
        self.assertEqual(draft_subject(make_opp(), PROFILE), "Re: AI Engineer — Nimbus Labs")

    def test_subject_without_company(self) -> None:
        self.assertEqual(draft_subject(make_opp(company=""), PROFILE), "Re: AI Engineer")

    def test_reply_has_greeting_and_role(self) -> None:
        text = draft_reply(make_opp(), PROFILE, make_fit())
        self.assertTrue(text.startswith("Hi Priya,"))
        self.assertIn("AI Engineer", text)
        self.assertIn("Nimbus Labs", text)
        self.assertIn("Ayesha Khan", text)

    def test_reply_uses_matched_skills(self) -> None:
        text = draft_reply(make_opp(), PROFILE, make_fit(matched_skills=["python", "sqlite"]))
        self.assertIn("python and sqlite", text)

    def test_reply_falls_back_to_profile_skills(self) -> None:
        text = draft_reply(make_opp(), PROFILE, make_fit(matched_skills=[]))
        self.assertIn("python and sqlite", text)

    def test_reply_names_lead_project_and_summary(self) -> None:
        text = draft_reply(make_opp(), PROFILE, make_fit(lead_project="agent-guard"))
        self.assertIn("agent-guard", text)
        self.assertIn("a guarded tool-using agent loop", text)

    def test_reply_skips_project_when_none(self) -> None:
        text = draft_reply(make_opp(), PROFILE, make_fit(lead_project=None))
        self.assertNotIn("One project that lines up", text)

    def test_portfolio_url_shown_when_set(self) -> None:
        text = draft_reply(make_opp(), PROFILE, make_fit())
        self.assertIn("https://example.com/portfolio", text)

    def test_no_portfolio_url(self) -> None:
        profile = Profile.from_dict(
            {"name": "X", "roles": ["ai engineer"], "skills": ["python"]}
        )
        text = draft_reply(make_opp(), profile, make_fit(matched_skills=["python"], lead_project=None))
        self.assertNotIn("my work is at", text)
        self.assertIn("I'd be glad to share more", text)

    def test_empty_sender_greets_there(self) -> None:
        text = draft_reply(make_opp(sender=""), PROFILE, make_fit())
        self.assertTrue(text.startswith("Hi there,"))

    def test_empty_company_uses_fallback(self) -> None:
        text = draft_reply(make_opp(company=""), PROFILE, make_fit())
        self.assertIn("role at your team", text)

    def test_reply_ends_with_newline(self) -> None:
        self.assertTrue(draft_reply(make_opp(), PROFILE, make_fit()).endswith("\n"))


if __name__ == "__main__":
    unittest.main()
