"""Built-in offline demo data: one sample profile and five sample opportunities.

Everything here is invented sample data for the demo — not real people, companies
or messages. The demo clock is fixed so the output is reproducible.
"""
from __future__ import annotations

DEMO_NOW = "2026-12-29T04:00:00+00:00"

DEMO_PROFILE: dict = {
    "name": "Sample Candidate",
    "headline": "CS student building agentic AI tools",
    "roles": ["ai engineer", "backend engineer", "ml engineer"],
    "skills": ["python", "llm", "agents", "sqlite", "docker", "testing", "web scraping"],
    "seniority": "junior",
    "locations": ["karachi", "remote"],
    "dealbreakers": ["unpaid", "commission only", "equity only"],
    "portfolio_url": "https://github.com/example",
    "projects": [
        {
            "name": "agent-guard",
            "summary": "a guarded tool-using agent loop with step and token caps, tool timeouts and a JSONL trace",
            "keywords": ["agent", "tool", "guardrail", "trace"],
        },
        {
            "name": "schema-extract",
            "summary": "schema-validated JSON extraction with a repair loop",
            "keywords": ["extraction", "json", "schema", "validation"],
        },
        {
            "name": "llm-note",
            "summary": "a resilient LLM client with retries and provider fallback",
            "keywords": ["llm", "retry", "fallback"],
        },
    ],
}

DEMO_OPPORTUNITIES: list[dict] = [
    {
        "id": "opp-001",
        "source": "linkedin",
        "sender": "Priya Raman",
        "company": "Nimbus Labs",
        "title": "AI Engineer, Agentic Systems",
        "text": (
            "Hi — I'm hiring an AI engineer to build tool-using agents in Python with SQLite "
            "and LLM providers. You'd work on tool calling, evaluation and tracing. Fully remote, "
            "junior-friendly. Saw your portfolio and thought it was a fit."
        ),
        "received_at": "2026-12-27",
        "url": "https://example.com/messages/opp-001",
    },
    {
        "id": "opp-002",
        "source": "linkedin",
        "sender": "Daniel Osei",
        "company": "Kite Systems",
        "title": "Junior Backend Engineer (Python)",
        "text": (
            "We're hiring a junior backend engineer. Stack: Python, SQLite and Docker, with a "
            "small team in Karachi. Would you be open to a chat?"
        ),
        "received_at": "2026-11-25",
    },
    {
        "id": "opp-003",
        "source": "linkedin",
        "sender": "GrowthLoop Team",
        "company": "GrowthLoop",
        "title": "Marketing AI Intern",
        "text": "Unpaid internship, commission only: help us use AI to grow social channels. Great for students!",
        "received_at": "2026-12-20",
    },
    {
        "id": "opp-004",
        "source": "linkedin",
        "sender": "MegaCorp Recruiting",
        "company": "MegaCorp",
        "title": "Senior Staff Engineer, Platform",
        "text": (
            "We are looking for a senior staff engineer with 12+ years of experience to lead our "
            "platform team in London. Python and Docker a must."
        ),
        "received_at": "2026-12-26",
    },
    {
        "id": "opp-005",
        "source": "linkedin",
        "sender": "Sara Malik",
        "company": "Cedar Health",
        "title": "Data Engineer",
        "text": (
            "Contract data engineer for 6 months, remote-friendly: Python, SQL and web scraping "
            "for a healthcare data pilot. Would love a junior profile with real projects."
        ),
        "received_at": "2026-12-29",
    },
]
