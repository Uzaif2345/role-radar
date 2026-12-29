# role-radar — score recruiter messages, alert on real fits, draft the reply

## The problem

Recruiters reach out on LinkedIn, and job leads arrive in a dozen inboxes. Two things go wrong:

- **Good messages get buried.** A recruiter note sits between notifications; by the time you read it, the role is
  old or the recruiter has moved on.
- **Fit is slow to judge — and auto-replying is risky.** Opening every message, deciding whether the role fits your
  skills, checking which of your projects to mention, and writing a reply takes minutes each. Automating the reply
  end-to-end is worse: one wrong message sent to a recruiter is a real cost.

And the part of you that actually gets the reply — your portfolio — is not connected to the inbox at all.

`role-radar` is a small, local agent that connects the two. It reads a feed of incoming opportunities, scores each
one against your profile and portfolio, explains the score, names the project to lead with, drafts a reply, and
alerts you **only when the message is worth your time**. Nothing is ever sent back to a recruiter without your
explicit approval.

## What it does

- **Reads feeds** — opportunities from JSON, JSONL or CSV files (a LinkedIn data export, saved recruiter emails,
  or a list you build by hand). Column names are mapped flexibly.
- **Scores each message against your profile** — deterministic, explainable rules: role title, skills, seniority
  fit, remote/location, recency, dealbreakers; every point has a reason.
- **Picks the project to lead with** — matches the message against your portfolio projects' keywords and says
  which one to mention first.
- **Alerts only on real fits** — anything at or above `--min-score` (default 40) goes to a pluggable channel:
  console, webhook, Telegram or email.
- **Never alerts twice** — each message gets a stable id; re-importing the same feed is a no-op.
- **Keeps a decision log** — SQLite store of every opportunity, score, status and action history.
- **Approval workflow** — `approve` writes the draft reply to `outbox/<id>.reply.txt`; `reject --note` records why;
  `deliver` is a dry run unless you add `--send`.
- **Offline `--demo`** — a sample profile and five sample opportunities play the whole flow: scan, alert, skip,
  approve, reject. No key, no network.
- **104 unit tests** — scoring rules, feed parsing, store and decision log, draft text, every notifier channel, CLI.

## How the score works

Scoring is a weighted checklist, not a model call. Same profile + same message = same score and same reasons.

| Signal | Points | Rule |
| --- | --- | --- |
| Role title | +25 | one of your target roles appears in the title |
| Role title (partial) | +12 | a word (≥4 letters) of a target role appears in the title |
| Skills | +8 each, up to +40 | each profile skill found as a whole word or phrase in title + text |
| Seniority match | +5 | the message asks for your level |
| Seniority gap | −10 | the message asks for a higher level than yours |
| Remote | +10 | "remote" appears |
| Location | +10 | one of your locations appears (when "remote" does not) |
| Recent | +5 / +2 | received ≤7 days / ≤30 days ago |
| Dealbreaker | −40 each | a dealbreaker phrase appears (unpaid, commission only, …) |

The total is clamped to 0–100 and banded: **hot ≥ 70**, **warm ≥ 40**, **cold < 40**. A new message is alerted when
its score is at or above `--min-score` (default 40) and it has never been alerted before.

Matching is whole-word and case-insensitive, with an optional plural: `agent` matches `agents`, `llm` matches
`llms`, and `sql` does **not** match `nosql`.

## Architecture

```
 feed files (.json / .jsonl / .csv)      profile.json + portfolio projects
                │                                        │
                ▼                                        ▼
          ingest.py ──▶ Opportunity ─────────▶  scoring.py ──▶ FitScore (total, band, reasons)
                                                         │
                                                         ▼
                                        store.py — SQLite: opportunities + actions
                                                         │
               score ≥ min-score and never alerted ──────┼──▶ notify.py
                                                         │       console · webhook · telegram · email
                                                         │
                     approve ──▶ draft.py ──▶ outbox/<id>.reply.txt
                     reject  ──▶ decision recorded with a note
                     deliver ──▶ dry run by default; --send emails / webhooks the approved draft
```

- `models.py` — `Profile`, `Project`, `Opportunity`, `FitScore`, `Reason` dataclasses and validation
- `ingest.py` — feed loading (JSON / JSONL / CSV), flexible column aliases, stable ids
- `scoring.py` — phrase matching, seniority detection, weighted rule scoring with reasons
- `draft.py` — the reply template (greeting, matched skills, lead project, portfolio link)
- `store.py` — SQLite store: upsert, status transitions, action log, filters, counts
- `notify.py` — alert formatting and the four channels behind one `send(subject, body)` shape
- `demo.py` — sample profile and opportunities for the offline demo
- `cli.py` — `scan`, `list`, `show`, `approve`, `reject`, `deliver`, `demo`
- `config.py`, `logging_utils.py` — `.env` loading, JSON-lines logs to stderr

