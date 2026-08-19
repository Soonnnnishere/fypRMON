from app.db import Database

def _db(tmp_path):
    d = Database(tmp_path / "t.db"); d.init_schema(); return d

def test_create_and_get_user(tmp_path):
    d = _db(tmp_path)
    d.create_user(username="admin", password_hash="H", role="admin")
    u = d.get_user("admin")
    assert u["role"] == "admin" and u["password_hash"] == "H"
    assert d.get_user("nope") is None

def test_seed_default_users_only_when_empty(tmp_path):
    d = _db(tmp_path)
    d.seed_default_users(lambda pw: "hash:" + pw)
    assert d.get_user("admin")["role"] == "admin"
    assert d.get_user("viewer")["role"] == "viewer"
    # second call must not error or duplicate
    d.seed_default_users(lambda pw: "DIFFERENT")
    assert d.get_user("admin")["password_hash"] == "hash:admin123"

def test_device_tokens(tmp_path):
    d = _db(tmp_path)
    d.add_device_token("abc123", now="2026-08-19T00:00:00Z")
    d.add_device_token("abc123", now="2026-08-19T00:01:00Z")  # idempotent
    assert d.list_device_tokens() == ["abc123"]

def test_unnotified_criticals_and_mark(tmp_path):
    d = _db(tmp_path)
    aid = d.upsert_alert(device_id="SW-03", condition_key="SW-03:offline",
        fault_title="Offline", fault_description="down",
        severity_level="CRITICAL", now="2026-08-19T00:00:00Z")
    assert [a["alert_id"] for a in d.unnotified_critical_alerts()] == [aid]
    d.mark_notified(aid)
    assert d.unnotified_critical_alerts() == []


def test_resolve_stale_alerts_closes_absent_condition(tmp_path):
    d = _db(tmp_path)
    aid = d.upsert_alert(device_id="SW-05", condition_key="SW-05:offline",
        fault_title="Offline", fault_description="down",
        severity_level="CRITICAL", now="2026-08-19T00:00:00Z")
    count = d.resolve_stale_alerts("SW-05", [], now="2026-08-19T00:05:00Z")
    assert count == 1
    row = d.conn.execute("SELECT * FROM alerts WHERE alert_id=?", (aid,)).fetchone()
    assert row["status"] == "RESOLVED"
    assert row["updated_at"] == "2026-08-19T00:05:00Z"


def test_resolve_stale_alerts_leaves_active_condition_open(tmp_path):
    d = _db(tmp_path)
    aid = d.upsert_alert(device_id="SW-06", condition_key="SW-06:congestion",
        fault_title="Congestion", fault_description="busy",
        severity_level="WARNING", now="2026-08-19T00:00:00Z")
    count = d.resolve_stale_alerts("SW-06", ["SW-06:congestion"], now="2026-08-19T00:05:00Z")
    assert count == 0
    row = d.conn.execute("SELECT * FROM alerts WHERE alert_id=?", (aid,)).fetchone()
    assert row["status"] == "OPEN"


def test_resolve_stale_alerts_mixed_active_and_stale(tmp_path):
    d = _db(tmp_path)
    stale_id = d.upsert_alert(device_id="SW-07", condition_key="SW-07:offline",
        fault_title="Offline", fault_description="down",
        severity_level="CRITICAL", now="2026-08-19T00:00:00Z")
    active_id = d.upsert_alert(device_id="SW-07", condition_key="SW-07:congestion",
        fault_title="Congestion", fault_description="busy",
        severity_level="WARNING", now="2026-08-19T00:00:00Z")
    count = d.resolve_stale_alerts("SW-07", ["SW-07:congestion"], now="2026-08-19T00:05:00Z")
    assert count == 1
    stale_row = d.conn.execute("SELECT * FROM alerts WHERE alert_id=?", (stale_id,)).fetchone()
    active_row = d.conn.execute("SELECT * FROM alerts WHERE alert_id=?", (active_id,)).fetchone()
    assert stale_row["status"] == "RESOLVED"
    assert active_row["status"] == "OPEN"


