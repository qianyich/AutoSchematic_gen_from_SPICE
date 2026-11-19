#!/usr/bin/env python3
"""Draw a schematic file as a simple SVG picture, for reports (not a symbol library).

Devices are their boxes with the instance name; MOS and BJT boxes show the control pin side.
Pins are dots, wires are lines, ground and supply markers are short bars, labels are their text.
The picture is scaled to --width pixels, so converted references and generated drawings look alike.

Example
-------
python scripts/render_schematic_svg.py data/schematics/gnn/oracle/DISO-01.json docs/figures/DISO-01_oracle.svg --title "oracle"
"""

from __future__ import annotations

import argparse
import html
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.schematic import load_schematic  # noqa: E402

CONTROL = {"nmos": "G", "pmos": "G", "npn": "B", "pnp": "B"}


def render(path: Path, width: int, title: str | None) -> str:
    schematic = load_schematic(path)
    drawing = schematic.cells[schematic.top]
    xs, ys = [], []
    for device in drawing.devices:
        xs += [device.box[0], device.box[2]]
        ys += [device.box[1], device.box[3]]
    for marker in drawing.markers:
        xs += [marker.box[0], marker.box[2]]
        ys += [marker.box[1], marker.box[3]]
    for wire in drawing.wires:
        xs += [p[0] for p in wire.points]
        ys += [p[1] for p in wire.points]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    heights = sorted(d.box[3] - d.box[1] for d in drawing.devices if d.box[3] > d.box[1]) or [1]
    unit = heights[len(heights) // 2] / 40  # one unit of the 40-tall MOS of the simple layout
    margin = 30 * unit
    scale = width / ((x1 - x0) + 2 * margin)
    height = int(((y1 - y0) + 2 * margin) * scale) + (24 if title else 0)

    def X(x):
        return (x - x0 + margin) * scale

    def Y(y):
        return (y - y0 + margin) * scale + (24 if title else 0)

    stroke = max(1.0, 1.2 * unit * scale)
    font = max(8.0, 9 * unit * scale)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" font-family="Helvetica, Arial, sans-serif">']
    out.append(f'<rect width="{width}" height="{height}" fill="white"/>')
    if title:
        out.append(f'<text x="8" y="17" font-size="14" font-weight="bold">{html.escape(title)}</text>')
    for wire in drawing.wires:
        points = " ".join(f"{X(x):.1f},{Y(y):.1f}" for x, y in wire.points)
        out.append(f'<polyline points="{points}" fill="none" stroke="#1f4e79" stroke-width="{stroke:.2f}"/>')
    for device in drawing.devices:
        bx0, by0, bx1, by1 = device.box
        out.append(
            f'<rect x="{X(bx0):.1f}" y="{Y(by0):.1f}" width="{(bx1 - bx0) * scale:.1f}" height="{(by1 - by0) * scale:.1f}" '
            f'fill="#f3f3f3" stroke="#333" stroke-width="{stroke:.2f}"/>'
        )
        control = next((p for p in device.pins if p.name == CONTROL.get(device.kind) and p.position), None)
        if control is not None:
            cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
            out.append(f'<line x1="{X(control.position[0]):.1f}" y1="{Y(control.position[1]):.1f}" x2="{X(cx):.1f}" y2="{Y(cy):.1f}" stroke="#c00000" stroke-width="{stroke:.2f}"/>')
        out.append(f'<text x="{X((bx0 + bx1) / 2):.1f}" y="{Y((by0 + by1) / 2) + font / 3:.1f}" font-size="{font:.1f}" text-anchor="middle">{html.escape(device.name)}</text>')
        for pin in device.pins:
            if pin.position is not None:
                out.append(f'<circle cx="{X(pin.position[0]):.1f}" cy="{Y(pin.position[1]):.1f}" r="{1.6 * stroke:.1f}" fill="#333"/>')
    for marker in drawing.markers:
        mx0, my0, mx1, my1 = marker.box
        colour = "#2e7d32" if marker.kind == "ground" else "#c62828" if marker.kind == "supply" else "#6a1b9a"
        out.append(f'<rect x="{X(mx0):.1f}" y="{Y(my0):.1f}" width="{(mx1 - mx0) * scale:.1f}" height="{(my1 - my0) * scale:.1f}" fill="{colour}" opacity="0.35"/>')
    for label in drawing.labels:
        x, y = label.position or label.anchor
        out.append(f'<text x="{X(x):.1f}" y="{Y(y):.1f}" font-size="{0.9 * font:.1f}" fill="#6a1b9a">{html.escape(label.net)}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("schematic", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--width", type=int, default=420)
    parser.add_argument("--title")
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(args.schematic, args.width, args.title), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