## Quickstart

Python 3.10+; **standard library only** (tested on 3.12). Run from the project root.

```bash
# offline demo — the whole flow on sample data
python3 -m role_radar demo

# scan the example feed into a local store
python3 -m role_radar scan examples/opportunities.json \
    --profile examples/profile.example.json --now 2026-12-29T04:00:00Z

# what is in the store
python3 -m role_radar list

# one opportunity in detail, with its reasons and a draft reply
python3 -m role_radar show opp-001 --profile examples/profile.example.json

# approve (writes outbox/opp-001.reply.txt — sends nothing)
python3 -m role_radar approve opp-001 --profile examples/profile.example.json

# preview delivery (dry run), then send once you mean it
python3 -m role_radar deliver opp-001
python3 -m role_radar deliver opp-001 --send

# say no with a reason
python3 -m role_radar reject opp-004 --note "seniority gap — not a fit"

# tests
python3 -m unittest discover        # 104 tests
```

Exit codes: `0` ok · `1` runtime error (e.g. channel failed) · `2` usage or configuration error.

## Sample run

Real output of `python3 -m role_radar demo`:

```text
Role Radar demo — 5 sample opportunities, profile: Sample Candidate
(offline: invented sample profile and messages; console alerts)

[HOT 77] AI Engineer, Agentic Systems — Nimbus Labs
From: Priya Raman (linkedin)
Received: 2026-12-27
Score: 77/100 (hot)
Why: role title: title matches your 'ai engineer' target (+25) · skills: python, llm, agents, sqlite (+32) · seniority match: asks for junior, which is your level (+5) · remote: mentions remote work (+10) · recent: 2d old (+5)
Lead with: agent-guard
---
Hi — I'm hiring an AI engineer to build tool-using agents in Python with SQLite and LLM providers. You'd work on tool calling, evaluation and tracing. Fully remote, junior-friendly. Saw your portfolio and thought it was a fit.
---
Open: role-radar show opp-001  ·  approve: role-radar approve opp-001  ·  decline: role-radar reject opp-001

[WARM 64] Junior Backend Engineer (Python) — Kite Systems
From: Daniel Osei (linkedin)
Received: 2026-11-25
Score: 64/100 (warm)
Why: role title: title matches your 'backend engineer' target (+25) · skills: python, sqlite, docker (+24) · seniority match: asks for junior, which is your level (+5) · location: mentions karachi (+10)
---
We're hiring a junior backend engineer. Stack: Python, SQLite and Docker, with a small team in Karachi. Would you be open to a chat?
---
Open: role-radar show opp-002  ·  approve: role-radar approve opp-002  ·  decline: role-radar reject opp-002

[WARM 48] Data Engineer — Cedar Health
From: Sara Malik (linkedin)
Received: 2026-12-29
Score: 48/100 (warm)
Why: role title (partial): title shares 'engineer' with your 'ai engineer' target (+12) · skills: python, web scraping (+16) · seniority match: asks for junior, which is your level (+5) · remote: mentions remote work (+10) · recent: today (+5)
---
Contract data engineer for 6 months, remote-friendly: Python, SQL and web scraping for a healthcare data pilot. Would love a junior profile with real projects.
---
Open: role-radar show opp-005  ·  approve: role-radar approve opp-005  ·  decline: role-radar reject opp-005


scanned 5 · new 5 · alerted 3 · below threshold 2

Re-scanning the same feed does not alert again:
new 0 · alerted 0 · already seen 5

approve opp-001 — writes a draft reply, sends nothing:
----------------------------------------
Subject: Re: AI Engineer, Agentic Systems — Nimbus Labs

Hi Priya,

Thanks for reaching out about the AI Engineer, Agentic Systems role at Nimbus Labs.
I'm a CS student building agentic AI tools. My hands-on work covers python, llm, agents and sqlite.
One project that lines up well is agent-guard — a guarded tool-using agent loop with step and token caps, tool timeouts and a JSONL trace.
I'd be glad to share more or set up a short call — my work is at https://github.com/example.

Best,
Sample Candidate
----------------------------------------
reject opp-004 — seniority gap — not a fit

store: alerted 2 · approved 1 · new 1 · rejected 1
```

The two that were not alerted: `Marketing AI Intern` scored 0 (unpaid, commission only — two dealbreakers) and
`Senior Staff Engineer` scored 23 (seniority gap for a junior profile).

## Alert channels

