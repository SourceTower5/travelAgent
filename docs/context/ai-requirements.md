Enhance my existing Japan travel agent with local AI capabilities using Ollama.

Read docs/context/ and inspect the existing codebase first.
Preserve the current architecture and reuse existing functionality.

Add the following capabilities:

- Ollama integration for local LLM inference.
- Natural language travel queries and multi-turn conversations.
- Tool calling for weather, restaurants, events, flights,
  hotels, transportation and itinerary planning.
- Personalized recommendations based on user preferences.
- Hybrid RAG using embeddings and BM25 for travel documents
  and historical trip information.
- Image and PDF processing for menus, tickets and reservations.
- Source citations for recommendations and factual answers.
- Caching to reduce redundant processing and model inference.
- Python tools for price comparisons and travel calculations.
- Structured outputs, error handling, logging and evaluations.

Use external data sources for current information and Ollama
for interpretation, reasoning and recommendations.

Never fabricate prices, weather, events or availability.

Prefer free, local solutions compatible with 8GB VRAM.
Avoid unnecessary dependencies and architectural changes.

Update the existing project documentation and implementation
roadmap to incorporate these capabilities.