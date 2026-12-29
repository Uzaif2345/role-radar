"""Tests for the explainable scoring rules."""
from __future__ import annotations

import unittest
from datetime import datetime, timezone

from role_radar.models import Opportunity, Profile
from role_radar.scoring import (
    DEALBREAKER_POINTS,
    detect_seniority,
    parse_date,
    phrase_in,
    pick_lead_project,
    score_opportunity,
)

NOW = datetime(2026, 12, 29, 4, 0, tzinfo=timezone.utc)


def make_profile(**overrides) -> Profile:
    raw = {
        "name": "Test Candidate",
        "headline": "Backend developer",
        "roles": ["ai engineer", "backend engineer"],
        "skills": ["python", "sqlite", "docker", "llm", "agents", "testing", "web scraping", "scraping"],
        "seniority": "junior",
        "locations": ["karachi", "remote"],
        "dealbreakers": ["unpaid", "commission only"],
        "projects": [
            {"name": "agent-guard", "summary": "guarded loop", "keywords": ["agent", "tool", "trace"]},
            {"name": "schema-extract", "summary": "json repair", "keywords": ["json", "schema"]},
        ],
    }
    raw.update(overrides)
    return Profile.from_dict(raw)


def make_opp(**overrides) -> Opportunity:
    raw = {
        "id": "opp-1",
        "source": "linkedin",
        "sender": "Priya Raman",
        "company": "Nimbus Labs",
        "title": "AI Engineer",
        "text": "Python work with LLM providers.",
        "received_at": "2026-12-28",
    }
    raw.update(overrides)
    return Opportunity(**raw)


class PhraseTests(unittest.TestCase):
    def test_whole_word_boundary(self) -> None:
        self.assertTrue(phrase_in("sql", "We use SQL daily"))
        self.assertFalse(phrase_in("sql", "We use NoSQL daily"))

    def test_plural_is_accepted(self) -> None:
        self.assertTrue(phrase_in("agent", "tool-using agents are the job"))
        self.assertTrue(phrase_in("llm", "LLMs everywhere"))

    def test_multiword_phrase(self) -> None:
        self.assertTrue(phrase_in("web scraping", "Python and web scraping"))
        self.assertFalse(phrase_in("web scraping", "web scrapingsx"))

    def test_empty_phrase_never_matches(self) -> None:
        self.assertFalse(phrase_in("   ", "anything"))
        self.assertFalse(phrase_in("", "anything"))

    def test_case_insensitive(self) -> None:
        self.assertTrue(phrase_in("Docker", "we use DOCKER"))


class DateTests(unittest.TestCase):
    def test_date_only(self) -> None:
        self.assertEqual(parse_date("2026-12-27"), datetime(2026, 12, 27, tzinfo=timezone.utc))

    def test_iso_with_z(self) -> None:
        self.assertEqual(
            parse_date("2026-12-27T10:30:00Z"), datetime(2026, 12, 27, 10, 30, tzinfo=timezone.utc)
        )

    def test_invalid_returns_none(self) -> None:
        self.assertIsNone(parse_date("not a date"))
        self.assertIsNone(parse_date(""))


class SeniorityTests(unittest.TestCase):
    def test_highest_level_wins(self) -> None:
        self.assertEqual(detect_seniority("Senior Staff Engineer"), "staff")

    def test_junior_hyphen(self) -> None:
        self.assertEqual(detect_seniority("Fully remote, junior-friendly"), "junior")

    def test_none_when_no_level(self) -> None:
        self.assertIsNone(detect_seniority("We are hiring a backend developer"))


