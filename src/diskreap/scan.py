"""diskreap filesystem layer — the only place that touches disk.

Walks a tree looking for reclaim targets (see ``core.classify``) and measures
/ removes them. Mirrors the Node build's ``src/scan.js``.

Walk rules:
  - symlinked directories are never entered or measured (we never delete
    through a symlink)
  - once a directory matches a target it is recorded and NOT descended into
  - ``.git`` is skipped entirely
"""

import os
import shutil

from . import core

SKIP = {".git"}


def measure(path):
    """Measure a directory: total logical bytes of regular files within, plus
    the most-recent mtime in milliseconds (a proxy for "last used").

    Logical size (``st_size``) is used — not block size — so Node and Python
    agree on the number. mtime is milliseconds to match JS ``Date.now()``.
    """
    size = 0
    mtime = 0.0
    stack = [path]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            continue
        for e in entries:
            try:
                if e.is_symlink():
                    continue
                if e.is_dir(follow_symlinks=False):
                    stack.append(e.path)
                elif e.is_file(follow_symlinks=False):
                    st = e.stat(follow_symlinks=False)
                    size += st.st_size
                    ms = st.st_mtime * 1000
                    if ms > mtime:
                        mtime = ms
            except OSError:
                continue
    return size, int(mtime)


def scan(root):
    """Scan ``root`` for reclaim targets.

    Returns a list of dicts: ``{name, kind, regen, path, size, mtime}``.
    """
    out = []
    start = os.path.abspath(root)
    stack = [start]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            continue
        names = {e.name for e in entries}
        for e in entries:
            try:
                if e.is_symlink() or not e.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            if e.name in SKIP:
                continue
            meta = core.classify(e.name, names)
            if meta:
                size, mtime = measure(e.path)
                out.append({**meta, "path": e.path, "size": size, "mtime": mtime})
                # matched — do not descend
            else:
                stack.append(e.path)
    return out


def remove(target) -> bool:
    """Recursively remove a directory. Returns ``True`` on success."""
    try:
        shutil.rmtree(target, ignore_errors=False)
        return True
    except OSError:
        return False
