"""Tests for alert formatting and the notifier channels."""
from __future__ import annotations

import io
import unittest

from role_radar.models import FitScore, Opportunity, Reason
from role_radar.notify import (
    ConsoleNotifier,
    EmailNotifier,
    NotifyError,
    TelegramNotifier,
    WebhookNotifier,
    build_notifier,
    format_alert,
    format_reasons,
)


def make_opp() -> Opportunity:
    return Opportunity(
        id="opp-1",
        source="linkedin",
        sender="Priya Raman",
        company="Nimbus Labs",
        title="AI Engineer",
        text="A recruiter message body.",
        received_at="2026-12-27",
    )


def make_fit() -> FitScore:
    return FitScore(
        total=77,
        band="hot",
        reasons=[
            Reason("role title", 25, "matches"),
            Reason("skills", 32, "python, llm"),
            Reason("dealbreaker", -40, "mentions 'unpaid'"),
        ],
        matched_skills=["python", "llm"],
        lead_project="agent-guard",
    )


class FormatTests(unittest.TestCase):
    def test_format_reasons(self) -> None:
        text = format_reasons(make_fit())
        self.assertIn("role title: matches (+25)", text)
        self.assertIn("dealbreaker: mentions 'unpaid' (-40)", text)

    def test_format_reasons_empty(self) -> None:
        fit = FitScore(total=0, band="cold", reasons=[], matched_skills=[])
        self.assertEqual(format_reasons(fit), "no matching signals")

    def test_format_alert_subject_and_body(self) -> None:
        subject, body = format_alert(make_opp(), make_fit())
        self.assertEqual(subject, "[HOT 77] AI Engineer — Nimbus Labs")
        self.assertIn("From: Priya Raman (linkedin)", body)
        self.assertIn("Score: 77/100 (hot)", body)
        self.assertIn("Lead with: agent-guard", body)
        self.assertIn("role-radar approve opp-1", body)

    def test_format_alert_truncates_long_text(self) -> None:
        opp = make_opp()
        opp.text = "word " * 200
        _, body = format_alert(opp, make_fit())
        self.assertIn("...\n---", body)


class ConsoleTests(unittest.TestCase):
    def test_console_writes_subject_and_body(self) -> None:
        stream = io.StringIO()
        ConsoleNotifier(stream).send("Subject line", "Body line\n")
        self.assertEqual(stream.getvalue(), "Subject line\nBody line\n")


class WebhookTests(unittest.TestCase):
    def test_webhook_posts_payload(self) -> None:
        calls: list[tuple[str, dict]] = []

        def opener(url: str, payload: dict) -> None:
            calls.append((url, payload))

        WebhookNotifier("https://hooks.example/in", opener).send("Subj", "Body")
        self.assertEqual(calls[0][0], "https://hooks.example/in")
        self.assertEqual(calls[0][1], {"subject": "Subj", "body": "Body"})

    def test_webhook_needs_url(self) -> None:
        with self.assertRaises(NotifyError):
            WebhookNotifier("")

    def test_webhook_wraps_opener_errors(self) -> None:
        def opener(url: str, payload: dict) -> None:
            raise OSError("network down")

        with self.assertRaises(NotifyError) as ctx:
            WebhookNotifier("https://hooks.example/in", opener).send("Subj", "Body")
        self.assertIn("webhook", str(ctx.exception))


class TelegramTests(unittest.TestCase):
    def test_telegram_url_and_payload(self) -> None:
        calls: list[tuple[str, dict]] = []

        def opener(url: str, payload: dict) -> None:
            calls.append((url, payload))

        TelegramNotifier("TOKEN123", "42", opener).send("Subj", "Body")
        self.assertEqual(calls[0][0], "https://api.telegram.org/botTOKEN123/sendMessage")
        self.assertEqual(calls[0][1]["chat_id"], "42")
        self.assertIn("Subj", calls[0][1]["text"])
        self.assertIn("Body", calls[0][1]["text"])

    def test_telegram_needs_token_and_chat(self) -> None:
        with self.assertRaises(NotifyError):
            TelegramNotifier("", "42")
        with self.assertRaises(NotifyError):
            TelegramNotifier("TOKEN", "")


class FakeSMTP:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.started_tls = False
        self.logged_in = None
        self.sent = []

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def starttls(self) -> None:
        if self.fail:
            raise OSError("tls failed")
        self.started_tls = True

    def login(self, user: str, password: str) -> None:
        self.logged_in = (user, password)

    def send_message(self, message) -> None:
        self.sent.append(message)


class EmailTests(unittest.TestCase):
    def test_email_sends_with_tls_and_login(self) -> None:
        fake = FakeSMTP()
        notifier = EmailNotifier(
            host="smtp.example",
            port=587,
            sender="me@example.com",
            to="you@example.com",
            user="me",
            password="secret",
            smtp_factory=lambda host, port: fake,
        )
        notifier.send("Subj", "Body")
        self.assertTrue(fake.started_tls)
        self.assertEqual(fake.logged_in, ("me", "secret"))
        self.assertEqual(len(fake.sent), 1)
        self.assertEqual(fake.sent[0]["Subject"], "Subj")

    def test_email_without_user_skips_login(self) -> None:
        fake = FakeSMTP()
        notifier = EmailNotifier(
            host="smtp.example",
            port=25,
            sender="me@example.com",
            to="you@example.com",
            use_tls=False,
            smtp_factory=lambda host, port: fake,
        )
        notifier.send("Subj", "Body")
        self.assertFalse(fake.started_tls)
        self.assertIsNone(fake.logged_in)

    def test_email_wraps_smtp_errors(self) -> None:
        notifier = EmailNotifier(
            host="smtp.example",
            port=587,
            sender="me@example.com",
            to="you@example.com",
            smtp_factory=lambda host, port: FakeSMTP(fail=True),
        )
        with self.assertRaises(NotifyError) as ctx:
            notifier.send("Subj", "Body")
        self.assertIn("email", str(ctx.exception))

    def test_email_needs_config(self) -> None:
        with self.assertRaises(NotifyError):
            EmailNotifier(host="", port=587, sender="a@b.c", to="d@e.f")


class BuildNotifierTests(unittest.TestCase):
    def test_build_console(self) -> None:
        self.assertIsInstance(build_notifier("console", {}), ConsoleNotifier)

    def test_build_webhook_reads_env(self) -> None:
        notifier = build_notifier("webhook", {"ROLE_RADAR_WEBHOOK_URL": "https://hooks.example/x"})
        self.assertIsInstance(notifier, WebhookNotifier)

    def test_build_webhook_missing_env_raises(self) -> None:
        with self.assertRaises(NotifyError):
            build_notifier("webhook", {})

    def test_build_telegram_missing_env_raises(self) -> None:
        with self.assertRaises(NotifyError):
            build_notifier("telegram", {})

    def test_build_email_reads_env(self) -> None:
        notifier = build_notifier(
            "email",
            {
                "ROLE_RADAR_SMTP_HOST": "smtp.example",
                "ROLE_RADAR_EMAIL_FROM": "a@b.c",
                "ROLE_RADAR_EMAIL_TO": "d@e.f",
            },
        )
        self.assertIsInstance(notifier, EmailNotifier)

    def test_build_unknown_channel_raises(self) -> None:
        with self.assertRaises(NotifyError):
            build_notifier("carrier-pigeon", {})


if __name__ == "__main__":
    unittest.main()