class ScoringTests(unittest.TestCase):
    def test_exact_title_match(self) -> None:
        fit = score_opportunity(make_opp(title="AI Engineer, Platform", text="Python."), make_profile(), NOW)
        title = [r for r in fit.reasons if r.label == "role title"]
        self.assertEqual(len(title), 1)
        self.assertEqual(title[0].points, 25)

    def test_partial_title_match(self) -> None:
        fit = score_opportunity(make_opp(title="Data Engineer", text="Python."), make_profile(), NOW)
        partial = [r for r in fit.reasons if r.label == "role title (partial)"]
        self.assertEqual(len(partial), 1)
        self.assertEqual(partial[0].points, 12)

    def test_skill_matches_are_capped(self) -> None:
        text = "python sqlite docker llm agents testing web scraping scraping"
        fit = score_opportunity(make_opp(title="Something", text=text), make_profile(), NOW)
        self.assertEqual(len(fit.matched_skills), 5)
        skills = [r for r in fit.reasons if r.label == "skills"]
        self.assertEqual(skills[0].points, 40)

    def test_remote_points_not_location_points(self) -> None:
        fit = score_opportunity(make_opp(text="Python. Remote role in Berlin."), make_profile(), NOW)
        labels = [r.label for r in fit.reasons]
        self.assertIn("remote", labels)
        self.assertNotIn("location", labels)

    def test_location_match_without_remote(self) -> None:
        fit = score_opportunity(make_opp(text="Python. Our office is in Karachi."), make_profile(), NOW)
        loc = [r for r in fit.reasons if r.label == "location"]
        self.assertEqual(len(loc), 1)
        self.assertEqual(loc[0].points, 10)

    def test_seniority_match_points(self) -> None:
        fit = score_opportunity(make_opp(text="Python. Junior developer role."), make_profile(), NOW)
        match = [r for r in fit.reasons if r.label == "seniority match"]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0].points, 5)

    def test_seniority_gap_is_negative(self) -> None:
        fit = score_opportunity(make_opp(text="Python. Senior developer role."), make_profile(), NOW)
        gap = [r for r in fit.reasons if r.label == "seniority gap"]
        self.assertEqual(len(gap), 1)
        self.assertEqual(gap[0].points, -10)

    def test_dealbreaker_and_floor_at_zero(self) -> None:
        fit = score_opportunity(make_opp(text="Unpaid internship. Commission only."), make_profile(), NOW)
        dealbreakers = [r for r in fit.reasons if r.label == "dealbreaker"]
        self.assertEqual(len(dealbreakers), 2)
        self.assertEqual(dealbreakers[0].points, DEALBREAKER_POINTS)
        self.assertEqual(fit.total, 0)
        self.assertEqual(fit.band, "cold")

    def test_recency_bands(self) -> None:
        recent = score_opportunity(make_opp(received_at="2026-12-27"), make_profile(), NOW)
        older = score_opportunity(make_opp(received_at="2026-12-10"), make_profile(), NOW)
        stale = score_opportunity(make_opp(received_at="2026-10-01"), make_profile(), NOW)
        self.assertEqual(self._points(recent, "recent"), 5)
        self.assertEqual(self._points(older, "recent"), 2)
        self.assertEqual(self._points(stale, "recent"), 0)

    def test_future_date_counts_as_today(self) -> None:
        fit = score_opportunity(make_opp(received_at="2027-01-01"), make_profile(), NOW)
        recent = [r for r in fit.reasons if r.label == "recent"]
        self.assertEqual(recent[0].detail, "today")

    def test_band_thresholds(self) -> None:
        hot = score_opportunity(
            make_opp(title="AI Engineer", text="Python sqlite docker llm agents. Remote. Junior.", received_at="2026-12-28"),
            make_profile(),
            NOW,
        )
        self.assertGreaterEqual(hot.total, 70)
        self.assertEqual(hot.band, "hot")
        warm = score_opportunity(
            make_opp(title="Other", text="Python, SQLite, Docker. Remote. Junior."),
            make_profile(),
            NOW,
        )
        self.assertTrue(40 <= warm.total < 70)
        self.assertEqual(warm.band, "warm")
        cold = score_opportunity(make_opp(title="Other", text="Unpaid role."), make_profile(), NOW)
        self.assertLess(cold.total, 40)
        self.assertEqual(cold.band, "cold")

    def test_reasons_sum_to_total_when_not_capped(self) -> None:
        fit = score_opportunity(
            make_opp(title="Backend Engineer", text="Python, SQLite. Remote. Junior."),
            make_profile(),
            NOW,
        )
        self.assertEqual(fit.total, sum(r.points for r in fit.reasons))

    def test_lead_project_picked_by_keywords(self) -> None:
        opp = make_opp(title="Engineer", text="We build a schema validation and JSON repair loop.")
        self.assertEqual(pick_lead_project(opp, make_profile()), "schema-extract")
        no_match = make_opp(title="Engineer", text="Nothing relevant here.")
        self.assertIsNone(pick_lead_project(no_match, make_profile()))

    def test_same_inputs_same_score(self) -> None:
        opp = make_opp()
        profile = make_profile()
        first = score_opportunity(opp, profile, NOW)
        second = score_opportunity(opp, profile, NOW)
        self.assertEqual(first.to_dict(), second.to_dict())

    def _points(self, fit, label: str) -> int:
        for reason in fit.reasons:
            if reason.label == label:
                return reason.points
        return 0


if __name__ == "__main__":
    unittest.main()
