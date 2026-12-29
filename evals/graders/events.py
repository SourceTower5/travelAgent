def grade_event_ids(
    expected_ids: list[str],
    actual_ids: list[str],
) -> bool:
    """Pass only when the event IDs match exactly and in order."""
    return expected_ids == actual_ids


def grade_status(
    expected_status: str,
    actual_status: str,
) -> bool:
    """Pass only when the statuses match exactly."""
    return expected_status == actual_status
