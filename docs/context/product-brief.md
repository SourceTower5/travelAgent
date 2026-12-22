# Travel Agent Product Brief

## Vision

Build a local-first personal travel agent that monitors public fare calendars,
stores inspectable observations, and keeps browser sessions, cookies, raw HTML,
and credentials out of cloud models. Extend it with an optional local assistant
that helps plan trips to Japan and shows the evidence behind its suggestions.

## Current State

The Python 3.12 `travel-agent` CLI supports single-date checks and date-range
scans. It stores fare history in SQLite through SQLAlchemy and Alembic and serves
a read-only local dashboard.

The optional `ask` command answers questions about Tokyo Cheapo events from
today through Sunday in Japan. Local Ollama interprets questions and chat
follow-ups. Python filters listings and shows source links and fetch time.

Implemented collection paths include:

- ZIPAIR one-way Standard and ZIP Full-Flat calendar fares.
- Official JAL one-way Economy and Premium Economy adjacent-date fares.
- Cached ANA round-trip public deals.
- Official ANA one-way fares and ANA/JAL-filtered Google Flights fares.

Browser providers reuse a local Chrome session over CDP. They do not log in,
book travel, bypass access controls, or send browser state to an LLM.

## Current Search Intent

- Origins: SFO and SJC.
- Destinations: NRT and HND where supported.
- Passengers: one adult.
- Date windows: supplied explicitly by the user.
- Current cherry-blossom window: 2027-03-20 through 2027-04-12.
- ZIPAIR cabins: Standard and ZIP Full-Flat.
- Official JAL cabins: Economy and Premium Economy, scanned separately.
- Trip type: one-way for ZIPAIR and official JAL.

## Product Principles

- Local-first collection and storage.
- Provider modules own browser automation and parsing details.
- LLMs receive only sanitized structured summaries.
- Every displayed fare traces back to a stored observation.
- Provider failures are explicit and never masquerade as empty results.
- Each provider parser has safe, session-free fixture coverage.

## Planned Japan Travel Assistant

- Ask travel questions in natural language and refine them over multiple
  turns. For example, after comparing SFO and SJC flights for a date window,
  ask “What if I fly Premium Economy?” and keep the routes and dates.
- Use flight, hotel, weather, restaurant, event, and transportation tools to
  build itineraries around preferences such as budget, diet, and travel pace.
  Explain how each recommendation fits. Use Python for price comparisons,
  trip totals, and travel times.
- Read menus, tickets, and reservations from images and PDFs locally. Find
  details across travel documents and past trips by exact terms or meaning.
- Cite sources for factual answers and recommendations. Show when prices
  were observed and distinguish historical deals from current offers. Never
  invent prices, weather, events, or availability. Say what could not be
  verified and ask for missing trip details.

Use external sources for current facts and local Ollama for interpretation,
reasoning, and recommendations. Keep conversations, preferences, and documents
local. Prefer free options that fit 8 GB of VRAM. Fare checks, scans, and the
read-only dashboard must remain usable without the assistant.

## Next Milestones

- Persist saved watches and watch-run status.
- Compare observations against the previous successful run.
- Add optional local notifications and scheduling.
- Consider round-trip JAL collection as a separate provider workflow.
- Extend the [assistant roadmap](implementation-roadmap.md) from Tokyo events
  to cited answers about stored fares.
