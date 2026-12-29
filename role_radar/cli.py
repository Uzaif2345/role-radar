"""Command line interface for role-radar."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import __version__
from .config import (
    DEFAULT_CHANNEL,
    DEFAULT_DB,
    DEFAULT_MIN_SCORE,
    DEFAULT_OUTBOX,
    load_env_files,
)
from .demo import DEMO_NOW, DEMO_OPPORTUNITIES, DEMO_PROFILE
from .draft import draft_reply, draft_subject
from .ingest import IngestError, load_opportunities, parse_rows
from .logging_utils import setup_logging
from .models import FitScore, Opportunity, Profile, ProfileError
from .notify import ConsoleNotifier, NotifyError, build_notifier, format_alert
from .scoring import parse_date, score_opportunity
from .store import Store, StoreError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2


def load_profile(path: str) -> Profile:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Profile.from_dict(data)


def _row_to_opportunity(row: dict[str, Any]) -> Opportunity:
    return Opportunity(
        id=row["id"],
        source=row["source"],
        sender=row["sender"],
        company=row["company"],
        title=row["title"],
        text=row["text"],
        received_at=row["received_at"],
        url=row["url"],
    )


def _row_to_fit(row: dict[str, Any]) -> FitScore:
    return FitScore(
        total=int(row["score"]),
        band=row["band"],
        reasons=[],
        matched_skills=list(json.loads(row["matched_skills"])),
        lead_project=row["lead_project"],
    )


def _print_scan_summary(scanned: int, new: int, alerted: int, below: int, seen: int, failed: int) -> None:
    parts = [f"scanned {scanned}", f"new {new}", f"alerted {alerted}", f"below threshold {below}"]
    if seen:
        parts.append(f"already seen {seen}")
    if failed:
        parts.append(f"notify failed {failed}")
    print(" · ".join(parts))


def cmd_scan(args: argparse.Namespace) -> int:
    try:
        profile = load_profile(args.profile)
    except OSError as exc:
        print(f"error: cannot read profile: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except (json.JSONDecodeError, ProfileError) as exc:
        print(f"error: invalid profile: {exc}", file=sys.stderr)
        return EXIT_USAGE

    try:
        notifier = build_notifier(args.channel)
    except NotifyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if args.json and isinstance(notifier, ConsoleNotifier):
        # keep stdout clean for the JSON summary
        notifier = ConsoleNotifier(sys.stderr)

    opportunities: list[Opportunity] = []
    try:
        for feed in args.feeds:
            opportunities.extend(load_opportunities(feed))
    except IngestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    now = None
    if args.now:
        now = parse_date(args.now)
        if now is None:
            print(f"error: --now is not a date: {args.now}", file=sys.stderr)
            return EXIT_USAGE

    store = Store(args.db)
    scanned = len(opportunities)
    new = alerted = below = seen = failed = 0
    items: list[dict[str, Any]] = []
    try:
        for opportunity in opportunities:
            fit = score_opportunity(opportunity, profile, now=now)
            is_new = store.upsert(opportunity, fit)
            if is_new:
                new += 1
            else:
                seen += 1
            status = "new"
            if fit.total >= args.min_score:
                if not store.has_action(opportunity.id, "alerted"):
                    subject, body = format_alert(opportunity, fit)
                    try:
                        notifier.send(subject, body)
                    except NotifyError as exc:
                        failed += 1
                        print(
                            f"warning: alert for {opportunity.id} not delivered: {exc}",
                            file=sys.stderr,
                        )
                    else:
                        alerted += 1
                        store.set_status(opportunity.id, "alerted")
                        status = "alerted"
                row = store.get(opportunity.id)
                if row is not None:
                    status = row["status"]
            else:
                if is_new:
                    below += 1
                row = store.get(opportunity.id)
                if row is not None:
                    status = row["status"]
            items.append(
                {
                    "id": opportunity.id,
                    "title": opportunity.title,
                    "company": opportunity.company,
                    "score": fit.total,
                    "band": fit.band,
                    "status": status,
                }
            )
    finally:
        store.close()

    if args.json:
        print(
            json.dumps(
                {
                    "scanned": scanned,
                    "new": new,
                    "alerted": alerted,
                    "below_threshold": below,
                    "already_seen": seen,
                    "notify_failed": failed,
                    "items": items,
                },
                indent=2,
            )
        )
    else:
        _print_scan_summary(scanned, new, alerted, below, seen, failed)
    return EXIT_OK if failed == 0 else EXIT_ERROR


def cmd_list(args: argparse.Namespace) -> int:
    store = Store(args.db)
    try:
        rows = store.list(status=args.status, min_score=args.min_score)
    finally:
        store.close()
    if args.json:
        print(json.dumps(rows, indent=2))
        return EXIT_OK
    if not rows:
        print("no opportunities")
        return EXIT_OK
    print(f"{'ID':<16} {'SCORE':>5}  {'BAND':<5} {'STATUS':<9} TITLE")
    for row in rows:
        company = f" — {row['company']}" if row["company"] else ""
        print(
            f"{row['id']:<16} {row['score']:>5}  {row['band']:<5} {row['status']:<9} "
            f"{row['title']}{company}"
        )
    return EXIT_OK


def cmd_show(args: argparse.Namespace) -> int:
    store = Store(args.db)
    try:
        row = store.get(args.id)
        actions = store.actions_for(args.id)
    finally:
        store.close()
    if row is None:
        print(f"error: no opportunity with id '{args.id}'", file=sys.stderr)
        return EXIT_USAGE

    company = f" — {row['company']}" if row["company"] else ""
    print(f"{row['title']}{company}")
    print(f"id: {row['id']} · score: {row['score']}/100 ({row['band']}) · status: {row['status']}")
    print(f"from: {row['sender'] or 'unknown'} ({row['source'] or 'feed'})")
    if row["received_at"]:
        print(f"received: {row['received_at']}")
    if row["url"]:
        print(f"link: {row['url']}")
    print("why:")
    for reason in json.loads(row["reasons"]):
        detail = f": {reason['detail']}" if reason.get("detail") else ""
        print(f"  {reason['points']:+d}  {reason['label']}{detail}")
    skills = json.loads(row["matched_skills"])
    print(f"matched skills: {', '.join(skills) if skills else 'none'}")
    print(f"lead with: {row['lead_project'] or 'none'}")
    if actions:
        print("history:")
        for action in actions:
            note = f" — {action['note']}" if action["note"] else ""
            print(f"  {action['at']}  {action['action']}{note}")

    if args.profile:
        try:
            profile = load_profile(args.profile)
        except OSError as exc:
            print(f"error: cannot read profile: {exc}", file=sys.stderr)
            return EXIT_USAGE
        except (json.JSONDecodeError, ProfileError) as exc:
            print(f"error: invalid profile: {exc}", file=sys.stderr)
            return EXIT_USAGE
        opportunity = _row_to_opportunity(row)
        fit = _row_to_fit(row)
        print()
        print("draft reply:")
        print("-" * 40)
        print(draft_subject(opportunity, profile))
        print()
        print(draft_reply(opportunity, profile, fit).rstrip())
    return EXIT_OK


def cmd_approve(args: argparse.Namespace) -> int:
    store = Store(args.db)
    try:
        row = store.get(args.id)
        if row is None:
            print(f"error: no opportunity with id '{args.id}'", file=sys.stderr)
            return EXIT_USAGE
        if row["status"] in ("approved", "delivered"):
            print(f"{args.id} is already {row['status']} — nothing to do")
            return EXIT_OK
        if row["status"] == "rejected":
            print(f"error: {args.id} was rejected; reject is a decision, not a toggle", file=sys.stderr)
            return EXIT_USAGE
        try:
            profile = load_profile(args.profile)
        except OSError as exc:
            print(f"error: cannot read profile: {exc}", file=sys.stderr)
            return EXIT_USAGE
        except (json.JSONDecodeError, ProfileError) as exc:
            print(f"error: invalid profile: {exc}", file=sys.stderr)
            return EXIT_USAGE

        opportunity = _row_to_opportunity(row)
        fit = _row_to_fit(row)
        subject = draft_subject(opportunity, profile)
        body = draft_reply(opportunity, profile, fit)

        outbox = Path(args.outbox)
        outbox.mkdir(parents=True, exist_ok=True)
        path = outbox / f"{row['id']}.reply.txt"
        path.write_text(f"Subject: {subject}\n\n{body}", encoding="utf-8")

        store.set_status(row["id"], "approved")
        print(f"approved {row['id']} — draft written to {path}")
        print()
        print(f"Subject: {subject}")
        print()
        print(body.rstrip())
        return EXIT_OK
    finally:
        store.close()


def cmd_reject(args: argparse.Namespace) -> int:
    store = Store(args.db)
    try:
        if store.get(args.id) is None:
            print(f"error: no opportunity with id '{args.id}'", file=sys.stderr)
            return EXIT_USAGE
        store.set_status(args.id, "rejected", args.note or "")
    finally:
        store.close()
    note = f" — {args.note}" if args.note else ""
    print(f"rejected {args.id}{note}")
    return EXIT_OK


def cmd_deliver(args: argparse.Namespace) -> int:
    store = Store(args.db)
    try:
        row = store.get(args.id)
        if row is None:
            print(f"error: no opportunity with id '{args.id}'", file=sys.stderr)
            return EXIT_USAGE
        if row["status"] != "approved":
            print(
                f"error: {args.id} is {row['status']}; approve it before delivering",
                file=sys.stderr,
            )
            return EXIT_USAGE

        path = Path(args.outbox) / f"{row['id']}.reply.txt"
        if not path.exists():
            print(f"error: no draft file at {path} — run approve again", file=sys.stderr)
            return EXIT_USAGE
        raw = path.read_text(encoding="utf-8")
        if raw.startswith("Subject:"):
            first, _, rest = raw.partition("\n")
            subject = first[len("Subject:") :].strip()
            body = rest.strip("\n")
        else:
            subject, body = f"Re: {row['title']}", raw

        if not args.send:
            print("dry run — nothing was sent. Add --send to deliver.")
            print(f"Subject: {subject}")
            print()
            print(body.rstrip())
            return EXIT_OK

        channel = args.channel or os.environ.get("ROLE_RADAR_DELIVERY_CHANNEL", "email")
        if channel not in ("email", "webhook"):
            print(
                f"error: delivery channel must be email or webhook (got '{channel}')",
                file=sys.stderr,
            )
            return EXIT_USAGE
        try:
            notifier = build_notifier(channel)
        except NotifyError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        try:
            notifier.send(subject, body)
        except NotifyError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_ERROR

        store.set_status(row["id"], "delivered")
        print(f"delivered {row['id']} via {channel}")
        return EXIT_OK
    finally:
        store.close()


def cmd_demo(args: argparse.Namespace) -> int:
    profile = Profile.from_dict(DEMO_PROFILE)
    opportunities = parse_rows(DEMO_OPPORTUNITIES)
    now = parse_date(DEMO_NOW)
    with tempfile.TemporaryDirectory(prefix="role-radar-demo-") as tmp:
        tmpdir = Path(tmp)
        store = Store(tmpdir / "radar.sqlite3")
        notifier = ConsoleNotifier()
        try:
            print("Role Radar demo — 5 sample opportunities, profile: Sample Candidate")
            print("(offline: invented sample profile and messages; console alerts)")
            print()
            scanned = alerted = below = new = 0
            for opportunity in opportunities:
                fit = score_opportunity(opportunity, profile, now=now)
                store.upsert(opportunity, fit)
                scanned += 1
                new += 1
                if fit.total >= DEFAULT_MIN_SCORE:
                    subject, body = format_alert(opportunity, fit)
                    notifier.send(subject, body)
                    store.set_status(opportunity.id, "alerted")
                    alerted += 1
                    print()
                else:
                    below += 1
            print()
            _print_scan_summary(scanned, new, alerted, below, 0, 0)

            print()
            print("Re-scanning the same feed does not alert again:")
            again = 0
            for opportunity in opportunities:
                fit = score_opportunity(opportunity, profile, now=now)
                if store.upsert(opportunity, fit) is False and fit.total >= DEFAULT_MIN_SCORE:
                    if not store.has_action(opportunity.id, "alerted"):
                        again += 1
            print(f"new 0 · alerted {again} · already seen {len(opportunities)}")

            print()
            row = store.get("opp-001")
            if row is not None:
                fit = _row_to_fit(row)
                opportunity = _row_to_opportunity(row)
                outbox = tmpdir / "outbox"
                outbox.mkdir()
                path = outbox / "opp-001.reply.txt"
                body = draft_reply(opportunity, profile, fit)
                path.write_text(
                    f"Subject: {draft_subject(opportunity, profile)}\n\n{body}", encoding="utf-8"
                )
                store.set_status("opp-001", "approved")
                print("approve opp-001 — writes a draft reply, sends nothing:")
                print("-" * 40)
                print(f"Subject: {draft_subject(opportunity, profile)}")
                print()
                print(body.rstrip())
                print("-" * 40)

            store.set_status("opp-004", "rejected", "seniority gap — not a fit")
            print("reject opp-004 — seniority gap — not a fit")
            print()
            counts = store.counts()
            summary = " · ".join(f"{key} {counts[key]}" for key in sorted(counts))
            print(f"store: {summary}")
        finally:
            store.close()
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="role-radar",
        description="Score recruiter messages against your profile and portfolio, alert you on real "
        "fits, and draft replies that wait for your approval.",
    )
    parser.add_argument("--version", action="version", version=f"role-radar {__version__}")
    parser.add_argument("--log-level", default="WARNING", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="score new opportunities from one or more feeds and alert on fits")
    scan.add_argument("feeds", nargs="+", help="feed files (.json, .jsonl or .csv)")
    scan.add_argument("--profile", required=True, help="profile JSON file")
    scan.add_argument("--db", default=DEFAULT_DB, help=f"SQLite store (default: {DEFAULT_DB})")
    scan.add_argument("--min-score", type=int, default=DEFAULT_MIN_SCORE, help=f"alert threshold (default: {DEFAULT_MIN_SCORE})")
    scan.add_argument("--channel", default=os.environ.get("ROLE_RADAR_CHANNEL", DEFAULT_CHANNEL), help="alert channel: console, webhook, telegram, email")
    scan.add_argument("--now", default="", help="override the clock (ISO date) for reproducible scores")
    scan.add_argument("--json", action="store_true", help="print the scan summary as JSON")
    scan.set_defaults(func=cmd_scan)

    list_parser = sub.add_parser("list", help="list stored opportunities")
    list_parser.add_argument("--db", default=DEFAULT_DB)
    list_parser.add_argument("--status", choices=["new", "alerted", "approved", "rejected", "delivered"])
    list_parser.add_argument("--min-score", type=int)
    list_parser.add_argument("--json", action="store_true")
    list_parser.set_defaults(func=cmd_list)

    show = sub.add_parser("show", help="show one opportunity with reasons and draft")
    show.add_argument("id")
    show.add_argument("--db", default=DEFAULT_DB)
    show.add_argument("--profile", help="profile JSON file — adds the draft reply")
    show.set_defaults(func=cmd_show)

    approve = sub.add_parser("approve", help="approve an opportunity and write its draft reply")
    approve.add_argument("id")
    approve.add_argument("--profile", required=True)
    approve.add_argument("--db", default=DEFAULT_DB)
    approve.add_argument("--outbox", default=DEFAULT_OUTBOX)
    approve.set_defaults(func=cmd_approve)

    reject = sub.add_parser("reject", help="reject an opportunity and record why")
    reject.add_argument("id")
    reject.add_argument("--note", default="")
    reject.add_argument("--db", default=DEFAULT_DB)
    reject.set_defaults(func=cmd_reject)

    deliver = sub.add_parser("deliver", help="deliver an approved draft (dry run unless --send)")
    deliver.add_argument("id")
    deliver.add_argument("--db", default=DEFAULT_DB)
    deliver.add_argument("--outbox", default=DEFAULT_OUTBOX)
    deliver.add_argument("--send", action="store_true", help="actually send (default is a dry run)")
    deliver.add_argument("--channel", choices=["email", "webhook"], help="delivery channel (default: ROLE_RADAR_DELIVERY_CHANNEL or email)")
    deliver.set_defaults(func=cmd_deliver)

    demo = sub.add_parser("demo", help="run the offline demo: scan, alert, approve, reject")
    demo.set_defaults(func=cmd_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    load_env_files()
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(args.log_level)
    try:
        return args.func(args)
    except StoreError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
