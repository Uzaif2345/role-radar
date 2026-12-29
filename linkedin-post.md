A recruiter message on LinkedIn is worth a reply only if the role actually fits you — and your portfolio, the thing that would get that reply, is sitting in another tab.

That's the gap behind role-radar, a small local agent I built: it connects your inbox to your portfolio.

What it does:

- reads recruiter messages and job leads from JSON/JSONL/CSV feeds (a LinkedIn data export, saved emails, anything you can map)
- scores each one against your profile and projects — role title, skills, seniority fit, remote/location, recency, dealbreakers — and explains every point
- picks which portfolio project to lead with ("this role asks for agent work → mention agent-guard")
- alerts you only when the score clears a threshold: console, webhook, Telegram or email
- dedupes by content hash, so re-importing the same feed never pings you twice
- drafts a reply that waits for your approval — nothing is ever sent to a recruiter without your yes
- logs every decision in SQLite: alerted, approved, rejected

104 unit tests, standard-library Python only, and an offline demo that plays a sample profile against five opportunities: two hot/warm alerts, two below the line, one approved with a draft, one rejected.

The lesson: in an agent that touches people's opportunities, the valuable part isn't the alert — it's the judgment in front of the alert (does this fit?) and the approval gate behind it (may I send this?). Automate the reading and the sorting; never automate the "yes".

#BuildInPublic #Python #AIAgents #LLM #AIEngineering
