import json
from datetime import date
from pathlib import Path

from travel_agent.providers.tokyo_cheapo import Event

DATASET_PATH = Path(__file__).resolve().parent / "datasets" / "events.json"


def load_dataset() -> dict:
    return json.loads(DATASET_PATH.read_text(encoding="utf-8"))


def load_fixture(dataset: dict) -> dict:
    path = (DATASET_PATH.parent / dataset["fixture"]).resolve()
    return json.loads(path.read_text(encoding="utf-8"))


def build_event(row: dict) -> Event:
    return Event(
        title=row["name"],
        url=row["source_url"],
        region=row["city"],
        area=row.get("area") or "",
        category=row["topic"],
        entry=row["price"],
        hours=row.get("hours") or "",
        start=date.fromisoformat(row["start_date"]),
        end=date.fromisoformat(row["end_date"]),
    )
