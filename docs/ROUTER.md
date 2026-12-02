# Router (T4)

Status: first version. Module `schemgen.router`, settings in the "router" section of `configs/layout.json`.
The renderer of T4 is `schemgen.render` (`scripts/render_svg.py`).

The router replaces `simple_layout.route`, which draws one straight or L-shaped wire per edge of a spanning tree and a label for every edge that does not fit.

## 1. Use

```bash
python scripts/generate_core40.py --predictions data/runs/supervised_balanced_s1/pred_core40.json --placer solver --router grid --out data/schematics/pipeline/supervised_balanced_s1
```

```bash
python scripts/evaluate_gnn_core40.py --schematics data/schematics/pipeline/supervised_balanced_s1 --out data/results/pipeline/supervised_balanced_s1.csv --summary data/results/pipeline/supervised_balanced_s1.json
```

- `--router grid` works with every placer (`--placer simple`, `--placer solver`) and mode (`--mode oracle`); `--router-set KEY=VALUE` overrides single settings.
- `scripts/tune_solver.py --router grid` scores it on the validation cells.
- From Python: `schemgen.router.route(cell, devices, options)` returns `(markers, wires, labels)`, the interface of `simple_layout.route`; `schematic_from_devices(netlist, name, devices, options)` returns the schematic.

## 2. Method

| Part | Rule |
|---|---|
| Grid | Points `grid` (10) apart. Device boxes, enlarged by `keepout`, and marker boxes are blocked. |
| Pin access | Each drawn pin gets one access point, one step outside its box on the side of the box edge it sits on. A wire leaves a pin only through it, so wires never run along a symbol. |
| Nets | Each signal net grows as a Steiner tree: from one pin, A* joins the nearest unjoined pin to any point of the tree. Cost per step 1, per bend `bend_cost`, per crossing `cross_cost`. |
| Rules | Two nets never share a point, except a crossing where both run straight through and neither ends, bends or branches. Points where a net branches become wire ends, so a T connection is three wire ends (FORMAT 2.4), and no wire passes through a device (AMSchem validity). |
| Order and retries | Two-pin nets first, then by size. When pins stay unjoined, the router starts again with the failed nets first, up to `rounds` times, and keeps the best attempt. |
| Supply and ground | A marker at every pin, pointing away from the box edge of the pin, so it never sits inside its own device (the simple router drew the VDD marker of the LDO-07 op-amp inside the op-amp). A net is a supply when its name is a supply name, or when it is the bulk of `supply_bulks` (3) pmos or more, as net30 of Core40 Bandgap-01. An nmos bulk does not count, because it can sit on an output (Core40 SISO-03). |
| Ports | A port net gets a port marker at the end of a stub of length `stub`, on the side away from the middle of the circuit where there is room; otherwise a label. |
| Labels | Every piece of a net that stays apart gets a label, so every drawing is consistent. In addition, nets with `label_min_crossings` crossings or `label_min_length` steps of wire are drawn as labels, worst first, while the drawing keeps at most `max(label_budget, label_per_device × devices)` labels and only when it lowers the crossings (TASKS 2, step 5). The budget grows with the circuit: large circuits get their long bias nets labelled, as in hand drawings, small circuits are fully wired. The shared config sets `label_per_device` to 0 (section 3). Labels then remain only for pieces that cannot be wired, for ports without room for a port marker, and for hidden pins (next row). |
| Hidden pins | A hidden pin, such as the bulk of a three-pin MOS symbol, joins its net only by a name (FORMAT 2.4 rule 5). When no marker or label names that net, the router puts one label on the drawn part of the net. A bulk on the net of its own drawn source needs none, because it follows the source. |

Not done yet: mirrored routing of mirrored pairs (TASKS 2, step 3) and supply rails above and below the rows (step 6).

## 3. Settings

Chosen on the validation cells (80, `scripts/tune_solver.py --router grid`, solver placements of `supervised_balanced_s1`):

| Router setting (validation) | labels | crossings | bends |
|---|---|---|---|
| simple router | 14.7 | 1.3 | 10.0 |
| grid, `keepout` 10 | 6.5 | 6.3 | 26.1 |
| grid, `keepout` 0 | 1.1 | 9.7 | 34.8 |
| grid, `keepout` 0, `label_per_device` 0.4 | 3.1 | 7.1 | 31.6 |
| **grid, `keepout` 0, `label_per_device` 0.6** | **5.8** | **4.7** | 27.8 |
| grid, `keepout` 10, `label_per_device` 0.6 | 8.4 | 4.7 | 23.7 |

`keepout` 0 still keeps wires one grid step away from every symbol (the access points), but leaves three lanes instead of one between devices that the solver places 40 apart. A larger `bend_cost` (10, 20) lowered the bends only from 21 to 19 on Core40 seed 1 and raised the crossings, so it stays at 3.
Wider solver spacing (`margin` 30) also helps the router, but cost 0.02 S_rel on validation, so the solver settings stay as in docs/SOLVER.md.

