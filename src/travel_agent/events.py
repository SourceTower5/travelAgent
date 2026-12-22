"""Search Tokyo Cheapo's weekly listings and render only sourced facts."""

from __future__ import annotations

import argparse
import logging
import re
import sys
import unicodedata
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from difflib import get_close_matches
from zoneinfo import ZoneInfo

from sqlalchemy.exc import SQLAlchemyError

from travel_agent.config import load_settings
from travel_agent.event_query import EventQuery, EventQueryError, interpret
from travel_agent.providers.base import ProviderSearchError
from travel_agent.providers.tokyo_cheapo import WEEK_URL, Event, weekly_events
from travel_agent.storage import SearchHistoryStore

TOKYO = ZoneInfo("Asia/Tokyo")
TTL = timedelta(hours=6)
logger = logging.getLogger(__name__)


def calendar(store: SearchHistoryStore, now: datetime, refresh: bool) -> tuple[list[Event], datetime]:
    snapshot = store.event_snapshot(WEEK_URL)
    if snapshot and not refresh:
        fetched = datetime.fromisoformat(snapshot.fetched_at)
        same_week = now.isocalendar()[:2] == fetched.isocalendar()[:2]
        if same_week and timedelta(0) <= now - fetched < TTL:
            logger.info("Using cached Tokyo Cheapo calendar")
            events = [
                Event(**{**row, "start": date.fromisoformat(row["start"]), "end": date.fromisoformat(row["end"])})
                for row in snapshot.listings
            ]
            return events, fetched

    events = weekly_events(now.date())
    rows = [
        {**asdict(event), "start": event.start.isoformat(), "end": event.end.isoformat()}
        for event in events
    ]
    store.save_event_snapshot(WEEK_URL, now, rows)
    logger.info("Cached %d Tokyo Cheapo events", len(events))
    return events, now


