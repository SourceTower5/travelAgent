"""Interpret a question locally. Only the validated search filters leave this module."""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import asdict, dataclass
from datetime import date, timedelta

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
WINDOWS = ("week", "weekend", "today", "tomorrow", *WEEKDAYS, "unsupported")
PRICES = ("any", "free", "paid")
_SCHEMA = {
    "type": "object",
    "properties": {
        "window": {"type": "string", "enum": list(WINDOWS)},
        "price": {"type": "string", "enum": list(PRICES)},
        "area": {"type": "string", "maxLength": 60},
        "topic": {"type": "string", "maxLength": 60},
    },
    "required": ["window", "price", "area", "topic"],
    "additionalProperties": False,
}
_PROMPT = """Interpret a Tokyo event search. Output only JSON for the search tool.
Use the previous filters as defaults for follow-ups. Change only requested filters.
window: week (this week), today, tomorrow, weekend, or lowercase weekday.
Use unsupported for other weeks, other cities outside greater Tokyo, or non-event questions.
price: any unless explicitly free or paid.
area: Tokyo unless a neighborhood is specified. Use only its name, e.g. Shinjuku.
topic: empty string for general things to do, otherwise a short singular keyword,
e.g. music for concerts, food for food festivals, market for markets.
Example: What is there to do in Tokyo this week?
{"window":"week","price":"any","area":"Tokyo","topic":""}
Example: Any free concerts in Shibuya this weekend?
{"window":"weekend","price":"free","area":"Shibuya","topic":"music"}"""


class EventQueryError(RuntimeError):
    pass


@dataclass(frozen=True)
class EventQuery:
    window: str = "week"
    price: str = "any"
    area: str = "Tokyo"
    topic: str = ""

    def dates(self, today: date) -> tuple[date, date]:
        sunday = today + timedelta(days=6 - today.weekday())
        if self.window == "week":
            return today, sunday
        if self.window == "weekend":
            return max(today, sunday - timedelta(days=1)), sunday
        if self.window == "today":
            return today, today
        if self.window == "tomorrow" and today != sunday:
            tomorrow = today + timedelta(days=1)
            return tomorrow, tomorrow
        if self.window in WEEKDAYS:
            day = today + timedelta(days=WEEKDAYS.index(self.window) - today.weekday())
            if day >= today:
                return day, day
        raise EventQueryError("Ask about Tokyo events from today through Sunday (Japan time).")


def interpret(question: str, previous: EventQuery, model: str) -> EventQuery:
    name = model.removeprefix("ollama/").removeprefix("ollama_chat/")
    if not re.fullmatch(r"[\w.:-]+", name) or "cloud" in name.lower():
        raise EventQueryError("Set OLLAMA_MODEL to a local Ollama model, e.g. ollama/qwen2.5-coder:7b.")
    if not question.strip() or len(question) > 1000:
        raise EventQueryError("Enter an event question of 1–1000 characters.")
    text = question.casefold()
    if re.search(r"\b(next|last|previous) (week(end)?|month|year|" + "|".join(WEEKDAYS) + r")\b"
                 r"|\b(yesterday|this month|day after tomorrow)\b|\b\d{4}-\d{2}-\d{2}\b", text):
        raise EventQueryError("Use today, tomorrow, a weekday, this weekend or this week in Tokyo.")
    # Keep the optional LiteLLM import off the flight path and skip remote price lookups.
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    import litellm

    litellm.suppress_debug_info = True
    logging.getLogger("LiteLLM").setLevel(logging.WARNING)

    try:
        response = litellm.completion(
            model=f"ollama_chat/{name}",
            api_base="http://127.0.0.1:11434",
            messages=[
                {"role": "system", "content": _PROMPT},
                {"role": "user", "content": json.dumps({"previous": asdict(previous), "question": question})},
            ],
            response_format={"type": "json_schema", "json_schema": {"name": "event_search", "schema": _SCHEMA}},
            temperature=0,
            max_tokens=120,
            timeout=60,
            num_retries=0,
        )
    except Exception as exc:
        raise EventQueryError(f"Local Ollama failed. Check that Ollama is running and {name} is installed.") from exc

    try:
        data = json.loads(response.choices[0].message.content)
        if not isinstance(data, dict) or data.keys() != _SCHEMA["properties"].keys():
            raise ValueError
        if any(not isinstance(v, str) or len(v) > 60 or (v and not v.isprintable()) for v in data.values()):
            raise ValueError
        if data["window"] not in WINDOWS or data["price"] not in PRICES or not data["area"].strip():
            raise ValueError
    except (ValueError, TypeError, AttributeError, IndexError) as exc:
        raise EventQueryError("Invalid event filters from Ollama. Try rephrasing the question.") from exc

    if "unsupported" in (data["window"], data["area"], data["topic"]):
        raise EventQueryError("Ask about Tokyo events from today through Sunday (Japan time).")
    # Small models can repeat the previous turn even after an explicit correction.
    windows = re.findall(r"\b(this week|weekend|today|tomorrow|" + "|".join(WEEKDAYS) + r")\b", text)
    if len(windows) == 1:
        data["window"] = "week" if windows[0] == "this week" else windows[0]
    if previous.price != "any" and not re.search(r"\b(free|paid|price|both|reset|all)\b", text):
        data["price"] = previous.price
    return EventQuery(**data)
