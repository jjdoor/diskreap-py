"""diskreap command-line interface. Mirrors the Node build's ``bin/cli.js``."""

import json
import os
import sys
import time

from . import core, scan

VERSION = "0.1.0"


def _now():
    return int(time.time() * 1000)


# ---- tiny color helpers (no dep) ----
_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _c(code, s):
    return f"\x1b[{code}m{s}\x1b[0m" if _COLOR else s


def red(s): return _c("31", s)
def green(s): return _c("32", s)
def yellow(s): return _c("33", s)
def cyan(s): return _c("36", s)
def dim(s): return _c("2", s)
def bold(s): return _c("1", s)


HELP = f"""{bold('diskreap')} — reclaim disk from build artifacts & dependency caches. Zero deps, no install.

{bold('Usage')}
  diskreap [path]                 Scan for reclaimable dirs (default: current dir)
  diskreap scan [path] [opts]     Same, explicitly
  diskreap clean [path] [opts]    Delete them (asks first, unless --yes)

{bold('Options')}
  --json              Machine-readable output (scan)
  --min <size>        Ignore dirs smaller than this   (e.g. 10MB, 1.5G)
  --older <dur>       Only dirs untouched for this long (e.g. 30d, 2w)
  --only <names>      Comma list of dir names (node_modules,target,.next,...)
  -y, --yes           Skip the confirmation prompt (clean)
  --dry-run           Show what clean would remove, delete nothing
  -h, --help          This help
  -v, --version

{bold('Reclaims')}  node_modules · .venv/venv · __pycache__ · .next/.nuxt · target · dist/build
           .gradle · .terraform · Pods · vendor · pytest/mypy/ruff/turbo/parcel caches

{bold('Exit')}  0 ok · 2 error
"""


def die(msg):
    sys.stderr.write(red(f"diskreap: {msg}\n"))
    sys.exit(2)


def flag(args, name):
    try:
        i = args.index(name)
    except ValueError:
        return None
    return args[i + 1] if i + 1 < len(args) else None


def has(args, *names):
    return any(n in args for n in names)


def parse_filters(args):
    opts = {"now": _now()}
    mn = flag(args, "--min")
    if mn is not None:
        try:
            opts["min_bytes"] = core.parse_size(mn)
        except ValueError as e:
            die(str(e))
    older = flag(args, "--older")
    if older is not None:
        try:
            opts["older_ms"] = core.parse_duration(older)
        except ValueError as e:
            die(str(e))
    only = flag(args, "--only")
    if only is not None:
        opts["only"] = [s.strip() for s in only.split(",") if s.strip()]
    return opts


def positional_path(args):
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--min", "--older", "--only"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a
    return "."


def collect(args):
    root = positional_path(args)
    filters = parse_filters(args)
    try:
        entries = scan.scan(root)
    except OSError as e:
        die(f'cannot scan "{root}": {e}')
    entries = core.filter_entries(entries, **filters)
    entries.sort(key=lambda e: e["size"], reverse=True)
    return root, entries


def print_table(root, entries):
    total = core.total_size(entries)
    sys.stdout.write(f"\n{dim(os.path.abspath(root))}\n\n")
    if not entries:
        sys.stdout.write(green("  nothing to reclaim — you're clean.\n\n"))
        return total
    t = _now()
    base = os.path.abspath(root)
    for e in entries:
        age = f"{core.format_duration(t - e['mtime'])} ago" if e["mtime"] else "unknown"
        rel = os.path.relpath(e["path"], base)
        if rel == ".":
            rel = e["name"]
        sys.stdout.write(
            f"  {cyan(core.format_bytes(e['size']).rjust(9))}  {dim(e['kind'].ljust(16))} {rel}  {dim('· ' + age)}\n"
        )
    sys.stdout.write(dim("  " + "─" * 52 + "\n"))
    for g in core.summarize(entries):
        sys.stdout.write(dim(f"  {core.format_bytes(g['size']).rjust(9)}  {g['kind']} ({g['count']})\n"))
    sys.stdout.write(f"\n  {bold('total reclaimable: ' + green(core.format_bytes(total)))} across {len(entries)} dir(s)\n\n")
    return total


def cmd_scan(args):
    root, entries = collect(args)
    if has(args, "--json"):
        sys.stdout.write(json.dumps({
            "root": os.path.abspath(root),
            "total": core.total_size(entries),
            "count": len(entries),
            "entries": [
                {"path": e["path"], "name": e["name"], "kind": e["kind"],
                 "size": e["size"], "mtime": e["mtime"], "regen": e["regen"]}
                for e in entries
            ],
        }, indent=2) + "\n")
        return
    print_table(root, entries)
    if entries:
        where = "" if root == "." else f"{root} "
        sys.stdout.write(dim(f"  reclaim it:  diskreap clean {where}--dry-run\n\n"))


def cmd_clean(args):
    dry = has(args, "--dry-run")
    root, entries = collect(args)
    total = print_table(root, entries)
    if not entries:
        return

    if dry:
        sys.stdout.write(yellow(f"  dry run — nothing deleted. Drop --dry-run to reclaim {core.format_bytes(total)}.\n\n"))
        return

    if not has(args, "-y", "--yes"):
        try:
            answer = input(f"  {bold('Delete these ' + str(len(entries)) + ' dir(s)')} and reclaim {green(core.format_bytes(total))}? [y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer not in ("y", "yes"):
            sys.stdout.write(dim("  aborted.\n\n"))
            return

    freed = 0
    failed = 0
    for e in entries:
        if scan.remove(e["path"]):
            freed += e["size"]
            sys.stdout.write(f"  {green('✓')} {dim(core.format_bytes(e['size']).rjust(9))}  {e['path']}\n")
        else:
            failed += 1
            sys.stdout.write(f"  {red('✗')} {dim('failed'.rjust(9))}  {e['path']}\n")
    tail = red(f" · {failed} failed") if failed else ""
    sys.stdout.write(f"\n  {bold('reclaimed ' + green(core.format_bytes(freed)))}{tail}\n\n")
    if failed:
        sys.exit(2)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    has_positional = any(not a.startswith("-") for a in argv)

    if not argv:
        sys.stdout.write(HELP)
        return 0
    if has(argv, "-h", "--help") and not has_positional:
        sys.stdout.write(HELP)
        return 0
    if argv[0] in ("-v", "--version"):
        sys.stdout.write(VERSION + "\n")
        return 0

    first = argv[0]
    if first == "scan":
        cmd_scan(argv[1:])
    elif first == "clean":
        cmd_clean(argv[1:])
    elif first in ("-h", "--help"):
        sys.stdout.write(HELP)
    else:
        # No sub-command → treat the whole argv as a scan (so `diskreap ~/code` works).
        cmd_scan(argv)
    return 0