def _normalize(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", value.casefold()) if not unicodedata.combining(c))


def _lookup(text: str, choices: dict[str, str]) -> str | None:
    key = _normalize(text.strip())
    if key in choices:
        return choices[key]
    # Avoid guessing at short names or choosing between similar neighborhoods.
    if len(key) >= 4:
        candidates = [name for name in choices if name.count(" ") == key.count(" ")]
        close = get_close_matches(key, candidates, n=2, cutoff=0.84)
        if len(close) == 1:
            return choices[close[0]]
    return None


class CalendarFilters:
    """Resolve short edits locally so a category change cannot reset unrelated filters."""

    def __init__(self, events: list[Event]):
        self.areas = {"tokyo": "Tokyo"}
        self.topics: dict[str, str] = {}
        for event in events:
            for area in event.area.split(", "):
                if area:
                    self.areas[_normalize(area)] = area
            for category in event.category.split(", "):
                if category:
                    self.topics[_normalize(category)] = category.casefold()

    def edit(self, question: str, previous: EventQuery) -> EventQuery | None:
        text = " ".join(question.casefold().split()).strip(" ?.!")
        if text in ("reset", "reset filters", "clear filters"):
            return EventQuery()
        if text in ("all categories", "any category", "clear category", "all events"):
            return replace(previous, topic="")
        text = re.sub(r"^(?:what about|how about|switch to) ", "", text)
        category = re.fullmatch(
            r"(?:(?:change|set|update) (?:the )?)?(?:category|topic)(?: to|:)? ([\w-]+)", text
        )
        if category:
            label = category[1]
            if label in ("all", "any"):
                return replace(previous, topic="")
            return replace(previous, topic=_lookup(label, self.topics) or label)
        topic = _lookup(text, self.topics)
        area = _lookup(text, self.areas)
        if topic and not area:
            return replace(previous, topic=topic)
        if area and not topic:
            return replace(previous, area=area)
        return None

    def correct(self, query: EventQuery) -> EventQuery:
        return replace(
            query,
            topic=_lookup(query.topic, self.topics) or query.topic,
            area=_lookup(query.area, self.areas) or query.area,
        )


def matches(event: Event, query: EventQuery, start: date, end: date) -> bool:
    if event.end < start or event.start > end:
        return False
    if query.price == "free" and event.entry.casefold() != "free":
        return False
    if query.price == "paid" and not re.search(r"¥\s*[1-9]", event.entry):
        return False
    area = re.escape(_normalize(query.area.strip()))
    if not re.search(rf"\b{area}\b", _normalize(event.region + " " + event.area)):
        return False
    topic = _normalize(query.topic.strip())
    searchable = _normalize(event.title + " " + event.category)
    return not topic or re.search(rf"\b{re.escape(topic)}s?\b", searchable) is not None


def _ended_today(event: Event, now: datetime) -> bool:
    if event.end != now.date():
        return False
    # Only use unambiguous same-day hours. Leave overnight or unknown times alone.
    try:
        opening, closing = [datetime.strptime(t.strip(), "%I:%M%p").time() for t in event.hours.split("–")]
    except ValueError:
        return False
    return opening < closing <= now.time()


def _span(start: date, end: date) -> str:
    return str(start) if start == end else f"{start} – {end}"


def answer(query: EventQuery, events: list[Event], now: datetime, fetched: datetime, limit: int) -> str:
    start, end = query.dates(now.date())
    selected = [
        event for event in events if matches(event, query, start, end) and not _ended_today(event, now)
    ]
    # Sort by closing date, breaking ties in favor of one-day events.
    selected.sort(key=lambda event: (event.end, event.start != event.end, event.title))
    filters = [query.area, _span(start, end) + " JST", query.topic, query.price if query.price != "any" else ""]
    lines = [" · ".join(filter(None, filters)), f"Tokyo Cheapo · fetched {fetched:%Y-%m-%d %H:%M} JST · {WEEK_URL}"]
    if not selected:
        lines.append("No matching listings in this calendar.")
        if query.topic:
            broader = replace(query, topic="")
            categories = sorted({
                category for event in events
                if matches(event, broader, start, end) and not _ended_today(event, now)
                for category in event.category.split(", ") if category
            })
            if categories:
                lines.append("Other categories with these filters include " + ", ".join(categories[:6]) + ".")
            lines.append('Try another category or type "all categories" to clear the topic.')
    else:
        lines.append(f"Showing {min(limit, len(selected))} of {len(selected)} matches")
        for i, event in enumerate(selected[:limit], 1):
            details = [event.area, event.category, _span(event.start, event.end), event.hours,
                       event.entry or "Entry price unknown"]
            lines.extend([f"\n{i}. {event.title}", "   " + " · ".join(filter(None, details)), f"   {event.url}"])
        lines.append("\nCheck the linked listings for opening days, schedule changes and ticket availability.")
    return "\n".join(lines)


def run_ask(args: argparse.Namespace) -> int:
    if args.limit < 1:
        raise ValueError("--limit must be positive")
    settings = load_settings(default_ollama_model="ollama/qwen2.5-coder:7b")
    store = SearchHistoryStore(settings.database_path)
    previous = EventQuery()
    question = args.question
    refresh = args.refresh
    filters = None
    while True:
        try:
            edit = filters.edit(question, previous) if filters else None
            query = edit or interpret(question, previous, settings.ollama_model)
            now = datetime.now(TOKYO)
            query.dates(now.date())
            if filters is None:
                store.initialize()
            events, fetched = calendar(store, now, refresh)
            filters = CalendarFilters(events)
            if edit is None:
                query = filters.edit(question, previous) or filters.correct(query)
            print(answer(query, events, now, fetched, args.limit))
            refresh = False
            previous = query
            status = 0
        except (EventQueryError, ProviderSearchError) as exc:
            print(f"Event search failed: {exc}", file=sys.stderr)
            status = 1
        except (OSError, SQLAlchemyError):
            print("Could not access the event cache. Check TRAVEL_AGENT_DB.", file=sys.stderr)
            return 1
        if not args.chat:
            return status
        try:
            question = input("\nAsk a follow-up (Enter to quit)> ").strip()
        except (EOFError, KeyboardInterrupt):
            return status
        if question.lower() in ("", "quit", "exit"):
            return status
