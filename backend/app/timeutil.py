from datetime import datetime, timezone


def iso_utc(epoch_seconds: float) -> str:
    """Format an epoch-seconds float as an ISO-8601 UTC 'Z' string."""
    return datetime.fromtimestamp(epoch_seconds, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
