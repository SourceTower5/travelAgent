from datetime import date
from pathlib import Path

import pytest

from travel_agent.providers import ProviderSearchError, tokyo_cheapo

WEEK = (Path(__file__).parent / "fixtures/tokyo_cheapo_week.html").read_text()
TODAY = date(2026, 12, 30)


def test_provider_follows_calendar_pages_deduplicates_and_preserves_qualifiers(monkeypatch):
    urls = []

    def fetch(url):
        urls.append(url)
        if url == tokyo_cheapo.WEEK_URL:
            return WEEK + '<a href="https://tokyocheapo.com/events/this-week/page/2/">2</a>'
        return WEEK.replace("test-piano", "test-piano-2")

    monkeypatch.setattr(tokyo_cheapo, "_fetch", fetch)
    monkeypatch.setattr(tokyo_cheapo.time, "sleep", lambda _: None)
    market, concert, other = tokyo_cheapo.weekly_events(TODAY)
    assert urls == [tokyo_cheapo.WEEK_URL, tokyo_cheapo.WEEK_URL + "page/2/"]
    assert market.title == "Winter Market & Lights"
    assert (market.start, market.end) == (date(2026, 12, 19), date(2027, 1, 5))
    assert (market.entry, market.area, market.region) == ("Free", "Shinjuku", "central tokyo")
    assert concert.start == concert.end == date(2026, 12, 31)
    assert (concert.hours, concert.entry) == ("7:00pm – 9:00pm", "¥1,500 (advance sales)")
    assert concert.category == "Music"
    assert other.url == "https://tokyocheapo.com/events/test-piano-2/"
    assert "Untrusted" not in repr(market)


def test_calendar_resolves_missing_years_across_new_year(monkeypatch):
    monkeypatch.setattr(tokyo_cheapo, "_fetch", lambda _: WEEK.replace("Jan 5 2027", "Jan 5"))
    market, concert = tokyo_cheapo.weekly_events(date(2027, 1, 1))
    assert market.start.year == concert.start.year == 2026
    assert market.end.year == 2027


@pytest.mark.parametrize("html", ["challenge", WEEK.replace("/events/", "https://example.org/events/")])
def test_calendar_rejects_unverified_pages(monkeypatch, html):
    monkeypatch.setattr(tokyo_cheapo, "_fetch", lambda _: html)
    with pytest.raises(ProviderSearchError, match="Could not verify"):
        tokyo_cheapo.weekly_events(TODAY)
