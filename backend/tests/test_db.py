from app.db import Database


def test_init_creates_tables(tmp_path):
    db = Database(tmp_path / "t.db")
    db.init_schema()
    names = {r[0] for r in db.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert "alerts" in names
    assert "system_users" in names  # Phase-2 stub, created now
