"""diskreap core — pure classification & formatting logic.

No filesystem, no clock, no network: everything here is a deterministic
function of its inputs, so it can be unit-tested without touching disk and
stays byte-for-byte aligned with the Node build (``src/core.js``).

The model: walking a project tree, certain directory *names* mean
"regenerable build output or a dependency cache" — safe to delete because a
single command rebuilds them. Some names (``node_modules``, ``.next``,
``__pycache__``) are unambiguous. Others (``target``, ``dist``, ``build``,
``vendor``) are generic, so we only treat them as reclaimable when a sibling
project marker proves their origin.
"""

import re

# Reclaim targets, in display order. Each dict:
#   name   — exact directory basename to match
#   kind   — human label, grouped in output
#   regen  — how it comes back (shown so the user knows deletion is cheap)
#   marker — optional sibling files; the dir only counts when one is present
#            in the SAME parent directory (disambiguates generic names)
TARGETS = [
    {"name": "node_modules", "kind": "Node deps", "regen": "npm install"},
    {"name": ".venv", "kind": "Python venv", "regen": "python -m venv .venv"},
    {"name": "venv", "kind": "Python venv", "regen": "python -m venv venv"},
    {"name": "__pycache__", "kind": "Python cache", "regen": "auto-regenerated"},
    {"name": ".pytest_cache", "kind": "Python cache", "regen": "auto-regenerated"},
    {"name": ".mypy_cache", "kind": "Python cache", "regen": "auto-regenerated"},
    {"name": ".ruff_cache", "kind": "Python cache", "regen": "auto-regenerated"},
    {"name": ".next", "kind": "Next.js build", "regen": "next build"},
    {"name": ".nuxt", "kind": "Nuxt build", "regen": "nuxt build"},
    {"name": ".svelte-kit", "kind": "SvelteKit build", "regen": "auto-regenerated"},
    {"name": ".turbo", "kind": "Turbo cache", "regen": "auto-regenerated"},
    {"name": ".parcel-cache", "kind": "Parcel cache", "regen": "auto-regenerated"},
    {"name": ".gradle", "kind": "Gradle cache", "regen": "gradle build"},
    {"name": ".terraform", "kind": "Terraform", "regen": "terraform init"},
    {"name": "Pods", "kind": "CocoaPods", "regen": "pod install", "marker": ["Podfile"]},
    {"name": "target", "kind": "Rust/Maven build", "regen": "cargo/mvn build", "marker": ["Cargo.toml", "pom.xml"]},
    {"name": "vendor", "kind": "PHP/Go deps", "regen": "composer/go install", "marker": ["composer.json", "go.mod"]},
    {"name": "dist", "kind": "Build output", "regen": "rebuild", "marker": ["package.json", "pyproject.toml", "setup.py"]},
    {"name": "build", "kind": "Build output", "regen": "rebuild", "marker": ["package.json", "pyproject.toml", "setup.py", "build.gradle", "CMakeLists.txt"]},
]

_BY_NAME = {t["name"]: t for t in TARGETS}


def classify(name, siblings):
    """Decide whether a directory ``name`` beside ``siblings`` is reclaimable.

    Returns the matched target meta (name/kind/regen) or ``None``.
    """
    t = _BY_NAME.get(name)
    if not t:
        return None
    marker = t.get("marker")
    if marker:
        sset = siblings if isinstance(siblings, set) else set(siblings or [])
        if not any(m in sset for m in marker):
            return None
    return {"name": t["name"], "kind": t["kind"], "regen": t["regen"]}


_SIZE_UNITS = ["B", "KB", "MB", "GB", "TB", "PB"]


def format_bytes(n) -> str:
    """Format a byte count as a compact human string, e.g. "412 MB", "1.2 GB".

    Binary (1024) units, one decimal place, trailing ".0" trimmed.
    """
    if not isinstance(n, (int, float)) or n < 0:
        return "0 B"
    if n < 1024:
        return f"{round(n)} B"
    v = float(n)
    i = 0
    while v >= 1024 and i < len(_SIZE_UNITS) - 1:
        v /= 1024
        i += 1
    s = f"{v:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    return f"{s} {_SIZE_UNITS[i]}"


