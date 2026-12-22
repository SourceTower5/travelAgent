from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, timedelta
from typing import Iterable

from travel_agent.config import load_settings
from travel_agent.logging_config import configure_logging
from travel_agent.providers import (
    AnaProvider,
    AnaLiveProvider,
    JalProvider,
    GoogleFlightsProvider,
    MockProvider,
    ProviderSearchError,
    RangeTravelProvider,
    SearchQuery,
    TravelProvider,
    ZipairProvider,
)
from travel_agent.sanitize import sanitize_fares
from travel_agent.storage import SearchHistoryStore

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="travel-agent")
    subparsers = parser.add_subparsers(dest="command", required=True)

    check = subparsers.add_parser("check", help="Check travel availability")
    check.add_argument("--provider", choices=["ana", "ana-google", "ana-live", "jal", "jal-google", "mock", "zipair"], required=True)
    check.add_argument("--origin", required=True)
    check.add_argument("--destination", required=True)
    check.add_argument("--date", required=True, help="Departure date in YYYY-MM-DD format")
    check.add_argument("--passengers", type=int, default=1)
    check.add_argument(
        "--interactive",
        action="store_true",
        help="Open a visible browser and pause for a normal public access challenge",
    )
    check.add_argument("--summarize", action="store_true", help="Summarize sanitized fare JSON with LiteLLM")

    scan = subparsers.add_parser("scan", help="Scan a date range for travel availability")
    scan.add_argument("--provider", choices=["ana", "ana-google", "ana-live", "jal", "jal-google", "mock", "zipair"], required=True)
    scan.add_argument(
        "--routes",
        help="Comma-separated routes, e.g. SFO-NRT,SJC-NRT or ANA country routes SFO-JP,SJC-JP",
    )
    scan.add_argument("--origins", help="Comma-separated origin airport codes (legacy single-destination mode)")
    scan.add_argument("--destination", help="Destination for --origins")
    scan.add_argument("--start-date", default=date.today().isoformat(), help="YYYY-MM-DD; defaults to today")
    scan.add_argument(
        "--end-date",
        default=date(date.today().year, 12, 31).isoformat(),
        help="YYYY-MM-DD; defaults to December 31 of the current year",
    )
    scan.add_argument("--passengers", type=int, default=1)
    scan.add_argument(
        "--cabins",
        default="economy,full-flat",
        help="Comma-separated cabin groups to retain: economy, premium-economy, full-flat",
    )
    scan.add_argument("--fail-fast", action="store_true", help="Stop after the first provider failure")
    scan.add_argument(
        "--interactive",
        action="store_true",
        help="Pause once for normal public access interaction before automated route scans",
    )
    scan.add_argument("--json", action="store_true", help="Print full scan results after persisting them")

    ask = subparsers.add_parser("ask", help="Find Tokyo events this week with local Ollama")
    ask.add_argument("question", help="For example, 'What is there to do in Tokyo this week?'")
    ask.add_argument("--chat", action="store_true", help="Continue with follow-up questions")
    ask.add_argument("--refresh", action="store_true", help="Refresh the six-hour calendar cache")
    ask.add_argument("--limit", type=int, default=5, help="Number of listings to show (default 5)")
    return parser


def get_provider(
    name: str,
    *,
    interactive: bool = False,
    cabin_groups: set[str] | None = None,
) -> TravelProvider:
    if name == "mock":
        return MockProvider()
    if name == "ana":
        return AnaProvider()
    if name == "ana-live":
        return AnaLiveProvider()
    if name == "jal":
        cabin = "Premium Economy" if cabin_groups == {"premium-economy"} else "Economy"
        return JalProvider(cabin=cabin)
    if name == "ana-google":
        return GoogleFlightsProvider("ANA")
    if name == "jal-google":
        return GoogleFlightsProvider("JAL")
    if name == "zipair":
        return ZipairProvider(interactive=interactive)
    raise ValueError(f"Unsupported provider: {name}")


def run_check(args: argparse.Namespace) -> int:
    settings = load_settings()
    provider = get_provider(args.provider, interactive=getattr(args, "interactive", False))
    query = SearchQuery(
        origin=args.origin.upper(),
        destination=_normalize_destination(args.destination),
        departure_date=date.fromisoformat(args.date),
        passengers=args.passengers,
    )

    try:
        fares = provider.search(query)
    except ProviderSearchError as exc:
        logger.error("%s", exc)
        print(json.dumps({"error": str(exc), "provider": provider.name}, indent=2), file=sys.stderr)
        return 1

    sanitized = sanitize_fares(fares)

    store = SearchHistoryStore(settings.database_path)
    store.initialize()
    search_id = store.save_search(provider.name, query, fares)

    result = {
        "search_id": search_id,
        "fare_count": len(fares),
        "fares": sanitized,
    }
    print(json.dumps(result, indent=2, sort_keys=True))

    if args.summarize:
        from travel_agent.llm import LLMSummarizer

        summary = LLMSummarizer(settings.ollama_model).summarize(sanitized)
        print("\nSummary:")
        print(summary)

    logger.info("Completed provider check")
    return 0


