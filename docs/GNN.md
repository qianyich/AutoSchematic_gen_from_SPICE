# Placement GNN

This file defines the learning part of the project: what the GNN reads, what it predicts, how it is trained, how its predictions become a schematic, and how everything is scored.
The results are in `docs/GNN_REPORT.md`.

The placer and the router of section 7 are the simplest that work. The experiments of `docs/GNN_REPORT.md` use them. The pipeline places the predictions with the CP-SAT solver (`docs/SOLVER.md`) and wires them with the grid router (`docs/ROUTER.md`).

## 1. Pipeline

```
netlist --(reader)--> Cell --(gnn_data.circuit_graph)--> graph --(GNN)--> probabilities --(simple_layout)--> Schematic --(checker, AMSchem scores)--> scores
```

| Step | Module or script | Python |
|---|---|---|
| graph and labels of a cell | `schemgen.gnn_data`, `scripts/build_gnn_dataset.py` | 3.10+ (uses `schemgen.circuit` and `schemgen.agreement`) |
| model, training, prediction | `schemgen.gnn`, `scripts/train_gnn.py` | any Python with PyTorch, 3.9+ |
| placement, routing, drawing | `schemgen.simple_layout`, `scripts/generate_core40.py` | 3.10+ |
| scores | `scripts/evaluate_gnn_core40.py` (uses `schemgen.agreement` and `schemgen.metrics`) | 3.10+ |

`schemgen.gnn` imports no other schemgen module, so the training environment needs only PyTorch. The two halves exchange JSON files.

## 2. Inputs and labels

### 2.1 Graph (input)

A cell becomes a bipartite graph of devices and nets (`circuit_graph`):

- one node per device, with its kind (`vocab.KINDS`, 16 kinds of FORMAT 1.2);
- one node per net, with three flags: port, supply, ground. Supply and ground are found by name (`VDD`, `AVDD`, `VCC`, ... and `0`, `GND`, `VSS`, ...), because a netlist does not mark them;
- one edge per pin, typed by its role (`vocab.ROLES`): the pin name together with the family of the device, so the gate of a MOS (`mos_G`) and pin 1 of a resistor (`two_1`) differ. Block pins keep their number up to 8.

The model computes these features from the graph (`schemgen.gnn.data`):

| Node | Features |
|---|---|
| device (21) | one-hot kind; diode-connected (G on D of a MOS, B on C of a BJT); pin count / 8; on a supply; on ground; control pin (G or B) on a port |
| net (6) | port; supply; ground; log(1 + pin count) / 3; share of control pins; distinct devices / 10 |
| pair (4) | shares a signal net; shares a supply or ground net; same kind; shared signal nets / 3 |

Device and net names are not features. Only the supply and ground flags read names.

### 2.2 Labels (output)

Five heads. Every label is read from a drawing of the cell (`drawing_labels`) with the rules of the AMSchem scores in `schemgen.agreement`, so the targets are the quantities that S_rel and S_orient measure.

| Head | Per | Classes | Rule |
|---|---|---|---|
| `orient` | device | 16: direction (right, left, down, up) × side (1, -1, 0, x) | `orientation_class`: direction from S to D of a MOS (E to C of a BJT, pin 1 to pin 2 otherwise) and the side of G (B, pin 3). `x`: no third pin. This is what S_orient compares. |
| `rel` | pair (i, j), i < j | left, right, above, below | `relation`: where j lies as seen from i, box centres, the larger offset decides. This is what S_rel compares. |
| `h3` | pair | left, same, right | column order of j against i; "same" within 0.25 of the median device height |
| `v3` | pair | above, same, below | row order, same tolerance |
| `sym` | pair of the same three-pin kind | no, yes | yes: the pair shares a net, lies in one row, has one direction and opposite sides (a mirrored pair). Other pairs: no label. |

Labels of -1 (unknown orientation, pairs with equal centres, `sym` of other kinds) are left out of the loss and of the scores.

## 3. Dataset

`scripts/build_gnn_dataset.py` writes `data/gnn/`:

