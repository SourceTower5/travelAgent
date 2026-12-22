import json
import sys
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from travel_agent import events
from travel_agent.cli import main
from travel_agent.event_query import EventQuery, EventQueryError, interpret
from travel_agent.providers import ProviderSearchError
from travel_agent.providers.tokyo_cheapo import WEEK_URL, Event
from travel_agent.storage import SearchHistoryStore

NOW = datetime(2026, 12, 30, 13, tzinfo=events.TOKYO)
TODAY = NOW.date()
MODEL = "ollama/qwen2.5-coder:7b"
MARKET = Event("Winter market", TODAY, date(2027, 1, 3), "https://tokyocheapo.com/events/example/",
               "Shinjuku", "central tokyo", "Market", "", "Free")


def test_local_windows_and_expired_days():
    assert EventQuery().dates(TODAY) == (TODAY, date(2027, 1, 3))
    assert EventQuery("weekend").dates(TODAY) == (date(2027, 1, 2), date(2027, 1, 3))
    assert EventQuery("tomorrow").dates(TODAY) == (date(2026, 12, 31),) * 2
    assert EventQuery("weekend").dates(date(2027, 1, 3)) == (date(2027, 1, 3),) * 2
    with pytest.raises(EventQueryError):
        EventQuery("tomorrow").dates(date(2027, 1, 3))
    with pytest.raises(EventQueryError):
        EventQuery("tuesday").dates(TODAY)


def test_matches_on_price_area_topic_and_overlap():
    query = EventQuery("weekend", "free", "Shinjuku", "market")
    start, end = query.dates(TODAY)
    assert events.matches(MARKET, query, start, end)
    for changes in ({"area": "Ginza"}, {"entry": ""}, {"end": TODAY}, {"entry": "¥500"}):
        assert not events.matches(replace(MARKET, **changes), query, start, end)
    paid = EventQuery(price="paid")
    assert not events.matches(replace(MARKET, entry=""), paid, start, end)
    assert events.matches(replace(MARKET, entry="¥500 (advance sales)"), paid, start, end)
    assert not events.matches(replace(MARKET, region="chiba"), paid, start, end)
    assert not events.matches(MARKET, EventQuery(topic="music"), start, end)


def test_cache_expiry_refresh_and_week_boundary(tmp_path, monkeypatch):
    store = SearchHistoryStore(str(tmp_path / "events.sqlite"))
    store.initialize()
    calls = []

    def fetch(day):
        calls.append(day)
        return [MARKET]

    monkeypatch.setattr(events, "weekly_events", fetch)
    assert events.calendar(store, NOW, False) == ([MARKET], NOW)
    assert events.calendar(store, NOW + timedelta(hours=5), False) == ([MARKET], NOW)
    events.calendar(store, NOW + timedelta(hours=6), False)
    events.calendar(store, NOW + timedelta(hours=7), True)
    sunday = datetime(2027, 1, 3, 23, tzinfo=events.TOKYO)
    events.calendar(store, sunday, False)
    events.calendar(store, sunday + timedelta(hours=1), False)
    assert calls == [TODAY] * 3 + [date(2027, 1, 3), date(2027, 1, 4)]
    assert store.count_fares() == store.count_searches() == 0


def test_failed_refresh_preserves_snapshot_without_serving_stale_events(tmp_path, monkeypatch):
    store = SearchHistoryStore(str(tmp_path / "events.sqlite"))
    store.initialize()
    monkeypatch.setattr(events, "weekly_events", lambda _: [MARKET])
    events.calendar(store, NOW, False)

    def fail(_):
        raise ProviderSearchError("source offline")

    monkeypatch.setattr(events, "weekly_events", fail)
    with pytest.raises(ProviderSearchError):
        events.calendar(store, NOW + timedelta(days=1), False)
    assert store.event_snapshot(WEEK_URL).fetched_at == NOW.isoformat()


def _response(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def test_cli_conversation_uses_only_local_filters_and_cites_sources(tmp_path, monkeypatch, capsys):
    calls = []

    def completion(**kwargs):
        calls.append(kwargs)
        filters = EventQuery(price="free" if len(calls) > 1 else "any", area="Shinjuku")
        return _response(json.dumps(asdict(filters)))

    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=completion))
    monkeypatch.setenv("TRAVEL_AGENT_DB", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("OLLAMA_MODEL", MODEL)
    monkeypatch.setattr(sys, "argv", ["travel-agent", "ask", "Things to do in Shinjuku?", "--chat"])
    turns = iter(["Anything free?", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(turns))
    monkeypatch.setattr(events, "weekly_events", lambda day: [replace(MARKET, start=day, end=day)])
    assert main() == 0
    output = capsys.readouterr().out
    assert output.count(MARKET.url) == 2
    assert "JST · free" in output
    assert len(calls) == 2
    assert all(call["api_base"] == "http://127.0.0.1:11434" for call in calls)
    assert json.loads(calls[1]["messages"][1]["content"])["previous"]["area"] == "Shinjuku"
    assert MARKET.title not in repr(calls)


@pytest.mark.parametrize("raw", ["bad", "{}", '{"window":"week","price":"guess","area":"Tokyo","topic":""}'])
def test_invalid_model_output_is_rejected(monkeypatch, raw):
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=lambda **_: _response(raw)))
    with pytest.raises(EventQueryError, match="Invalid event filters"):
        interpret("Tokyo?", EventQuery(), MODEL)


