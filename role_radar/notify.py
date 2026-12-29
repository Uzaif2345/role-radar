"""Alert channels: console, webhook, Telegram and email.

Every notifier has the same `send(subject, body)` shape. A failing channel raises
NotifyError and the scan reports it instead of crashing.
"""
from __future__ import annotations

import json
import smtplib
import sys
import urllib.error
import urllib.request
from email.message import EmailMessage
from typing import Any, Callable, Mapping, TextIO

from .models import FitScore, Opportunity


class NotifyError(RuntimeError):
    """Raised when an alert could not be delivered."""


def _post_json(url: str, payload: dict[str, Any], timeout: float = 10.0) -> int:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError) as exc:
        raise NotifyError(f"POST {url} failed: {exc}") from exc


class ConsoleNotifier:
    """Prints the alert to stdout — the default channel and what the demo uses."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self.stream = stream or sys.stdout

    def send(self, subject: str, body: str) -> None:
        self.stream.write(f"{subject}\n")
        self.stream.write(body.rstrip() + "\n")
        self.stream.flush()


class WebhookNotifier:
    """POSTs {"subject", "body"} as JSON to any URL (Zapier, n8n, your own bot)."""

    def __init__(
        self,
        url: str,
        opener: Callable[[str, dict[str, Any]], Any] | None = None,
    ) -> None:
        if not url:
            raise NotifyError("webhook channel needs ROLE_RADAR_WEBHOOK_URL")
        self.url = url
        self._opener = opener or _post_json

    def send(self, subject: str, body: str) -> None:
        try:
            self._opener(self.url, {"subject": subject, "body": body})
        except NotifyError:
            raise
        except Exception as exc:  # a fake or real opener can fail in many ways
            raise NotifyError(f"webhook send failed: {exc}") from exc


class TelegramNotifier:
    """Sends the alert to a Telegram chat through a bot token."""

    def __init__(
        self,
        token: str,
        chat_id: str,
        opener: Callable[[str, dict[str, Any]], Any] | None = None,
    ) -> None:
        if not token or not chat_id:
            raise NotifyError(
                "telegram channel needs ROLE_RADAR_TELEGRAM_TOKEN and ROLE_RADAR_TELEGRAM_CHAT_ID"
            )
        self.url = f"https://api.telegram.org/bot{token}/sendMessage"
        self.chat_id = chat_id
        self._opener = opener or _post_json

    def send(self, subject: str, body: str) -> None:
        payload = {"chat_id": self.chat_id, "text": f"{subject}\n\n{body}"}
        try:
            self._opener(self.url, payload)
        except NotifyError:
            raise
        except Exception as exc:
            raise NotifyError(f"telegram send failed: {exc}") from exc


class EmailNotifier:
    """Sends the alert as an email over SMTP."""

    def __init__(
        self,
        host: str,
        port: int,
        sender: str,
        to: str,
        user: str = "",
        password: str = "",
        use_tls: bool = True,
        smtp_factory: Callable[[str, int], Any] | None = None,
    ) -> None:
        if not host or not sender or not to:
            raise NotifyError(
                "email channel needs ROLE_RADAR_SMTP_HOST, ROLE_RADAR_EMAIL_FROM and ROLE_RADAR_EMAIL_TO"
            )
        self.host = host
        self.port = port
        self.sender = sender
        self.to = to
        self.user = user
        self.password = password
        self.use_tls = use_tls
        self._smtp_factory = smtp_factory or smtplib.SMTP

    def send(self, subject: str, body: str) -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.sender
        message["To"] = self.to
        message.set_content(body)
        try:
            with self._smtp_factory(self.host, self.port) as client:
                if self.use_tls:
                    client.starttls()
                if self.user:
                    client.login(self.user, self.password)
                client.send_message(message)
        except Exception as exc:
            raise NotifyError(f"email send failed: {exc}") from exc


def build_notifier(channel: str, env: Mapping[str, str] | None = None) -> Any:
    """Build a notifier from a channel name and the environment."""
    import os

    source = os.environ if env is None else env
    name = (channel or "console").strip().lower()
    if name == "console":
        return ConsoleNotifier()
    if name == "webhook":
        return WebhookNotifier(source.get("ROLE_RADAR_WEBHOOK_URL", ""))
    if name == "telegram":
        return TelegramNotifier(
            source.get("ROLE_RADAR_TELEGRAM_TOKEN", ""),
            source.get("ROLE_RADAR_TELEGRAM_CHAT_ID", ""),
        )
    if name == "email":
        return EmailNotifier(
            host=source.get("ROLE_RADAR_SMTP_HOST", ""),
            port=int(source.get("ROLE_RADAR_SMTP_PORT", "587") or 587),
            sender=source.get("ROLE_RADAR_EMAIL_FROM", ""),
            to=source.get("ROLE_RADAR_EMAIL_TO", ""),
            user=source.get("ROLE_RADAR_SMTP_USER", ""),
            password=source.get("ROLE_RADAR_SMTP_PASSWORD", ""),
            use_tls=(source.get("ROLE_RADAR_SMTP_TLS", "1") or "1") != "0",
        )
    raise NotifyError(f"unknown alert channel '{channel}' (use console, webhook, telegram or email)")


def format_reasons(fit: FitScore) -> str:
    parts: list[str] = []
    for reason in fit.reasons:
        points = f"{reason.points:+d}"
        if reason.detail:
            parts.append(f"{reason.label}: {reason.detail} ({points})")
        else:
            parts.append(f"{reason.label} ({points})")
    return " · ".join(parts) if parts else "no matching signals"


def format_alert(opportunity: Opportunity, fit: FitScore) -> tuple[str, str]:
    """Subject and body text for one alert."""
    who = f" — {opportunity.company}" if opportunity.company else ""
    subject = f"[{fit.band.upper()} {fit.total}] {opportunity.title}{who}"
    sender = opportunity.sender or "unknown sender"
    lines = [
        f"From: {sender} ({opportunity.source or 'feed'})",
    ]
    if opportunity.received_at:
        lines.append(f"Received: {opportunity.received_at}")
    lines.append(f"Score: {fit.total}/100 ({fit.band})")
    lines.append(f"Why: {format_reasons(fit)}")
    if fit.lead_project:
        lines.append(f"Lead with: {fit.lead_project}")
    snippet = " ".join(opportunity.text.split())
    if len(snippet) > 400:
        snippet = snippet[:397].rstrip() + "..."
    lines += [
        "---",
        snippet,
        "---",
        f"Open: role-radar show {opportunity.id}  ·  approve: role-radar approve {opportunity.id}"
        f"  ·  decline: role-radar reject {opportunity.id}",
    ]
    return subject, "\n".join(lines)
