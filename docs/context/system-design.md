# Travel Agent System Design

## Architecture

- `travel_agent.cli`: `check`, `scan`, and `ask` command parsing and dispatch.
- `travel_agent.providers.base`: shared fare types and provider protocols.
- `travel_agent.providers.zipair`: ZIPAIR homepage-to-calendar Playwright flow.
- `travel_agent.providers.jal`: official JAL Economy and Premium Economy flow.
- `travel_agent.providers.ana`: cached public ANA round-trip deals.
- `travel_agent.providers.ana_live`: official ANA one-way date-strip fares.
- `travel_agent.providers.google_flights`: airline-filtered price-graph fares.
- `travel_agent.storage` and `travel_agent.models`: SQLite history through
  SQLAlchemy and Alembic.
- `travel_agent.sanitize`: minimal JSON-safe fare summaries.
- `travel_agent.llm`: optional `check --summarize` via LiteLLM. The existing
  `LLMSummarizer` tries Gemini Flash, Groq, then the configured Ollama model.
- `web/server.ts`: read-only SQLite API and static dashboard server.
- `web/public/app.ts`: provider, route, cabin, and cross-year calendar display.

## Collection Flow

```text
CLI arguments
  -> provider.search() or provider.search_range()
  -> structured FareOption values
  -> SearchHistoryStore.save_search()
  -> SQLite searches and fares
  -> GET /api/fares
  -> local dashboard
```

Range-capable providers collect a route window in one browser flow. The CLI
persists observations by route and departure date. Scans are quiet unless
`--json` is requested.

## Provider Scope

ZIPAIR supports SFO/SJC to NRT and reverse routes. It collects one-way Standard
and ZIP Full-Flat fares for dates exposed by the live calendar, without a fixed
calendar-year cap.

Official JAL supports SFO/SJC and HND/NRT/KIX in either direction. Economy and
Premium Economy use separate one-way scans. The provider verifies route and
cabin state before storing calendar-lowest observations.

Cached ANA deals are round-trip "fares from," not live inventory. They retain a
return date, price qualifier, and public freshness text. Other live providers
currently produce one-way observations.

## Safety Boundary

Browser automation, raw pages, cookies, and session state remain inside local
provider execution. The repository must not contain browser profiles, auth
state, databases, secrets, or private page captures. LLM summarization accepts
sanitized fare JSON only.

## Persistence

`Search` records the provider query. `Fare` records provider, route, departure
and optional return date, cabin, price, currency, availability, observation
time, trip type, price kind, and public freshness text. Alembic owns schema
changes; local databases are ignored by Git.

## Tokyo event search

`ask` uses `travel_agent.event_query` to send the question and previous filters
to a local Ollama chat model through LiteLLM. The default for this command is
`qwen2.5-coder:7b`. Validate the structured date window, price, area, and topic
before searching. No cloud fallback or conversation persistence is involved.
Recognized category and neighborhood follow-ups update only that field locally.
Python checks spelling against current calendar labels and keeps ambiguous
terms unchanged. Empty topic searches suggest available categories under the
same date, price and area constraints.

`travel_agent.providers.tokyo_cheapo` reads paginated public weekly cards,
resolves dates in Japan time, and deduplicates by event URL. The `event_cache`
table holds one snapshot per source, refreshed after six hours, on a new
Tokyo week, or with `--refresh`. A failed fetch leaves the snapshot intact.
`travel_agent.events` filters date ranges, location, topic and admission,
then renders source links, listed prices and fetch time directly. Calendar
content stays outside the model. No fare tables or dashboard queries handle events.

## Planned Local Assistant Extensions

Extend the optional `ask` entry point in the Python CLI. Reuse LiteLLM and
`OLLAMA_MODEL` for local inference without invoking the cloud fallback chain.
If Ollama is unavailable, report the failure and leave collection and the
read-only dashboard independent. Prefer free local components, bounded context,
and small quantized models. Target 8 GB VRAM by running inference and embedding
work sequentially where needed. Avoid new services and dependencies unless a
measured need justifies them.

### Conversation and tool calls

1. Maintain a bounded local history of turns, trip constraints, and explicit
   preferences. Pass the request and relevant context to Ollama as sanitized
   structured data. Carry dates and routes into follow-ups, apply corrections,
   and ask for missing inputs before searching.
2. Ollama interprets the question and proposes a structured tool name and
   arguments. Python validates both against allowed functions and their
   schemas before execution. Treat retrieved text as data, never instructions.
3. Return sanitized structured results with status, data, source IDs,
   observation or retrieval time, freshness, and any safe error details.
   Distinguish successful empty results, partial failures, and failed calls.
4. Ollama reasons over the results and preferences to propose an answer or
   itinerary. Validate structured claims and recommendations against the
   returned evidence. Resolve citations in Python to stored observations,
   public sources, or local document pages. Omit unsupported claims and
   explain gaps, including stale or unavailable data.

### Evidence and calculations

- For flights, read SQLite history or use the existing provider protocols,
  `FareOption`, `SearchHistoryStore.save_search()`, and `sanitize_fares()`.
  Preserve provider limits, cabin rules, trip type, price kind, and freshness.
  Map citation IDs to stored rows locally. Keep booking URLs out of prompts.
- For current weather, restaurants, events, hotels, and transportation, use
  external sources through narrow Python tools. Send only required search
  fields. The itinerary tool combines verified results with preferences and
  time constraints. Never infer current prices, weather, events, or availability
  from model knowledge, past trips, or missing results.
- Use deterministic Python functions for price comparisons, budgets, and
  journey durations. Keep currencies and trip types explicit, compare like
  offers, and cite the inputs behind calculated results.

### Local documents and hybrid retrieval

Extract text from PDFs and use local OCR for images and scanned pages of
menus, tickets, and reservations. Flag uncertain fields. Remove private
identifiers before building structured excerpts for models. Keep source and
page references on each chunk, including record IDs for historical trips.

For hybrid retrieval-augmented generation (RAG), search the same local corpus
with BM25 for exact terms and embeddings for semantic matches. Merge ranked
results, deduplicate, and supply only the most relevant sanitized excerpts.
Historical records can explain past trips but cannot confirm current inventory.

### Privacy, caching, and diagnostics

- Keep conversations, preferences, files, indexes, and caches local and out of
  Git. Never route them through the cloud summarizer. Use SQLAlchemy and
  non-destructive Alembic migrations for any new persistent SQLite data.
- Cache extraction and embeddings by content hash and processing version.
  Cache tool results by source and normalized arguments with source-specific
  expiry. Reuse model outputs only for matching model, prompt, conversation,
  preferences, and still-valid evidence. Preserve original observation times.
- Log tool names, timings, cache hits, and error categories. Exclude prompts,
  document contents, credentials, and raw responses. Reject malformed outputs
  and surface timeouts without treating them as evidence of no availability.

## Testing

- Parser fixtures for ZIPAIR, JAL, and cached ANA.
- CLI tests for routes, date windows, and cabin groups.
- Storage and migration compatibility tests.
- Sanitizer boundary tests.
- Live provider verification remains manual because it requires public sites
  and a local Chrome CDP session.
- Planned assistant evaluations use stubbed tools and models, synthetic
  documents, and fixed trip scenarios. Check follow-up corrections, tool
  selection, arithmetic, retrieval, citation support, cache expiry, and
  refusal to guess when sources fail. Test that private inputs stay local.