| File | Content |
|---|---|
| `train.jsonl`, `val.jsonl` | cells of the AnalogGenie drawings of the Analog Canvas gallery, split 90/10 by graph hash, so copies of one circuit never sit on both sides |
| `test_core40.jsonl` | the top cell of each of the 40 AMSchem Core40 cases, labelled from its reference drawing |
| `meta.json` | vocabularies, counts, label counts per split, and the gallery cells removed as copies of Core40 circuits |

Each line: `{"id", "source", "graph", "labels", "hash"}`; Core40 records also have `family` and `tier`.
A gallery cell whose graph is isomorphic to a Core40 circuit (same kinds, net flags and pin roles; Weisfeiler-Lehman hash, then an exact isomorphism test) is removed from the training data.

Only the AnalogGenie source of the gallery is used, because its MIT license allows redistribution. The other gallery sources are not used.

## 4. Model

`schemgen.gnn.model.PlacementGNN`, 985,116 parameters with the defaults (hidden 128, 4 layers, dropout 0.1): 882,304 in the encoder and 102,812 in the heads.

- Encoder: device and net features go through small MLPs. Each layer sends messages from devices to nets and back; a message is an MLP of the sender state and the pin-role embedding, averaged over the neighbours; the update is residual with layer norm. A last step adds the mean device state of the graph, so each device knows its whole circuit. Plain PyTorch (`index_add_`), no PyG.
- Heads: `orient` is an MLP on the device state. The pair heads share an MLP on `[h_i + h_j, |h_i - h_j|, h_i * h_j, h_j - h_i, pair features]`; the term `h_j - h_i` keeps the order of the pair, which left and right need. Then one linear layer per head.

## 5. Training

### 5.1 Supervised

`train_gnn.py supervised`: the sum of one cross-entropy per head, AdamW (lr 1e-3, weight decay 1e-4), cosine schedule, 60 epochs, batches of 32 graphs.

- `--loss plain`: every label counts once, with the class imbalance of the data.
- `--loss balanced`: each class weighted by the inverse square root of its training frequency, mean weight 1.

The kept model is the epoch with the best mean macro-F1 over the five heads on the validation set.

### 5.2 Contrastive pretraining with generated negatives

`train_gnn.py pretrain` trains the encoder without any placement label (`schemgen.gnn.contrastive`).

- Anchors: pairs of devices. Up to 4 per graph are *equivalent pairs*: two devices with the same Weisfeiler-Lehman colour that share a net, such as the halves of a differential pair or a current mirror. The rest are random pairs.
- Positive: the same pair in a second forward pass with another dropout mask.
- Negatives: the other anchors of the batch, and, for an equivalent pair, two *generated negatives*: copies of the graph in which one pin of the second device is moved to another signal net (or a new net), checked to make the pair no longer equivalent.
- Loss: InfoNCE on a projected pair embedding (64 dimensions, temperature 0.2), 40 epochs.

`--negatives inbatch` drops the generated negatives (ablation).

### 5.3 Heads on a frozen encoder

`train_gnn.py supervised --init <pretrained checkpoint> --freeze-encoder` loads the pretrained encoder, freezes it, and trains new heads. Without `--init`, the frozen encoder is random (ablation). Without `--freeze-encoder`, the whole model is fine-tuned (ablation).

## 6. Prediction file

`train_gnn.py predict` writes one JSON list. Each element:

```json
{"id": "ldo_easy_03", "devices": ["V_1", "V_2", "HJ", "R1"], "pairs": [[0, 1], [0, 2], "..."],
 "classes": {"orient": ["right|1", "..."], "rel": ["left", "right", "above", "below"], "h3": ["left", "same", "right"], "v3": ["above", "same", "below"], "sym": ["no", "yes"]},
 "probs": {"orient": [[0.01, "..."], "..."], "rel": [[0.7, 0.1, 0.1, 0.1], "..."], "h3": ["..."], "v3": ["..."], "sym": ["..."]}}
```

`probs[head][k]` is the probability of each class for device k (`orient`) or pair k (pair heads). This is the interface to the CP-SAT solver (`docs/SOLVER.md`). It reads these probabilities as constraints with confidences.

## 7. Simple placer and router