Pick one with `--channel` or `ROLE_RADAR_CHANNEL` (default `console`). A channel that is not configured fails with a
clear message (exit code 2); an alert that cannot be delivered is reported per item and the scan exits 1.

| Channel | Needs | Notes |
| --- | --- | --- |
| `console` | nothing | prints the alert to stdout (used by the demo) |
| `webhook` | `ROLE_RADAR_WEBHOOK_URL` | POSTs `{"subject", "body"}` as JSON — Zapier, n8n, your own bot, WhatsApp relay |
| `telegram` | `ROLE_RADAR_TELEGRAM_TOKEN`, `ROLE_RADAR_TELEGRAM_CHAT_ID` | sends to your Telegram chat via the Bot API |
| `email` | `ROLE_RADAR_SMTP_HOST`, `ROLE_RADAR_EMAIL_FROM`, `ROLE_RADAR_EMAIL_TO` (+ user/password) | sends over SMTP with STARTTLS |

Copy `.env.example` to `.env` to set them.

## Feeds

Each feed file is JSON (a list, or `{"opportunities": [...]}`), JSONL (one object per line) or CSV with a header
row. Column names are mapped flexibly — any of the aliases below works:

| Field | Aliases | Required |
| --- | --- | --- |
| `title` | title, role, position, role_title, subject | yes |
| `text` | text, body, message, content, snippet | yes |
| `sender` | sender, from, recruiter, sender_name | no |
| `company` | company, organisation, organization, employer | no |
| `received_at` | received_at, received, date, sent_at | no |
| `id` | id, opportunity_id | no — a stable hash is made from the content |
| `source` | source | no — defaults to the feed file name |
| `url` | url, link | no |

Example row:

```json
{"sender": "Priya Raman", "company": "Nimbus Labs", "title": "AI Engineer",
 "text": "Hiring for tool-using agents in Python...", "received_at": "2026-12-27"}
```

There is no LinkedIn API call in this project: you feed it what you export. A LinkedIn data export, saved recruiter
emails, or a small collector (IMAP, browser export, webhook) can all write one of these files.

## Profile format

`examples/profile.example.json` is a complete example:

```json
{
  "name": "Sample Candidate",
  "headline": "CS student building agentic AI tools",
  "roles": ["ai engineer", "backend engineer", "ml engineer"],
  "skills": ["python", "llm", "agents", "sqlite", "docker", "testing", "web scraping"],
  "seniority": "junior",
  "locations": ["karachi", "remote"],
  "dealbreakers": ["unpaid", "commission only", "equity only"],
  "portfolio_url": "https://github.com/example",
  "projects": [
    {"name": "agent-guard", "summary": "a guarded tool-using agent loop ...",
     "keywords": ["agent", "tool", "guardrail", "trace"]}
  ]
}
```

`seniority` is one of `intern`, `junior`, `mid`, `senior`, `staff` (or leave it empty to skip seniority scoring).
`keywords` are what the message would say if the project fit; the project with the most keyword hits is named as
the one to lead with in the alert and the draft.

## Design choices and trade-offs

- **Rules, not a model, for the score.** No key, no network, fully deterministic, every point explained — and
  testable. Trade-off: keyword matching misses paraphrases ("we need someone who builds autonomous tools" with no
  keyword from your profile). The score is a first filter; an optional LLM re-rank is a natural next step.
- **The alert is the product, not the reply.** A recruiter message arriving once is worth a ping only if it fits;
  alerting on everything trains you to ignore it. Trade-off: a threshold you tune (`--min-score`, default 40).
- **Nothing is sent without an approval step.** `approve` only writes a draft file; `deliver` is a dry run until
  `--send`. Trade-off: one extra command per reply — deliberately.
- **Stable ids from content.** Re-importing the same export never re-alerts, even without an id column.
- **A local SQLite store.** No server, no account; the whole decision history is one file you can inspect.
- **Channels behind one interface.** Adding a channel is one class with `send(subject, body)`; the scan code does
  not change.
- **Alerts are plain text.** They read the same in a terminal, a Telegram message or an email.

## Limitations

- Keyword scoring is literal — synonyms and paraphrase are missed; ranking is by score only.
- No LinkedIn connector: real feeds come from an export or a small collector you run.
- Delivery sends the draft as-is; there is no thread tracking, follow-up reminder or reply parser.
- One profile, one local store; SQLite is not built for concurrent writers.
- Scheduled runs are yours to set up (cron / a task scheduler) — the CLI is the unit of work.

## What's next

- an optional LLM re-rank (or embeddings) on top of the rule score for recall
- an email (IMAP) and browser-export reader for feeds
- follow-up reminders: nudge when an alerted opportunity has no reply after N days
- a one-page digest of the week from the decision log (alerts, approvals, rejections, response rate by band)