def test_resolve_stale_alerts_snmp_guard_leaves_snmp_derived_open(tmp_path):
    d = _db(tmp_path)
    iface_id = d.upsert_alert(device_id="SW-10", condition_key="SW-10:iface-down",
        fault_title="Iface Down", fault_description="down",
        severity_level="CRITICAL", now="2026-08-19T00:00:00Z")
    congestion_id = d.upsert_alert(device_id="SW-10", condition_key="SW-10:congestion",
        fault_title="Congestion", fault_description="busy",
        severity_level="WARNING", now="2026-08-19T00:00:00Z")
    spike_id = d.upsert_alert(device_id="SW-10", condition_key="SW-10:spike",
        fault_title="Spike", fault_description="spike",
        severity_level="WARNING", now="2026-08-19T00:00:00Z")
    offline_id = d.upsert_alert(device_id="SW-10", condition_key="SW-10:offline",
        fault_title="Offline", fault_description="down",
        severity_level="CRITICAL", now="2026-08-19T00:00:00Z")
    packet_loss_id = d.upsert_alert(device_id="SW-10", condition_key="SW-10:packet-loss",
        fault_title="Loss", fault_description="loss",
        severity_level="WARNING", now="2026-08-19T00:00:00Z")
    # SNMP poll failed this cycle: nothing was observed, so no condition_key is "active";
    # SNMP-derived alerts must be left OPEN, ICMP-derived alerts remain eligible.
    count = d.resolve_stale_alerts("SW-10", [], now="2026-08-19T00:05:00Z",
                                   resolve_snmp_conditions=False)
    assert count == 2  # offline + packet-loss resolved; iface-down/congestion/spike untouched
    rows = {r["alert_id"]: r["status"] for r in
            d.conn.execute("SELECT alert_id, status FROM alerts WHERE device_id='SW-10'")}
    assert rows[iface_id] == "OPEN"
    assert rows[congestion_id] == "OPEN"
    assert rows[spike_id] == "OPEN"
    assert rows[offline_id] == "RESOLVED"
    assert rows[packet_loss_id] == "RESOLVED"


def test_resolve_stale_alerts_snmp_guard_still_honors_active_set(tmp_path):
    d = _db(tmp_path)
    stale_id = d.upsert_alert(device_id="SW-11", condition_key="SW-11:iface-down",
        fault_title="Iface Down", fault_description="down",
        severity_level="CRITICAL", now="2026-08-19T00:00:00Z")
    active_id = d.upsert_alert(device_id="SW-11", condition_key="SW-11:packet-loss",
        fault_title="Loss", fault_description="loss",
        severity_level="WARNING", now="2026-08-19T00:00:00Z")
    # SNMP guard only protects SNMP-derived rows from resolution; a still-active
    # ICMP-derived condition_key must still be excluded from resolution too.
    count = d.resolve_stale_alerts("SW-11", ["SW-11:packet-loss"], now="2026-08-19T00:05:00Z",
                                   resolve_snmp_conditions=False)
    assert count == 0
    rows = {r["alert_id"]: r["status"] for r in
            d.conn.execute("SELECT alert_id, status FROM alerts WHERE device_id='SW-11'")}
    assert rows[stale_id] == "OPEN"     # SNMP-derived, protected by the guard anyway
    assert rows[active_id] == "OPEN"    # still active


def test_list_alerts_excludes_outside_window_and_resolved(tmp_path):
    d = _db(tmp_path)
    in_window = d.upsert_alert(device_id="SW-08", condition_key="SW-08:iface-down",
        fault_title="Iface Down", fault_description="down",
        severity_level="CRITICAL", now="2026-08-19T10:00:00Z")
    old = d.upsert_alert(device_id="SW-08", condition_key="SW-08:packet-loss",
        fault_title="Loss", fault_description="loss",
        severity_level="WARNING", now="2026-08-15T00:00:00Z")
    resolved = d.upsert_alert(device_id="SW-08", condition_key="SW-08:spike",
        fault_title="Spike", fault_description="spike",
        severity_level="WARNING", now="2026-08-19T09:00:00Z")
    d.resolve_stale_alerts("SW-08", ["SW-08:iface-down", "SW-08:packet-loss"], now="2026-08-19T09:30:00Z")
    rows = d.list_alerts(hours=48, now="2026-08-19T12:00:00Z")
    ids = {r["alert_id"] for r in rows}
    assert in_window in ids
    assert old not in ids       # older than 48h window
    assert resolved not in ids  # RESOLVED, excluded regardless of window


def test_prune_resolved_alerts_deletes_old_rows(tmp_path):
    d = _db(tmp_path)
    old_id = d.upsert_alert(device_id="SW-09", condition_key="SW-09:offline",
        fault_title="Offline", fault_description="down",
        severity_level="CRITICAL", now="2026-08-17T00:00:00Z")
    recent_id = d.upsert_alert(device_id="SW-09", condition_key="SW-09:congestion",
        fault_title="Congestion", fault_description="busy",
        severity_level="WARNING", now="2026-08-19T23:00:00Z")
    d.resolve_stale_alerts("SW-09", [], now="2026-08-17T00:00:00Z")  # resolves old_id, updated_at stays old
    d.resolve_stale_alerts("SW-09", ["SW-09:congestion"], now="2026-08-19T23:30:00Z")  # no-op, congestion active
    d.conn.execute("UPDATE alerts SET status='RESOLVED', updated_at=? WHERE alert_id=?",
                   ("2026-08-19T23:00:00Z", recent_id))
    d.conn.commit()
    deleted = d.prune_resolved_alerts(now="2026-08-20T01:00:00Z", retain_hours=24)
    assert deleted == 1
    remaining_ids = {r["alert_id"] for r in d.conn.execute("SELECT alert_id FROM alerts").fetchall()}
    assert old_id not in remaining_ids
    assert recent_id in remaining_ids
