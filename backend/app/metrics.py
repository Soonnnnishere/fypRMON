SPIKE_THRESHOLD_PCT = 50.0


def octets_to_mbps(prev: int, curr: int, seconds: float) -> float:
    """Convert a byte-counter delta into Mbps. Guards counter wrap & zero interval."""
    if seconds <= 0 or curr < prev:
        return 0.0
    bits = (curr - prev) * 8
    return round(bits / seconds / 1_000_000, 1)


def humanize_count(n: int) -> str:
    if n >= 1_000_000:
        return f"{n/1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n/1_000:.2f}K"
    return str(n)


def spike_subtext(current: float, rolling_avg: float, threshold_pct: float = SPIKE_THRESHOLD_PCT) -> str:
    if rolling_avg <= 0:
        return "Nominal"
    pct = (current - rolling_avg) / rolling_avg * 100
    if pct >= threshold_pct:
        return f"+{pct:.0f}% spike detected"
    return "Nominal"
