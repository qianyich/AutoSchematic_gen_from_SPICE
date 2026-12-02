#!/usr/bin/env python3
"""Draw schematic files as SVG pictures with circuit symbols (schemgen.render, T4).

One file:
    python scripts/render_svg.py data/schematics/gnn/supervised_balanced_s1/diso_easy_01.json --out diso_easy_01.svg

A folder (one SVG per schematic file):
    python scripts/render_svg.py data/schematics/gnn/supervised_balanced_s1 --out data/figures/gnn_s1

Side by side: one SVG per source and case, and an index.html with one row per case.
Each source is NAME=FOLDER; cases are matched by file name.
    python scripts/render_svg.py --compare reference=data/schematics/core40 amschem=data/schematics/core40-amschem \\
        gnn=data/schematics/gnn/supervised_balanced_s1 --out data/figures/compare
"""

from __future__ import annotations

import argparse
import html
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.render import RenderOptions, render_file  # noqa: E402

TIERS = ("easy", "medium", "hard")


def _case_order(name: str) -> tuple:
    lower = name.lower()
    tier = next((k for k, t in enumerate(TIERS) if t in lower), len(TIERS))
    return (lower.split("_")[0].split("-")[0], tier, lower)


def _render_folder(folder: Path, out: Path, options: RenderOptions) -> list[str]:
    names = []
    for path in sorted(folder.glob("*.json")):
        try:
            render_file(path, out / f"{path.stem}.svg", options)
            names.append(path.stem)
        except Exception as error:  # keep going: one bad file must not hide the others
            print(f"{path}: {error}", file=sys.stderr)
    return names


def _compare(sources: list[str], out: Path, options: RenderOptions) -> None:
    pairs = []
    for item in sources:
        if "=" not in item:
            raise SystemExit(f"--compare takes NAME=FOLDER, got {item!r}")
        name, folder = item.split("=", 1)
        pairs.append((name, Path(folder)))
    rendered = {name: set(_render_folder(folder, out / name, options)) for name, folder in pairs}
    cases = sorted(set().union(*rendered.values()), key=_case_order)
    rows = []
    for case in cases:
        cells = []
        for name, _folder in pairs:
            if case in rendered[name]:
                src = f"{html.escape(name)}/{html.escape(case)}.svg"
                cells.append(f'<td><a href="{src}"><img src="{src}" alt="{html.escape(name)} {html.escape(case)}" loading="lazy"></a></td>')
            else:
                cells.append("<td class=missing>not drawn</td>")
        rows.append(f"<tr><th>{html.escape(case)}</th>{''.join(cells)}</tr>")
    head = "".join(f"<th>{html.escape(name)}<br><small>{html.escape(str(folder))}</small></th>" for name, folder in pairs)
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Schematic comparison</title>
<style>
body {{ font-family: Helvetica, Arial, sans-serif; margin: 16px; background: #fafafa; color: #111; }}
table {{ border-collapse: collapse; }}
th, td {{ border: 1px solid #ddd; padding: 6px; vertical-align: top; background: #fff; }}
thead th {{ position: sticky; top: 0; background: #f0f0f0; z-index: 1; }}
tbody th {{ text-align: left; white-space: nowrap; }}
img {{ width: {options.width}px; max-width: calc((100vw - 260px) / {len(pairs)}); height: auto; display: block; }}
small {{ color: #666; font-weight: normal; }}
.missing {{ color: #999; }}
</style></head><body>
<h1>Schematic comparison</h1>
<p>{len(cases)} cases. Click a picture to open it at full size. Blue text: nets joined by a label, not by a wire.</p>
<table><thead><tr><th>case</th>{head}</tr></thead><tbody>
{chr(10).join(rows)}
</tbody></table></body></html>
"""
    (out / "index.html").write_text(page, encoding="utf-8")
    print(f"wrote {len(cases)} cases x {len(pairs)} sources to {out}/index.html")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="*", help="a schematic file or a folder of them")
    parser.add_argument("--compare", nargs="+", metavar="NAME=FOLDER", help="sources to draw side by side")
    parser.add_argument("--out", type=Path, required=True, help="SVG file, or folder for a folder input or --compare")
    parser.add_argument("--width", type=int, default=520, help="width of the pictures in index.html, in pixels")
    parser.add_argument("--fixed-size", action="store_true",
                        help="write a fixed pixel size into each SVG (default: the picture fills its window)")
    parser.add_argument("--title", help="title above the picture")
    parser.add_argument("--no-names", action="store_true", help="leave out device names")
    parser.add_argument("--no-hops", action="store_true", help="draw crossing wires as plain crossings, without hops")
    args = parser.parse_args()
    options = RenderOptions(width=args.width, fixed_size=args.fixed_size, title=args.title, device_names=not args.no_names,
                            hops=not args.no_hops)

    if args.compare:
        _compare(args.compare, args.out, options)
        return 0
    if len(args.inputs) != 1:
        parser.error("give one file or folder, or --compare")
    source = Path(args.inputs[0])
    if source.is_dir():
        names = _render_folder(source, args.out, options)
        print(f"wrote {len(names)} SVG files to {args.out}")
    else:
        out = args.out if args.out.suffix == ".svg" else args.out / f"{source.stem}.svg"
        render_file(source, out, options)
        print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
