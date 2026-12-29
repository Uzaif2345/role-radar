"""Tests for the SQLite store and its decision log."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from role_radar.models import FitScore, Opportunity, Reason
from role_radar.store import Store, StoreError


def make_opp(opp_id: str = "opp-1", **overrides) -> Opportunity:
    raw = {
        "id": opp_id,
        "source": "linkedin",
        "sender": "Priya Raman",
        "company": "Nimbus Labs",
        "title": "AI Engineer",
        "text": "Hello",
        "received_at": "2026-12-27",
    }
    raw.update(overrides)
    return Opportunity(**raw)


def make_fit(total: int = 77, band: str = "hot") -> FitScore:
    return FitScore(
        total=total,
        band=band,
        reasons=[Reason("role title", 25, "title matches")],
        matched_skills=["python"],
        lead_project="agent-guard",
    )


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self._tmp.name) / "radar.sqlite3")

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_upsert_new_then_seen(self) -> None:
        self.assertTrue(self.store.upsert(make_opp(), make_fit()))
        self.assertFalse(self.store.upsert(make_opp(), make_fit(80, "hot")))
        row = self.store.get("opp-1")
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["status"], "new")
        self.assertEqual(row["score"], 80)

    def test_get_returns_stored_fields(self) -> None:
        self.store.upsert(make_opp(), make_fit())
        row = self.store.get("opp-1")
        assert row is not None
        self.assertEqual(row["title"], "AI Engineer")
        self.assertEqual(row["lead_project"], "agent-guard")
        self.assertIn("python", row["matched_skills"])

    def test_get_missing_returns_none(self) -> None:
        self.assertIsNone(self.store.get("nope"))

    def test_set_status_logs_action(self) -> None:
        self.store.upsert(make_opp(), make_fit())
        self.store.set_status("opp-1", "alerted")
        row = self.store.get("opp-1")
        assert row is not None
        self.assertEqual(row["status"], "alerted")
        actions = self.store.actions_for("opp-1")
        self.assertEqual([a["action"] for a in actions], ["alerted"])
        self.assertTrue(self.store.has_action("opp-1", "alerted"))
        self.assertFalse(self.store.has_action("opp-1", "approved"))

    def test_set_status_keeps_note(self) -> None:
        self.store.upsert(make_opp(), make_fit())
        self.store.set_status("opp-1", "rejected", "seniority gap")
        actions = self.store.actions_for("opp-1")
        self.assertEqual(actions[-1]["note"], "seniority gap")

    def test_set_status_unknown_id_raises(self) -> None:
        with self.assertRaises(StoreError):
            self.store.set_status("missing", "approved")

    def test_set_status_unknown_status_raises(self) -> None:
        self.store.upsert(make_opp(), make_fit())
        with self.assertRaises(StoreError):
            self.store.set_status("opp-1", "maybe")

    def test_list_orders_by_score_and_filters(self) -> None:
        self.store.upsert(make_opp("opp-low"), make_fit(10, "cold"))
        self.store.upsert(make_opp("opp-high"), make_fit(90, "hot"))
        self.store.upsert(make_opp("opp-mid"), make_fit(50, "warm"))
        self.store.set_status("opp-mid", "rejected")

        all_rows = self.store.list()
        self.assertEqual([r["id"] for r in all_rows], ["opp-high", "opp-mid", "opp-low"])

        high_only = self.store.list(min_score=50)
        self.assertEqual([r["id"] for r in high_only], ["opp-high", "opp-mid"])

        rejected = self.store.list(status="rejected")
        self.assertEqual([r["id"] for r in rejected], ["opp-mid"])

    def test_counts_by_status(self) -> None:
        self.store.upsert(make_opp("opp-1"), make_fit())
        self.store.upsert(make_opp("opp-2"), make_fit(80, "hot"))
        self.store.set_status("opp-1", "alerted")
        self.assertEqual(self.store.counts(), {"alerted": 1, "new": 1})

    def test_actions_are_ordered(self) -> None:
        self.store.upsert(make_opp(), make_fit())
        self.store.set_status("opp-1", "alerted")
        self.store.set_status("opp-1", "approved")
        actions = [a["action"] for a in self.store.actions_for("opp-1")]
        self.assertEqual(actions, ["alerted", "approved"])


if __name__ == "__main__":
    unittest.main()