Since 2026-12-01 the shared config sets `label_per_device` to 0 and `supply_bulks` to 3. A net that the router draws as labels shows as names without wires, and the Core40 references and the AMSchem outputs wire every net. `label_per_device` 0 follows these drawings. `supply_bulks` 3 does not. It follows the convention that a net on the bulks of several pmos is a supply. On Core40 it draws five nets with supply markers that the references and AMSchem wire: net30 of Bandgap-01, net1 of comparator_easy_01, and the ports P4 of Comparator-14, net1 of ldo_medium_02 and P1 of ldo_medium_04. These three ports get supply markers instead of port markers. Wired on the same placements, the five drawings have 21, 2, 6, 8 and 28 crossings instead of 12, 2, 4, 5 and 23. The settings are not chosen by a search over Core40 scores, and the validation table above predates them. Core40, seed 1, solver placements (`scripts/core40_levels.py`):

| Router setting (Core40) | label joins | crossings | bends | s_cross | s_bend |
|---|---|---|---|---|---|
| `label_per_device` 0.6 (before) | 2.50 | 2.65 | 21.6 | 0.434 | 0.565 |
| **`label_per_device` 0, `supply_bulks` 3** | **0** | 5.53 | 26.6 | **0.500** | 0.504 |
| AMSchem outputs | 0 | 6.83 | 20.2 | 0.483 | 0.644 |

Label joins are the net pieces per drawing that only a label joins. The crossings double and the bends rise by a quarter. s_cross still rises, because it scores the closeness to the crossings of the reference, not a low count. All 40 drawings stay valid.

## 4. Results on Core40

Mean of the `supervised_balanced` seeds 0, 1 and 2 (oracle: one run). Labels are counted from the drawings. These rows use the earlier `label_per_device` 0.6. Section 3 gives the pipeline with the current setting.

| Placer + router | valid % | crossings | bends | labels | s_cross | s_bend | overlaps | wires through devices |
|---|---|---|---|---|---|---|---|---|
| simple + simple (TASKS 0.3) | 100 | 4.93 | 11.2 | 9.8 | 0.396 | 0.735 | 0.025 | 3.7 |
| simple + **grid** | 100 | 3.76 | 23.1 | **3.8** | 0.404 | 0.540 | **0** | **0** |
| solver + simple | 100 | 1.05 | 7.6 | 11.7 | 0.320 | 0.627 | 0.025 | 3.6 |
| **solver + grid (the pipeline)** | 100 | 2.70 | 22.1 | **3.9** | **0.413** | 0.550 | **0** | **0** |
| oracle, simple + simple | 100 | 1.43 | 9.8 | 7.6 | 0.312 | 0.715 | 0.025 | 2.7 |
| oracle, simple + **grid** | 100 | **1.33** | 14.3 | **3.0** | **0.445** | 0.754 | **0** | **0** |
| oracle, solver + grid | 100 | 1.30 | 14.6 | 3.1 | 0.419 | 0.742 | 0 | 0 |

The pipeline row keeps the placement scores of the solver (s_rel 0.575, symmetry offset 1.19, mirrored pairs 0.80); its area is 7.5 (5.8 with the simple router) because of the port stubs and wires around the outside.

Against the targets of TASKS 2 (the router alone, on the same placements):

| Metric | GNN placements (simple placer): now → grid | target | oracle placements: now → grid | target |
|---|---|---|---|---|
| valid | 100 → 100 | 100 ✓ | 100 → 100 | 100 ✓ |
| labels | 9.8 → 3.8 | ≤ 5 ✓ | 7.6 → 3.0 | ≤ 4 ✓ |
| crossings | 4.93 → 3.76 | ≤ 2.5 ✗ | 1.43 → 1.33 | ≤ 1.0 ✗ |
| bends | 11.2 → 23.1 | ≤ 10 ✗ | 9.8 → 14.3 | ≤ 9 ✗ |
| s_cross | 0.396 → 0.404 | ≥ 0.45 ✗ | 0.312 → 0.445 | ≥ 0.40 ✓ |

What the numbers say:

- **Labels fall by more than half and crossings fall at the same time** on every placement. The simple router's few crossings and bends were bought with labels: every hard edge became a name. The grid router wires those nets.
- **Bends roughly double.** A wired net bends where the simple router would have written two labels. A higher bend cost does not change this much (above); the bends sit mostly in the hard tier (seed 1, pipeline: Easy 9.8, Medium 20.1, Hard 45.9 bends; human references: 6.2, 10.7, 18.0). This is the main open point of the router.
- **No overlap and no wire through a device are left** (both were present with the simple router in every configuration).
- Crossings by tier (seed 1, pipeline): Easy 0.46, Medium 2.3, Hard 8.0; human references 0.92, 2.0, 4.3. Easy and medium circuits are at the level of the hand drawings; the hard ones are not.

## 5. Next steps

- Bends: route nets that share a device row along one track (a bus) instead of one tree each, and try both exit corners at each pin access point.
- Mirrored routing of mirrored pairs (TASKS 2, step 3), so that the wires of a differential pair are mirror images too.
- Supply rails: one VDD wire above the top row and one ground wire below the bottom row where three or more pins share them (TASKS 2, step 6).
- The op-amp symbol of `simple_layout` puts pin 1 (the output in Core40) on the input side, so op-amps are drawn facing the wrong way.