def test_local_failure_and_unsupported_questions_do_not_fall_back(monkeypatch):
    calls = []

    def fail(**kwargs):
        calls.append(kwargs["model"])
        raise TimeoutError("private user request")

    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=fail))
    with pytest.raises(EventQueryError, match="Local Ollama failed") as error:
        interpret("Tokyo?", EventQuery(), MODEL)
    assert "private" not in str(error.value)
    with pytest.raises(EventQueryError):
        interpret("Tokyo?", EventQuery(), "gemini/example")
    with pytest.raises(EventQueryError):
        interpret("Tokyo next week?", EventQuery(), MODEL)
    assert calls == ["ollama_chat/qwen2.5-coder:7b"]


def test_answer_excludes_finished_events_and_marks_unknown_admission():
    event = replace(MARKET, end=TODAY, hours="10:00am – 12:00pm", entry="")
    assert "No matching" in events.answer(EventQuery(), [event], NOW, NOW, 1)
    for hours in ("", "11:00am – 5:00pm", "9:00pm – 2:00am"):
        listing = replace(event, hours=hours)
        result = events.answer(EventQuery(), [listing], NOW, NOW, 1)
        assert "Entry price unknown" in result
        assert listing.url in result


def test_explicit_weekday_corrects_model_and_retains_price(monkeypatch):
    response = _response(json.dumps(asdict(EventQuery(window="week", area="Shinjuku"))))
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=lambda **_: response))
    previous = EventQuery(window="today", price="free")
    query = interpret("What about Friday in Shinjuku?", previous, MODEL)
    assert query == EventQuery(window="friday", area="Shinjuku", price="free")


@pytest.mark.parametrize("turn", [
    "illumination", "illuination", "ILLUMINATIONS", "what about illumination?",
    "change the category to illumination", "category: illumination",
])
def test_category_edit_preserves_area_dates_and_price(turn):
    filters = events.CalendarFilters([replace(MARKET, area="Shibuya", category="Illumination, Market")])
    previous = EventQuery("weekend", "free", "Shibuya", "music")
    assert filters.edit(turn, previous) == replace(previous, topic="illumination")


def test_correct_model_typos_without_guessing_ambiguous_or_unrelated_terms():
    filters = events.CalendarFilters([
        replace(MARKET, area="Shibuya, Akasaka", category="Illumination"),
        replace(MARKET, area="Asakusa"),
    ])
    query = EventQuery(area="Shibya", topic="illuination")
    assert filters.correct(query) == EventQuery(area="Shibuya", topic="illumination")
    assert filters.edit("shibuay", query) == replace(query, area="Shibuya")
    assert filters.edit("no illumination", query) is None
    assert filters.edit("all categories", query) == replace(query, topic="")
    assert filters.edit("reset", query) == EventQuery()
    assert events._lookup("markett", {"markets": "markets", "marketa": "marketa"}) is None
    assert filters.correct(EventQuery(topic="jazz")) == EventQuery(topic="jazz")


def test_no_matches_suggests_only_categories_with_same_location_price_and_dates():
    listings = [
        replace(MARKET, category="Illumination"),
        replace(MARKET, entry="¥500", category="Music"),
        replace(MARKET, area="Shibuya", category="Comedy"),
        replace(MARKET, end=TODAY, category="Art"),
    ]
    query = EventQuery("weekend", "free", "Shinjuku", "music")
    output = events.answer(query, listings, NOW, NOW, 5)
    assert "Illumination" in output and "all categories" in output
    assert "Music" not in output and "Comedy" not in output and "Art" not in output


def test_chat_category_switch_skips_model_and_preserves_area(tmp_path, monkeypatch, capsys):
    calls = []

    def interpret(question, previous, model):
        calls.append(question)
        return EventQuery(area="Shibuya", topic="music")

    monkeypatch.setattr(events, "interpret", interpret)
    monkeypatch.setenv("TRAVEL_AGENT_DB", str(tmp_path / "chat.sqlite"))
    monkeypatch.setattr(sys, "argv", ["travel-agent", "ask", "Shibuya music?", "--chat"])
    turns = iter(["illumination", "illuination", "all categories", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(turns))
    monkeypatch.setattr(events, "weekly_events", lambda day: [
        replace(MARKET, start=day, end=day, category="Illumination", area="Shibuya")
    ])
    assert main() == 0
    output = capsys.readouterr().out
    assert calls == ["Shibuya music?"]
    assert "Tokyo ·" not in output
    assert output.count("JST · illumination") == 2
    assert output.count(MARKET.url) == 3