`schemgen.simple_layout`, used by `scripts/generate_core40.py`. It is the simplest method that gives valid drawings. The pipeline replaces it with the CP-SAT solver and the grid router.

- Placer: each device scores `sum_j P(right of j) - P(left of j)` from `h3`; devices sorted by the score form columns, where neighbours join a column while their mean P(same) is above 0.5. Rows the same way from `v3`. A taken grid cell moves the later device to the next free column. Pitch 100 in x and y. The `orient` class picks the rotation and mirror of each symbol.
- Router: supply and ground nets get a marker at every pin and no wire. Every other net is a minimum spanning tree of its pins (Manhattan distance); each edge is a straight or L-shaped wire, the first of the two L shapes that breaks no rule (no touch or overlap with another net, no pin inside the wire, no device box of another net). An edge that cannot be drawn is left out, and each piece of a net that stays apart gets a label, as does every port net. So every drawing is consistent.
- Symbols: MOS and BJT 40 × 40 with the gate on the left, two-pin devices 20 × 40, blocks as boxes with pins on both sides. All points are on the grid of 10.

- Gate-side rule (`--gate-rule`, `apply_gate_rule`): the netlist cannot tell which half of a symmetric pair is drawn on the left, so after placement each predicted mirrored pair (P(sym) > 0.5, same row) gets its gate sides from the placement: inwards when the two control pins share a net (a current mirror), outwards otherwise (a differential pair). The directions stay as predicted.

Baselines with the same placer and router: `--mode grid` (no model: netlist order on a square grid) and `--mode oracle` (the labels of the reference instead of predictions: the ceiling of this placer and router).

## 8. Metrics

### 8.1 Classifier

Per head: macro-F1 (the mean of the per-class F1 over the classes that occur), plus accuracy. Macro-F1 is used because the classes are imbalanced: a head that never says "same" still has a high accuracy. The summary is the mean macro-F1 of the five heads.

### 8.2 Core40 drawings

`scripts/evaluate_gnn_core40.py` scores every case with `schemgen.agreement.score_case` (METRICS 7) and adds layout metrics. All values are deterministic.

| Key | Definition | Better |
|---|---|---|
| `valid` | % of cases with a valid drawing (METRICS 7: no error, no inconsistency, every pin drawn, no touching nets, Manhattan wires, no wire through an unrelated device) | higher |
| `s_rel` | share of device pairs whose relation (left, right, above, below) is the one of the reference | higher |
| `s_orient` | share of devices whose orientation class is the one of the reference | higher |
| `s_cross`, `s_bend` | 1 - \|C - C*\| / max(1, C, C*) for crossings and bends: closeness to the reference count | higher |
| `crossings_abs`, `bends_abs` | crossings and bends of the drawing (METRICS 3) | lower |
| `symmetry_offset` | mean offset of the reference's mirrored pairs from one vertical axis (METRICS 3.1, box centres), in median device heights | lower |
| `mirrored_pairs` | share of those pairs drawn as mirror images (same rotation, different mirror) | higher |
| `signal_flow` | share of input-to-output paths that run left to right (METRICS 3.2), with the ports of the reference | higher |

Invalid cases score 0 on the four S values, as in the AMSchem paper. The AMSchem row comes from scoring its published outputs with the same code (METRICS 7.1).

## 9. Experiments

`scripts/run_gnn_experiments.sh SEED` runs every configuration for one seed; `scripts/summarize_gnn_runs.py` makes the tables of `docs/GNN_REPORT.md`.

| Config | Encoder | Heads trained on |
|---|---|---|
| `supervised_plain` | trained end to end | imbalanced labels, plain cross-entropy |
| `supervised_balanced` | trained end to end | class-weighted cross-entropy |
| `frozen_generated_plain` | pretrained with generated negatives, frozen | imbalanced labels, plain |
| `frozen_generated_balanced` | same | class-weighted |
| `frozen_inbatch_plain` | pretrained with in-batch negatives only, frozen | plain |
| `frozen_random_plain` | random, frozen | plain |
| `finetune_generated_plain` | pretrained with generated negatives, then fine-tuned | plain |
