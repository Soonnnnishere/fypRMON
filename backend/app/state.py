from collections import deque
from threading import Lock
from typing import Optional


class _DeviceState:
    __slots__ = ("latest", "history", "prev", "fail_streak")

    def __init__(self):
        self.latest = None                 # last telemetry dict
        self.history = deque(maxlen=60)     # recent total_mbps samples
        self.prev = None                    # (in_octets, out_octets, ts) or None
        self.fail_streak = 0                # consecutive ICMP-unreachable count


class StateStore:
    """Thread-safe in-memory store of per-device telemetry."""

    def __init__(self):
        self._d = {}
        self._lock = Lock()

    def _dev(self, device_id) -> _DeviceState:
        st = self._d.get(device_id)
        if st is None:
            st = _DeviceState()
            self._d[device_id] = st
        return st

    def record(self, device_id, telemetry, mbps_sample) -> None:
        with self._lock:
            st = self._dev(device_id)
            st.latest = telemetry
            st.history.append(mbps_sample)

    def rolling_avg(self, device_id) -> float:
        """Mean of the samples currently in history (0.0 if empty)."""
        with self._lock:
            st = self._dev(device_id)
            if not st.history:
                return 0.0
            return round(sum(st.history) / len(st.history), 2)

    def get_latest(self, device_id):
        with self._lock:
            return self._dev(device_id).latest

    def get_history(self, device_id, window=60) -> list:
        with self._lock:
            h = list(self._dev(device_id).history)
            return h[-window:]

    def get_prev(self, device_id) -> Optional[tuple]:
        with self._lock:
            return self._dev(device_id).prev

    def set_prev(self, device_id, *, in_octets, out_octets, ts) -> None:
        with self._lock:
            self._dev(device_id).prev = (in_octets, out_octets, ts)

    def note_reachability(self, device_id, reachable) -> int:
        with self._lock:
            st = self._dev(device_id)
            st.fail_streak = 0 if reachable else st.fail_streak + 1
            return st.fail_streak
