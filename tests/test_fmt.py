from __future__ import annotations

from synology_admin_mcp.fmt import human_bytes, pct, ts, uptime


def test_human_bytes():
    assert human_bytes(0) == "0 B"
    assert human_bytes(1024) == "1.0 KB"
    assert human_bytes("4000787030016") == "3.6 TB"
    assert human_bytes(None) is None
    assert human_bytes("nope") is None


def test_pct():
    assert pct(25, 100) == 25.0
    assert pct(0, 0) is None
    assert pct(None, 10) is None


def test_ts_handles_seconds_and_milliseconds():
    assert ts(1767225600) == "2026-01-01 00:00:00 UTC"
    assert ts(1767225600000) == "2026-01-01 00:00:00 UTC"
    assert ts(0) is None


def test_uptime():
    assert uptime(90061) == "1d 1h 1m"
    assert uptime(3600) == "1h 0m"
    assert uptime("100:30:00") == "4d 4h 30m"
    assert uptime(0) is None
