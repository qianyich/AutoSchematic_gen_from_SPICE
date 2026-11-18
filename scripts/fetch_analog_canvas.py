#!/usr/bin/env python3
"""Download reference circuits from the Analog Canvas gallery.

The gallery is public. Its usage policy allows bulk download, and circuits
from a reference dataset keep that dataset's license (AnalogGenie: MIT).

Subcommands
-----------
index      List every entry of a source (id, name, componentCount, ...).
netlists   Download the SPICE export of every entry of a source.
projects   Download project files (the drawn schematic) for some entries.

Output layout (default --out data/analog_canvas)
------------------------------------------------
<out>/<source>/index.jsonl           one gallery entry per line
<out>/<source>/netlists_spice.jsonl  one {id, name, netlistable, netlist, diagnostics} per line
<out>/<source>/projects/<id>.json    one project file per entry

Examples
--------
python scripts/fetch_analog_canvas.py index
python scripts/fetch_analog_canvas.py netlists
python scripts/fetch_analog_canvas.py projects --sample 120
python scripts/fetch_analog_canvas.py projects --ids ag-439 ag-1000
python scripts/fetch_analog_canvas.py projects --all

Only the standard library is used.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_URL = "https://analog-canvas.tokenzhang.com"
USER_AGENT = "schemgen-fetch/0.1"
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def get_json(path: str, params: dict | None = None, retries: int = 5) -> dict:
    """GET a JSON document from the gallery API, with retries."""
    url = BASE_URL + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    delay = 2.0
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == retries - 1:
                raise
            retry_after = error.headers.get("Retry-After")
            wait = float(retry_after) if retry_after and retry_after.isdigit() else delay
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries - 1:
                raise
            wait = delay
        time.sleep(wait)
        delay *= 2
    raise RuntimeError("unreachable")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".part")
    with temp.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    temp.replace(path)


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def natural_key(entry_id: str) -> tuple:
    """Sort key that orders ag-2 before ag-10."""
    return tuple(int(part) if part.isdigit() else part for part in re.split(r"(\d+)", entry_id))


def fetch_index(source: str, out: Path) -> list[dict]:
    """Download the gallery listing of one source."""
    entries: dict[str, dict] = {}
    cursor = None
    total = None
    while True:
        params = {"source": source, "limit": 100}
        if cursor:
            params["cursor"] = cursor
        page = get_json("/api/gallery", params)
        total = page.get("total", total)
        for entry in page.get("entries", []):
            entries[entry["id"]] = entry
        cursor = page.get("nextCursor")
        print(f"index: {len(entries)}/{total}", file=sys.stderr)
        if not cursor or not page.get("entries"):
            break
    rows = sorted(entries.values(), key=lambda entry: natural_key(entry["id"]))
    write_jsonl(out / source / "index.jsonl", rows)
    return rows


def fetch_netlists(source: str, out: Path) -> list[dict]:
    """Download the SPICE export of every entry of one source."""
    rows: dict[str, dict] = {}
    cursor = None
    while True:
        params = {"source": source, "format": "spice", "limit": 200}
        if cursor:
            params["after"] = cursor
        page = get_json("/api/gallery/maintenance/netlists", params)
        for entry in page.get("entries", []):
            rows[entry["id"]] = {
                "id": entry["id"],
                "name": entry.get("name"),
                "netlistable": entry.get("netlistable"),
                "netlist": entry.get("netlist"),
                "diagnostics": entry.get("diagnostics", []),
            }
        cursor = page.get("nextCursor")
        print(f"netlists: {len(rows)}", file=sys.stderr)
        if not cursor or not page.get("entries"):
            break
    ordered = sorted(rows.values(), key=lambda row: natural_key(row["id"]))
    write_jsonl(out / source / "netlists_spice.jsonl", ordered)
    return ordered


def pick_sample(index: list[dict], count: int) -> list[str]:
    """Pick `count` ids spread evenly over the device-count range."""
    ordered = sorted(index, key=lambda entry: (entry.get("componentCount") or 0, natural_key(entry["id"])))
    if count >= len(ordered):
        return [entry["id"] for entry in ordered]
    step = len(ordered) / count
    return [ordered[int(i * step)]["id"] for i in range(count)]


def fetch_projects(source: str, out: Path, ids: list[str]) -> None:
    """Download the project file of each id. Existing files are kept."""
    folder = out / source / "projects"
    folder.mkdir(parents=True, exist_ok=True)
    done = failed = kept = 0
    for entry_id in ids:
        if not ID_PATTERN.match(entry_id):
            print(f"skip invalid id: {entry_id!r}", file=sys.stderr)
            failed += 1
            continue
        target = folder / f"{entry_id}.json"
        if target.exists() and target.stat().st_size > 0:
            kept += 1
            continue
        try:
            # download=1 marks a bulk read, so the entry's open counter is not changed.
            data = get_json(f"/api/gallery/{urllib.parse.quote(entry_id)}", {"download": 1})
        except Exception as error:  # noqa: BLE001 - report and continue
            print(f"failed {entry_id}: {error}", file=sys.stderr)
            failed += 1
            continue
        temp = target.with_suffix(".json.part")
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temp.replace(target)
        done += 1
        if done % 20 == 0:
            print(f"projects: {done} downloaded", file=sys.stderr)
        time.sleep(0.05)
    print(f"projects: downloaded={done} kept={kept} failed={failed}", file=sys.stderr)
    if failed:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["index", "netlists", "projects"])
    parser.add_argument("--source", default="analoggenie", help="gallery source key (default: analoggenie)")
    parser.add_argument("--out", default="data/analog_canvas", type=Path, help="output folder")
    parser.add_argument("--ids", nargs="+", help="projects: entry ids to download")
    parser.add_argument("--sample", type=int, help="projects: download N entries spread over device count")
    parser.add_argument("--all", action="store_true", help="projects: download every entry")
    args = parser.parse_args()

    if args.command == "index":
        rows = fetch_index(args.source, args.out)
        print(f"wrote {len(rows)} entries")
    elif args.command == "netlists":
        rows = fetch_netlists(args.source, args.out)
        missing = sum(1 for row in rows if not row["netlist"])
        print(f"wrote {len(rows)} netlists ({missing} without a netlist)")
    else:
        index_path = args.out / args.source / "index.jsonl"
        if args.ids:
            ids = args.ids
        else:
            index = read_jsonl(index_path) if index_path.exists() else fetch_index(args.source, args.out)
            if args.all:
                ids = [entry["id"] for entry in index]
            elif args.sample:
                ids = pick_sample(index, args.sample)
            else:
                parser.error("projects needs --ids, --sample N, or --all")
        fetch_projects(args.source, args.out, ids)


if __name__ == "__main__":
    main()
