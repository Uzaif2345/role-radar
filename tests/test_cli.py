"""End-to-end CLI tests against a temporary store."""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from role_radar.cli import main

PROFILE = {
    "name": "Test Candidate",
    "headline": "CS student building agentic AI tools",
    "roles": ["backend engineer"],
    "skills": ["python", "sqlite", "docker"],
    "seniority": "junior",
    "locations": ["karachi"],
    "dealbreakers": ["unpaid", "commission only"],
    "projects": [{"name": "agent-guard", "summary": "a guarded loop", "keywords": ["agent"]}],
    "portfolio_url": "https://example.com/me",
}

FEED = [
    {
        "id": "opp-hi",
        "sender": "Priya Raman",
        "company": "Nimbus Labs",
        "title": "Junior Backend Engineer",
        "text": "Python, SQLite and Docker. Remote. Junior role on an agent team.",
        "received_at": "2026-12-28",
    },
    {
        "id": "opp-lo",
        "sender": "Growth Team",
        "company": "GrowthLoop",
        "title": "Marketing Intern",
        "text": "Unpaid, commission only.",
        "received_at": "2026-12-28",
    },
]

NOW = "2026-12-29T04:00:00Z"


def run_cli(args: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(args)
        except SystemExit as exc:  # argparse usage errors
            code = int(exc.code or 0)
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.profile = self.tmp / "profile.json"
        self.profile.write_text(json.dumps(PROFILE), encoding="utf-8")
        self.feed = self.tmp / "feed.json"
        self.feed.write_text(json.dumps(FEED), encoding="utf-8")
        self.db = str(self.tmp / "radar.sqlite3")
        self.outbox = str(self.tmp / "outbox")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def scan(self, *extra: str) -> tuple[int, str, str]:
        return run_cli(
            ["scan", str(self.feed), "--profile", str(self.profile), "--db", self.db, "--now", NOW, *extra]
        )

    # scan -----------------------------------------------------------------

    def test_scan_alerts_only_above_threshold(self) -> None:
        code, out, err = self.scan()
        self.assertEqual(code, 0, err)
        self.assertIn("[WARM 69] Junior Backend Engineer — Nimbus Labs", out)
        self.assertNotIn("Marketing Intern", out)
        self.assertIn("scanned 2 · new 2 · alerted 1 · below threshold 1", out)

    def test_scan_second_run_does_not_re_alert(self) -> None:
        self.scan()
        code, out, _ = self.scan()
        self.assertEqual(code, 0)
        self.assertNotIn("[WARM 69]", out)
        self.assertIn("alerted 0", out)
        self.assertIn("already seen 2", out)

    def test_scan_min_score_suppresses_alert(self) -> None:
        code, out, _ = self.scan("--min-score", "80")
        self.assertEqual(code, 0)
        self.assertIn("alerted 0", out)
        self.assertIn("below threshold 2", out)

    def test_scan_json_summary(self) -> None:
        code, out, _ = self.scan("--json")
        self.assertEqual(code, 0)
        summary = json.loads(out)
        self.assertEqual(summary["scanned"], 2)
        self.assertEqual(summary["alerted"], 1)
        self.assertEqual(summary["below_threshold"], 1)
        self.assertEqual(summary["items"][0]["id"], "opp-hi")

    def test_scan_missing_profile_is_usage_error(self) -> None:
        code, _, err = run_cli(["scan", str(self.feed), "--profile", str(self.tmp / "nope.json")])
        self.assertEqual(code, 2)
        self.assertIn("cannot read profile", err)

    def test_scan_invalid_feed_is_usage_error(self) -> None:
        bad = self.tmp / "bad.json"
        bad.write_text("{oops", encoding="utf-8")
        code, _, err = run_cli(["scan", str(bad), "--profile", str(self.profile), "--db", self.db])
        self.assertEqual(code, 2)
        self.assertIn("error", err)

    def test_scan_channel_misconfigured_is_usage_error(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            code, _, err = self.scan("--channel", "telegram")
        self.assertEqual(code, 2)
        self.assertIn("ROLE_RADAR_TELEGRAM_TOKEN", err)

    def test_scan_bad_now_is_usage_error(self) -> None:
        code, _, err = run_cli(
            ["scan", str(self.feed), "--profile", str(self.profile), "--db", self.db, "--now", "yesterday"]
        )
        self.assertEqual(code, 2)
        self.assertIn("--now", err)

    # list / show ----------------------------------------------------------

    def test_list_empty(self) -> None:
        code, out, _ = run_cli(["list", "--db", self.db])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "no opportunities")

    def test_list_after_scan(self) -> None:
        self.scan()
        code, out, _ = run_cli(["list", "--db", self.db])
        self.assertEqual(code, 0)
        self.assertIn("opp-hi", out)
        self.assertIn("alerted", out)
        self.assertIn("opp-lo", out)

    def test_show_unknown_id(self) -> None:
        code, _, err = run_cli(["show", "missing", "--db", self.db])
        self.assertEqual(code, 2)
        self.assertIn("no opportunity", err)

    def test_show_with_profile_prints_reasons_and_draft(self) -> None:
        self.scan()
        code, out, _ = run_cli(
            ["show", "opp-hi", "--db", self.db, "--profile", str(self.profile)]
        )
        self.assertEqual(code, 0)
        self.assertIn("score: 69/100 (warm)", out)
        self.assertIn("role title", out)
        self.assertIn("draft reply:", out)
        self.assertIn("Hi Priya,", out)
        self.assertIn("agent-guard", out)

    # approve / reject / deliver -------------------------------------------

    def test_approve_writes_draft_and_updates_status(self) -> None:
        self.scan()
        code, out, _ = run_cli(
            [
                "approve", "opp-hi", "--profile", str(self.profile),
                "--db", self.db, "--outbox", self.outbox,
            ]
        )
        self.assertEqual(code, 0)
        draft_path = Path(self.outbox) / "opp-hi.reply.txt"
        self.assertTrue(draft_path.exists())
        text = draft_path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("Subject: "))
        self.assertIn("Hi Priya,", text)
        self.assertIn("approved opp-hi", out)

        _, list_out, _ = run_cli(["list", "--db", self.db, "--status", "approved"])
        self.assertIn("opp-hi", list_out)

    def test_approve_unknown_id(self) -> None:
        code, _, err = run_cli(["approve", "nope", "--profile", str(self.profile), "--db", self.db])
        self.assertEqual(code, 2)
        self.assertIn("no opportunity", err)

    def test_approve_twice_is_idempotent(self) -> None:
        self.scan()
        run_cli(["approve", "opp-hi", "--profile", str(self.profile), "--db", self.db, "--outbox", self.outbox])
        code, out, _ = run_cli(
            ["approve", "opp-hi", "--profile", str(self.profile), "--db", self.db, "--outbox", self.outbox]
        )
        self.assertEqual(code, 0)
        self.assertIn("already approved", out)

    def test_approve_rejected_is_refused(self) -> None:
        self.scan()
        run_cli(["reject", "opp-hi", "--db", self.db])
        code, _, err = run_cli(
            ["approve", "opp-hi", "--profile", str(self.profile), "--db", self.db, "--outbox", self.outbox]
        )
        self.assertEqual(code, 2)
        self.assertIn("rejected", err)

    def test_reject_records_note(self) -> None:
        self.scan()
        code, out, _ = run_cli(["reject", "opp-hi", "--note", "not a fit", "--db", self.db])
        self.assertEqual(code, 0)
        self.assertIn("rejected opp-hi", out)
        _, list_out, _ = run_cli(["list", "--db", self.db, "--status", "rejected"])
        self.assertIn("opp-hi", list_out)

    def test_deliver_requires_approval(self) -> None:
        self.scan()
        code, _, err = run_cli(["deliver", "opp-hi", "--db", self.db, "--outbox", self.outbox])
        self.assertEqual(code, 2)
        self.assertIn("approve it before delivering", err)

    def test_deliver_dry_run_sends_nothing(self) -> None:
        self.scan()
        run_cli(["approve", "opp-hi", "--profile", str(self.profile), "--db", self.db, "--outbox", self.outbox])
        code, out, _ = run_cli(["deliver", "opp-hi", "--db", self.db, "--outbox", self.outbox])
        self.assertEqual(code, 0)
        self.assertIn("dry run", out)
        self.assertIn("Hi Priya,", out)
        _, list_out, _ = run_cli(["list", "--db", self.db, "--status", "approved"])
        self.assertIn("opp-hi", list_out)

    def test_deliver_send_without_config_is_usage_error(self) -> None:
        self.scan()
        run_cli(["approve", "opp-hi", "--profile", str(self.profile), "--db", self.db, "--outbox", self.outbox])
        with mock.patch.dict(os.environ, {}, clear=True):
            code, _, err = run_cli(
                ["deliver", "opp-hi", "--db", self.db, "--outbox", self.outbox, "--send", "--channel", "email"]
            )
        self.assertEqual(code, 2)
        self.assertIn("ROLE_RADAR_SMTP_HOST", err)

    # demo -----------------------------------------------------------------

    def test_demo_runs_end_to_end(self) -> None:
        code, out, _ = run_cli(["demo"])
        self.assertEqual(code, 0)
        self.assertIn("[HOT 77] AI Engineer, Agentic Systems — Nimbus Labs", out)
        self.assertIn("scanned 5 · new 5 · alerted 3 · below threshold 2", out)
        self.assertIn("Re-scanning the same feed does not alert again", out)
        self.assertIn("approve opp-001", out)
        self.assertIn("Hi Priya,", out)
        self.assertIn("reject opp-004", out)

    def test_version(self) -> None:
        code, out, _ = run_cli(["--version"])
        self.assertEqual(code, 0)
        self.assertIn("role-radar", out)


if __name__ == "__main__":
    unittest.main()
