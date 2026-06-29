"""Pure-core tests — mirror of the Node test/core.test.js suite."""

import pytest

from diskreap import core


def test_classify_unambiguous_names():
    assert core.classify("node_modules", [])["kind"] == "Node deps"
    assert core.classify("__pycache__", set())["kind"] == "Python cache"
    assert core.classify(".next", [])["kind"] == "Next.js build"


def test_classify_generic_names_need_marker():
    assert core.classify("target", []) is None
    assert core.classify("target", ["Cargo.toml"])
    assert core.classify("target", {"pom.xml"})
    assert core.classify("dist", ["random.txt"]) is None
    assert core.classify("dist", ["package.json"])
    assert core.classify("vendor", ["composer.json"])
    assert core.classify("vendor", []) is None


def test_classify_unknown_names():
    assert core.classify("src", ["package.json"]) is None
    assert core.classify("", []) is None


def test_format_bytes():
    assert core.format_bytes(0) == "0 B"
    assert core.format_bytes(512) == "512 B"
    assert core.format_bytes(1024) == "1 KB"
    assert core.format_bytes(1536) == "1.5 KB"
    assert core.format_bytes(1024 * 1024) == "1 MB"
    assert core.format_bytes(1024 ** 3) == "1 GB"
    assert core.format_bytes(-5) == "0 B"


def test_parse_size():
    assert core.parse_size("500") == 500
    assert core.parse_size("1k") == 1024
    assert core.parse_size("10MB") == 10 * 1024 * 1024
    assert core.parse_size("1.5G") == round(1.5 * 1024 ** 3)
    assert core.parse_size(2048) == 2048
    with pytest.raises(ValueError):
        core.parse_size("huge")


def test_parse_size_format_bytes_roundtrip():
    for s in ["1 KB", "10 MB", "3 GB"]:
        assert core.format_bytes(core.parse_size(s.replace(" ", ""))) == s


def test_parse_duration_bare_is_days():
    assert core.parse_duration("30d") == 30 * 86_400_000
    assert core.parse_duration("2w") == 2 * 604_800_000
    assert core.parse_duration("7") == 7 * 86_400_000
    with pytest.raises(ValueError):
        core.parse_duration("soon")


def test_format_duration():
    assert core.format_duration(0) == "0s"
    assert core.format_duration(-1) == "0s"
    assert core.format_duration(90_000) == "1m 30s"
    assert core.format_duration(86_400_000) == "1d"
    assert core.format_duration(8 * 86_400_000) == "1w 1d"


def test_filter_entries():
    now = 1_000_000_000_000
    entries = [
        {"name": "node_modules", "kind": "Node deps", "size": 100 * 1024 * 1024, "mtime": now - 40 * 86_400_000, "path": "/a/node_modules"},
        {"name": "dist", "kind": "Build output", "size": 1024, "mtime": now - 1 * 86_400_000, "path": "/a/dist"},
        {"name": "target", "kind": "Rust/Maven build", "size": 50 * 1024 * 1024, "mtime": now - 2 * 86_400_000, "path": "/b/target"},
    ]
    assert len(core.filter_entries(entries, min_bytes=10 * 1024 * 1024)) == 2
    assert len(core.filter_entries(entries, older_ms=30 * 86_400_000, now=now)) == 1
    only = core.filter_entries(entries, only=["node_modules", "target"])
    assert sorted(e["name"] for e in only) == ["node_modules", "target"]


def test_summarize_and_total():
    entries = [
        {"kind": "Node deps", "size": 100, "mtime": 5},
        {"kind": "Node deps", "size": 200, "mtime": 3},
        {"kind": "Python cache", "size": 50, "mtime": 9},
    ]
    s = core.summarize(entries)
    assert s[0]["kind"] == "Node deps"
    assert s[0]["size"] == 300
    assert s[0]["count"] == 2
    assert s[0]["oldest"] == 3
    assert core.total_size(entries) == 350
