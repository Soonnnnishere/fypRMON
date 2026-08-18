from app.timeutil import iso_utc

def test_iso_utc():
    assert iso_utc(0) == "1970-01-01T00:00:00Z"
