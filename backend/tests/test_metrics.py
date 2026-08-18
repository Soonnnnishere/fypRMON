from app.metrics import octets_to_mbps, humanize_count, spike_subtext


def test_octets_to_mbps_basic():
    # 1_000_000 bytes over 1s = 8_000_000 bits = 8 Mbps
    assert octets_to_mbps(prev=0, curr=1_000_000, seconds=1.0) == 8.0


def test_octets_to_mbps_handles_counter_wrap():
    # curr < prev → counter reset; treat as 0, don't return negative
    assert octets_to_mbps(prev=5_000_000, curr=10_000, seconds=1.0) == 0.0


def test_octets_to_mbps_zero_interval():
    assert octets_to_mbps(prev=0, curr=1_000_000, seconds=0.0) == 0.0


def test_humanize_millions():
    assert humanize_count(1_420_000) == "1.42M"


def test_humanize_thousands():
    assert humanize_count(8_900) == "8.90K"


def test_humanize_small():
    assert humanize_count(42) == "42"


def test_spike_positive():
    # current 45.2 vs rolling avg 11.0 → +311% (rounded)
    assert spike_subtext(current=45.2, rolling_avg=11.0) == "+311% spike detected"


def test_spike_none_when_flat():
    assert spike_subtext(current=10.0, rolling_avg=10.0) == "Nominal"


def test_spike_no_baseline():
    assert spike_subtext(current=10.0, rolling_avg=0.0) == "Nominal"
