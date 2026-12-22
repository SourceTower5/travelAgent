"""Public Tokyo Cheapo weekly calendar. No browser, cookies, or model calls."""

from __future__ import annotations

import re
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.request import Request, urlopen

from travel_agent.providers.base import ProviderSearchError

WEEK_URL = "https://tokyocheapo.com/events/this-week/"
MAX_PAGE_BYTES = 3_000_000
MAX_PAGES = 10
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


@dataclass(frozen=True)
class Event:
    title: str
    start: date
    end: date
    url: str
    area: str
    region: str
    category: str
    hours: str
    entry: str


def _dates(day: str, dates: list[str], today: date) -> tuple[date, date]:
    # Single-day cards split "Tue, Dec" and "22". Ranges can omit either year.
    if day and len(dates) == 1:
        dates = [day.split(",")[-1].strip() + " " + dates[0]]
    if len(dates) not in (1, 2):
        raise ValueError("Missing event date")

    def parts(value: str) -> tuple[int, int, int | None]:
        month, number, *year = value.split()
        return _MONTHS.index(month) + 1, int(number), int(year[0]) if year else None

    sm, sd, sy = parts(dates[0])
    em, ed, ey = parts(dates[-1])
    rollover = int((em, ed) < (sm, sd))
    # Resolve omitted years against the week, including Dec/Jan transitions.
    monday = today - timedelta(days=today.weekday())
    for year in (today.year, today.year - 1, today.year + 1):
        if (sy and year != sy) or (ey and year + rollover != ey):
            continue
        try:
            start = date(year, sm, sd)
            end = date(year + rollover, em, ed)
        except ValueError:
            continue
        if start <= monday + timedelta(days=6) and end >= monday:
            return start, end
    raise ValueError("Date outside this week")


class _CalendarParser(HTMLParser):
    def __init__(self, today: date) -> None:
        super().__init__()
        self.today = today
        self.events: list[Event] = []
        self.pages: set[int] = set()
        self.fields: dict[str, list[str]] | None = None
        self.field = ""
        self.depth = 0

    def handle_starttag(self, tag, attrs) -> None:
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        href = attributes.get("href") or ""
        if tag == "a" and href.startswith(WEEK_URL + "page/"):
            page = href.removeprefix(WEEK_URL + "page/").strip("/")
            if page.isdecimal():
                self.pages.add(int(page))
        if tag == "article" and "card--event" in classes:
            self.fields = defaultdict(list)
            self.depth = 0
            self.field = ""
        if self.fields is None:
            return
        path = href.removeprefix("https://tokyocheapo.com")
        if "card__image" in classes and re.fullmatch(r"/events/[\w%-]+/", path):
            self.fields["url"] = ["https://tokyocheapo.com" + path]
        if "location" in classes and "/events/location/" in href:
            region = href.split("/events/location/", 1)[1].split("/")[0]
            self.fields["region"].append(region.replace("-", " "))
        if tag in ("div", "h3", "a"):
            if self.depth:
                self.depth += 1
                if "cheapo-icon" in classes and self.field == "attribute":
                    self.field = attributes.get("title") or ""
            else:
                for name in ("day", "date", "card__title", "location", "card--event__attribute"):
                    if name in classes:
                        self.field = "attribute" if name == "card--event__attribute" else name
                        self.depth = 1
                        break

    def handle_data(self, data: str) -> None:
        if self.fields is not None and self.field and data.strip():
            clean = " ".join(data.split())
            if clean.isprintable():
                self.fields[self.field].append(clean)

    def handle_endtag(self, tag: str) -> None:
        if self.fields is None:
            return
        if tag in ("div", "h3", "a") and self.depth:
            self.depth -= 1
            if not self.depth:
                self.field = ""
        if tag != "article":
            return
        fields = self.fields
        self.fields = None
        if not fields["card__title"] or not fields["url"]:
            return
        try:
            start, end = _dates(" ".join(fields["day"]), fields["date"], self.today)
        except ValueError:
            # Featured cards can advertise events in a different week.
            return
        self.events.append(Event(
            title=" ".join(fields["card__title"]), start=start, end=end, url=fields["url"][0],
            area=", ".join(fields["location"]), region=", ".join(fields["region"]),
            category=", ".join(fields["Category"]), hours=" ".join(fields["Start/end time"]),
            entry=re.sub(r"(?<=\))(?=¥)", " / ", " ".join(fields["Entry"])),
        ))


def _fetch(url: str) -> str:
    request = Request(url, headers={"User-Agent": "TravelAgent/0.1 (personal event calendar)"})
    try:
        with urlopen(request, timeout=15) as response:
            data = response.read(MAX_PAGE_BYTES + 1)
            if len(data) > MAX_PAGE_BYTES or response.geturl() != url:
                raise ProviderSearchError("Unexpected Tokyo Cheapo calendar response")
            return data.decode("utf-8")
    except (OSError, HTTPException, UnicodeError) as exc:
        raise ProviderSearchError("Could not read Tokyo Cheapo. Try again later.") from exc


def weekly_events(today: date) -> list[Event]:
    events: dict[str, Event] = {}
    for page in range(1, MAX_PAGES + 1):
        if page > 1:
            time.sleep(0.5)
        parser = _CalendarParser(today)
        parser.feed(_fetch(WEEK_URL if page == 1 else f"{WEEK_URL}page/{page}/"))
        parser.close()
        if not parser.events:
            raise ProviderSearchError(f"Could not verify Tokyo Cheapo listings on page {page}")
        for event in parser.events:
            events[event.url] = event
        if page + 1 not in parser.pages:
            return list(events.values())
    raise ProviderSearchError("Tokyo Cheapo calendar exceeds the page limit")