def run_scan(args: argparse.Namespace) -> int:
    settings = load_settings()
    routes = _parse_scan_routes(args.routes, args.origins, args.destination)

    start_date = date.fromisoformat(args.start_date)
    end_date = date.fromisoformat(args.end_date)
    if end_date < start_date:
        raise ValueError("--end-date must be on or after --start-date")

    cabin_groups = _parse_cabin_groups(args.cabins)
    if "premium-economy" in cabin_groups:
        if args.provider != "jal":
            raise ValueError("premium-economy cabin scans are currently supported only for JAL")
        if cabin_groups != {"premium-economy"}:
            raise ValueError("scan JAL premium-economy separately from other cabin groups")
    provider = get_provider(
        args.provider,
        interactive=args.interactive,
        cabin_groups=cabin_groups,
    )
    store = SearchHistoryStore(settings.database_path)
    store.initialize()

    fares = []
    failures: list[dict[str, str]] = []
    search_ids: list[int] = []
    if isinstance(provider, RangeTravelProvider):
        for origin, destination in routes:
            try:
                route_fares = provider.search_range(
                    origin=origin,
                    destination=destination,
                    start_date=start_date,
                    end_date=end_date,
                    passengers=args.passengers,
                )
            except ProviderSearchError as exc:
                failure = {
                    "origin": origin,
                    "destination": destination,
                    "start_date": start_date.isoformat(),
                    "end_date": end_date.isoformat(),
                    "error": str(exc),
                }
                failures.append(failure)
                logger.warning("Skipping failed %s range scan: %s", provider.name.upper(), failure)
                if args.fail_fast:
                    break
                continue

            selected_fares = [fare for fare in route_fares if _matches_cabin_group(fare.cabin, cabin_groups)]
            fares.extend(selected_fares)
            fares_by_route_date: dict[tuple[str, str, date], list] = {}
            for fare in selected_fares:
                key = (fare.origin, fare.destination, fare.departure_date)
                fares_by_route_date.setdefault(key, []).append(fare)
            for (fare_origin, fare_destination, departure_date), daily_fares in sorted(
                fares_by_route_date.items()
            ):
                query = SearchQuery(fare_origin, fare_destination, departure_date, args.passengers)
                search_ids.append(store.save_search(provider.name, query, daily_fares))

        result = {
            "search_ids": search_ids,
            "fare_count": len(fares),
            "fares": sanitize_fares(fares),
            "failures": failures,
        }
        if args.json:
            print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if fares or not failures else 1

    for departure_date in _dates_between(start_date, end_date):
        for origin, destination in routes:
            query = SearchQuery(
                origin=origin,
                destination=destination,
                departure_date=departure_date,
                passengers=args.passengers,
            )
            try:
                route_fares = provider.search(query)
            except ProviderSearchError as exc:
                failure = {
                    "origin": query.origin,
                    "destination": query.destination,
                    "departure_date": query.departure_date.isoformat(),
                    "error": str(exc),
                }
                failures.append(failure)
                logger.warning("Skipping failed scan: %s", failure)
                if args.fail_fast:
                    print(json.dumps({"fares": [], "failures": failures}, indent=2, sort_keys=True), file=sys.stderr)
                    return 1
                continue

            selected_fares = [fare for fare in route_fares if _matches_cabin_group(fare.cabin, cabin_groups)]
            fares.extend(selected_fares)
            search_ids.append(store.save_search(provider.name, query, selected_fares))

    result = {
        "search_ids": search_ids,
        "fare_count": len(fares),
        "fares": sanitize_fares(fares),
        "failures": failures,
    }
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if fares or not failures else 1


def _parse_airports(value: str) -> list[str]:
    return [airport.strip().upper() for airport in value.split(",") if airport.strip()]


def _parse_scan_routes(routes: str | None, origins: str | None, destination: str | None) -> list[tuple[str, str]]:
    if routes:
        parsed: list[tuple[str, str]] = []
        for route in routes.split(","):
            parts = [part.strip().upper() for part in route.split("-")]
            if len(parts) != 2 or not all(parts):
                raise ValueError(f"Invalid route {route!r}; expected ORIGIN-DESTINATION")
            parsed.append((parts[0], _normalize_destination(parts[1])))
        return parsed
    if not origins or not destination:
        raise ValueError("Provide --routes or both --origins and --destination")
    return [(origin, _normalize_destination(destination)) for origin in _parse_airports(origins)]


def _normalize_destination(value: str) -> str:
    normalized = value.strip().upper()
    return "JP" if normalized == "JAPAN" else normalized


def _parse_cabin_groups(value: str) -> set[str]:
    groups = {group.strip().lower() for group in value.split(",") if group.strip()}
    supported = {"economy", "premium-economy", "full-flat"}
    unknown = groups - supported
    if unknown:
        raise ValueError(f"Unsupported cabin group(s): {', '.join(sorted(unknown))}")
    return groups


def _matches_cabin_group(cabin: str, groups: set[str]) -> bool:
    normalized = " ".join(cabin.lower().replace("_", " ").replace("-", " ").split())
    if "premium economy" in normalized:
        return "premium-economy" in groups
    if "full flat" in normalized:
        return "full-flat" in groups
    return "economy" in groups


def _dates_between(start_date: date, end_date: date) -> Iterable[date]:
    current = start_date
    while current <= end_date:
        yield current
        current += timedelta(days=1)


def main() -> int:
    configure_logging()
    parser = build_parser()
    args = parser.parse_args()

    try:
        if args.command == "check":
            return run_check(args)
        if args.command == "scan":
            return run_scan(args)
        if args.command == "ask":
            from travel_agent.events import run_ask

            return run_ask(args)
    except ValueError as exc:
        parser.error(str(exc))

    parser.error("Unsupported command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
