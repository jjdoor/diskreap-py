"""Filesystem-layer tests — mirror of the Node test/scan.test.js suite."""

import os

from diskreap import scan


def _mk_tree(root):
    def mk(*p):
        os.makedirs(os.path.join(root, *p), exist_ok=True)

    def wf(rel, n):
        with open(os.path.join(root, rel), "wb") as f:
            f.write(b"x" * n)

    # a Node app with deps
    mk("app", "node_modules", "lib")
    wf("app/package.json", 10)
    wf("app/node_modules/lib/index.js", 2048)
    wf("app/src.js", 5)  # ordinary source, must be left alone

    # a Rust crate: target only counts because Cargo.toml is its sibling
    mk("crate", "target", "debug")
    wf("crate/Cargo.toml", 10)
    wf("crate/target/debug/bin", 4096)

    # a bare "target" with no marker — must be IGNORED
    mk("notrust", "target")
    wf("notrust/target/data.bin", 99999)

    # python cache, always matches
    mk("py", "__pycache__")
    wf("py/__pycache__/mod.pyc", 1024)


def test_scan_finds_markers_and_respects_siblings(tmp_path):
    root = str(tmp_path)
    _mk_tree(root)
    entries = scan.scan(root)

    def by_name(n):
        return [e for e in entries if os.path.basename(e["path"]) == n]

    assert len(by_name("node_modules")) == 1
    assert len(by_name("__pycache__")) == 1

    targets = [e for e in entries if e["name"] == "target"]
    assert len(targets) == 1, "only the Cargo.toml-backed target counts"
    assert "crate" in targets[0]["path"]

    nm = by_name("node_modules")[0]
    assert nm["size"] == 2048
    assert nm["kind"] == "Node deps"
    assert nm["mtime"] > 0


def test_scan_does_not_descend_into_match(tmp_path):
    root = str(tmp_path)
    os.makedirs(os.path.join(root, "node_modules", "pkg", "node_modules"))
    with open(os.path.join(root, "node_modules", "pkg", "node_modules", "x"), "w") as f:
        f.write("y")
    entries = scan.scan(root)
    assert len([e for e in entries if e["name"] == "node_modules"]) == 1


def test_remove_deletes_tree(tmp_path):
    root = str(tmp_path)
    _mk_tree(root)
    target = os.path.join(root, "app", "node_modules")
    assert os.path.exists(target)
    assert scan.remove(target) is True
    assert not os.path.exists(target)
