# Travel Agent Codex Handoff

## Existing project

The original ZIPAIR implementation handoff has been completed and is retained
only as a status marker.

Current capabilities:

- ZIPAIR one-way Standard and ZIP Full-Flat range scans.
- Official JAL one-way Economy and Premium Economy range scans.
- Cached ANA round-trip deals, official ANA one-way fares, and ANA/JAL-filtered
  Google Flights observations.
- Configurable future date windows, including cross-year dashboard rendering.
- SQLite persistence, migrations, sanitization, and a read-only local dashboard.
- `ask` and `ask --chat` for this week's Tokyo events. The local model parses
  questions into filters. Python reads Tokyo Cheapo, caches public listings
  for up to six hours, and renders cited results. Keep listings out of prompts.

Use [README.md](../../README.md) for current setup and commands. New work should
preserve the local-only browser safety boundary and add safe parser fixtures for
provider changes.

## Planned work

Read the [product brief](product-brief.md), [system design](system-design.md),
[roadmap](implementation-roadmap.md), and [AI requirements](ai-requirements.md)
before implementation. Inspect the relevant code and tests. Saved watches and
change detection remain the next fare-monitoring priorities.

For the next assistant milestone, answer a natural language question about
stored fares. Start with the CLI, configuration, LLM, storage, model, and
sanitizer modules in `src/travel_agent/` and the storage and sanitizer tests.
Reuse the local LiteLLM path in `event_query.py` and the CLI flow in
`events.py`. Preserve the separate `check --summarize` fallback order and
its sanitized fare JSON boundary.

For example, ask “Which one-way SFO to NRT Economy fare was cheapest in the
saved results for March 20–25, 2027?” With synthetic records, verify that
the answer cites the matching row and observation time, excludes round-trip
deals, and makes no claim about availability today.

- Keep `check`, `scan`, existing provider protocols, SQLite history, and the
  read-only TypeScript dashboard usable without Ollama. Use non-destructive
  Alembic migrations for schema changes.
- Keep conversations, preferences, and documents local. Validate tool calls
  in Python. Reuse provider logic for flight searches and Python functions
  for calculations. Use external sources for current facts and Ollama for
  interpretation and recommendations.
- Cite factual answers and recommendations. Preserve cached ANA “fares from”
  wording and freshness. Never invent prices, weather, events, or availability.
  Report missing evidence and provider failures separately.
- Add offline evaluations with synthetic fixtures as capabilities land. Include
  invalid structured output, missing sources, and an unavailable local model.
  Verify no private data reaches logs or cloud models. Run `uv run pytest`
  after implementation and keep live site checks manual.

Follow the roadmap for multi-turn planning, personalized tools, local image
and PDF processing, hybrid retrieval, and caching. Prefer free local options
that fit 8 GB VRAM and justify any new dependency.
