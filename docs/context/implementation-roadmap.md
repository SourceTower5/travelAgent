# Travel Agent Implementation Roadmap

## Completed

- Python CLI with single-date and range scans.
- ZIPAIR Standard and Full-Flat calendar collection.
- Official JAL Economy and Premium Economy calendar collection.
- Cached and live ANA collection paths.
- ANA/JAL-filtered Google Flights collection.
- SQLite history with Alembic migrations.
- Read-only multi-provider, cross-year fare dashboard.
- Safe provider parser fixtures and sanitizer tests.
- Local Ollama `ask` command for Tokyo Cheapo weekly events, including chat
  follow-ups, source links, date and price filtering, and a SQLite cache.

## Next: Saved Watches

- Add `TripWatch` and `WatchRun` models with a non-destructive migration.
- Create, list, disable, and run saved watches.
- Record provider errors, fare counts, and cheapest observations.
- Preserve existing search and fare history.

## Next: Change Detection

- Compare the latest successful run with the previous successful run.
- Detect price drops, price increases, newly available cabins, and no-fare days.
- Produce stable sanitized comparison JSON.

## Later: Scheduling and Notifications

- Document non-interactive cron or task-scheduler execution.
- Add a local log/CLI notifier first.
- Keep external notification integrations optional.

## Planned: Local Japan Travel Assistant Extensions

Keep the fare-monitoring milestones above in place. Deliver the assistant
incrementally using the [system design](system-design.md). Each stage should
work with the existing CLI, SQLite history, and read-only dashboard intact.

### 1. Answer questions about stored fares

- Add optional local Ollama inference using the existing model configuration.
  Start with natural language queries over sanitized SQLite observations.
- Validate structured tool calls and answers. Cite each fare with its provider,
  observation time, and stored record. Add safe logging and error handling.
- Evaluate with fixed fare records and stubbed model responses. Verify that
  cached ANA deals retain their qualifiers, missing data stays unknown, and
  an Ollama outage triggers no cloud request.

### 2. Support follow-ups and current trip planning

- Extend event chat to track trip context and user preferences locally. Reuse
  existing flight and event providers and add external lookups for weather,
  restaurants, hotels, and transportation. Cache results with source-specific expiry.
- Add Python price comparisons and travel calculations. Build a personalized
  itinerary tool that cites the evidence behind each recommendation.
- Test corrected dates, preference changes, incompatible fares, timeouts,
  and expired results. Verify that missing sources lead to explicit gaps.

### 3. Retrieve travel documents and past trips

- Process images and PDFs of menus, tickets, and reservations locally. Cache
  extracted text and embeddings and retain page or record references.
- Combine BM25 and embedding search for hybrid RAG across documents and
  historical trip information. Cite the matching passage or record.
- Evaluate exact flight numbers and paraphrased questions with synthetic
  fixtures. Check uncertain OCR, changed files, and private field removal.

### 4. Verify reliability and resource use

- Cache repeated inference only while context and evidence remain valid.
  Measure repeat calls, latency, and peak VRAM on an 8 GB target. Prefer
  free local models and minimize added dependencies.
- Run end-to-end evaluations for tool accuracy, calculation correctness,
  citation support, privacy, and unsupported claims. Confirm that absent or
  stale evidence never produces invented prices, weather, events, or availability.

## Deferred

- Round-trip official JAL scanning.
- Automatic booking or account login.
- Anti-bot bypasses.