_SIZE_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(b|k|m|g|t|p|kb|mb|gb|tb|pb)?$", re.IGNORECASE)
_SIZE_POW = {"b": 0, "k": 1, "m": 2, "g": 3, "t": 4, "p": 5}


def parse_size(value) -> int:
    """Parse a human size like "10MB", "1.5g", "500k", "2048" (bare = bytes).

    Binary units. Raises ``ValueError`` on anything unrecognized.
    """
    if isinstance(value, bool):
        raise ValueError(f"invalid size: {value!r}")
    if isinstance(value, (int, float)):
        if value < 0:
            raise ValueError(f"invalid size: {value!r}")
        return round(value)
    m = _SIZE_RE.match(str(value).strip())
    if not m:
        raise ValueError(f'invalid size: "{value}" (use e.g. 500K, 10MB, 1.5G)')
    num = float(m.group(1))
    unit = (m.group(2) or "b")[0].lower()
    return round(num * 1024 ** _SIZE_POW[unit])


_DUR_UNITS = {"s": 1000, "m": 60_000, "h": 3_600_000, "d": 86_400_000, "w": 604_800_000}
_DUR_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(s|m|h|d|w)?$")


def parse_duration(value) -> int:
    """Parse a human duration like "30d", "2w", "12h" into milliseconds.

    A bare number is treated as days (the natural unit for "files older than N").
    Raises ``ValueError`` on anything unrecognized.
    """
    if isinstance(value, bool):
        raise ValueError(f"invalid duration: {value!r}")
    if isinstance(value, (int, float)):
        if value < 0:
            raise ValueError(f"invalid duration: {value!r}")
        return round(value * _DUR_UNITS["d"])
    m = _DUR_RE.match(str(value).strip().lower())
    if not m:
        raise ValueError(f'invalid duration: "{value}" (use e.g. 7d, 2w, 12h)')
    return round(float(m.group(1)) * _DUR_UNITS[m.group(2) or "d"])


def format_duration(ms) -> str:
    """Format a millisecond span into a compact, two-unit-max human string."""
    if not isinstance(ms, (int, float)) or ms <= 0:
        return "0s"
    order = [("w", _DUR_UNITS["w"]), ("d", _DUR_UNITS["d"]), ("h", _DUR_UNITS["h"]),
             ("m", _DUR_UNITS["m"]), ("s", _DUR_UNITS["s"])]
    parts = []
    rem = round(ms)
    for label, size in order:
        if rem >= size:
            n = rem // size
            rem -= n * size
            parts.append(f"{n}{label}")
            if len(parts) == 2:
                break
        elif parts:
            break
    return " ".join(parts) if parts else "0s"


def filter_entries(entries, min_bytes=0, older_ms=0, only=None, now=0):
    """Apply --min / --older / --only filters to scanned entries."""
    only_set = set(only) if only else None
    out = []
    for e in entries:
        if e["size"] < min_bytes:
            continue
        if only_set is not None and e["name"] not in only_set:
            continue
        if older_ms > 0 and now - e["mtime"] < older_ms:
            continue
        out.append(e)
    return out


def summarize(entries):
    """Group entries by ``kind``, summing size / counting dirs.

    Returns a list sorted by total size descending.
    """
    groups = {}
    for e in entries:
        g = groups.get(e["kind"])
        if g is None:
            g = {"kind": e["kind"], "size": 0, "count": 0, "oldest": e["mtime"]}
            groups[e["kind"]] = g
        g["size"] += e["size"]
        g["count"] += 1
        if e["mtime"] < g["oldest"]:
            g["oldest"] = e["mtime"]
    return sorted(groups.values(), key=lambda g: g["size"], reverse=True)


def total_size(entries) -> int:
    """Sum the ``size`` field across entries."""
    return sum(e["size"] for e in entries)
