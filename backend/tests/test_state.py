from app.state import StateStore

def test_record_and_get_latest():
    s = StateStore()
    s.record("SW-01", telemetry={"total_mbps": 12.0}, mbps_sample=12.0)
    assert s.get_latest("SW-01") == {"total_mbps": 12.0}

def test_rolling_avg_excludes_current():
    s = StateStore()
    # rolling_avg is computed over existing samples BEFORE the new one is added
    assert s.rolling_avg("SW-01") == 0.0          # no history yet
    s.record("SW-01", telemetry={}, mbps_sample=10.0)
    s.record("SW-01", telemetry={}, mbps_sample=20.0)
    assert s.rolling_avg("SW-01") == 15.0         # mean of [10, 20]

def test_history_window():
    s = StateStore()
    for i in range(5):
        s.record("SW-01", telemetry={}, mbps_sample=float(i))
    assert s.get_history("SW-01", window=3) == [2.0, 3.0, 4.0]

def test_prev_counters_roundtrip():
    s = StateStore()
    assert s.get_prev("SW-01") is None
    s.set_prev("SW-01", in_octets=100, out_octets=200, ts=1000.0)
    assert s.get_prev("SW-01") == (100, 200, 1000.0)

def test_note_reachability_counts_consecutive_failures():
    s = StateStore()
    assert s.note_reachability("d", reachable=False) == 1
    assert s.note_reachability("d", reachable=False) == 2
    assert s.note_reachability("d", reachable=True) == 0
    assert s.note_reachability("d", reachable=False) == 1
