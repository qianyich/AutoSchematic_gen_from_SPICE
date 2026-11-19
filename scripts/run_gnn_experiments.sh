#!/usr/bin/env bash
# All GNN runs of one seed (docs/GNN.md 9): training, Core40 drawings and scores.
#
#   TORCH_PY   a Python with PyTorch (training and prediction)
#   DATA_PY    a Python 3.10+ (schemgen: drawing and scoring)
#
# Usage: TORCH_PY=... DATA_PY=... bash scripts/run_gnn_experiments.sh SEED
# Results: data/runs/<config>_s<SEED>/ and data/results/gnn/<config>_s<SEED>.{csv,json}
set -euo pipefail
SEED=${1:-0}
TORCH_PY=${TORCH_PY:-python}
DATA_PY=${DATA_PY:-python3}
RUNS=${RUNS:-data/runs}
EPOCHS=${EPOCHS:-60}
PRE_EPOCHS=${PRE_EPOCHS:-40}
RESULTS=data/results/gnn
mkdir -p "$RUNS" "$RESULTS" data/schematics/gnn

score() {  # score <name>: predict, draw and score one run folder
    local name=$1
    "$TORCH_PY" scripts/train_gnn.py predict --ckpt "$RUNS/$name/best.pt" --out "$RUNS/$name/pred_core40.json"
    "$DATA_PY" scripts/generate_core40.py --predictions "$RUNS/$name/pred_core40.json" --out "data/schematics/gnn/$name"
    "$DATA_PY" scripts/evaluate_gnn_core40.py --schematics "data/schematics/gnn/$name" \
        --out "$RESULTS/$name.csv" --summary "$RESULTS/$name.json" 2> "$RESULTS/$name.problems.txt"
}

supervised() {  # supervised <name> <extra arguments...>
    local name=$1; shift
    "$TORCH_PY" -u scripts/train_gnn.py supervised --out "$RUNS/$name" --seed "$SEED" --epochs "$EPOCHS" "$@" > "$RUNS/$name.stdout" 2>&1
    score "$name"
}

# Supervised end to end: plain cross-entropy (imbalanced) and class-weighted.
supervised "supervised_plain_s$SEED" --loss plain
supervised "supervised_balanced_s$SEED" --loss balanced

# Self-supervised pretraining: generated negatives, and in-batch negatives only.
"$TORCH_PY" -u scripts/train_gnn.py pretrain --out "$RUNS/pretrain_generated_s$SEED" --seed "$SEED" --epochs "$PRE_EPOCHS" --negatives generated > "$RUNS/pretrain_generated_s$SEED.stdout" 2>&1
"$TORCH_PY" -u scripts/train_gnn.py pretrain --out "$RUNS/pretrain_inbatch_s$SEED" --seed "$SEED" --epochs "$PRE_EPOCHS" --negatives inbatch > "$RUNS/pretrain_inbatch_s$SEED.stdout" 2>&1

# Heads on a frozen encoder, trained on the imbalanced labels (plain), and the ablations.
supervised "frozen_generated_plain_s$SEED" --init "$RUNS/pretrain_generated_s$SEED/best.pt" --freeze-encoder --loss plain
supervised "frozen_generated_balanced_s$SEED" --init "$RUNS/pretrain_generated_s$SEED/best.pt" --freeze-encoder --loss balanced
supervised "frozen_inbatch_plain_s$SEED" --init "$RUNS/pretrain_inbatch_s$SEED/best.pt" --freeze-encoder --loss plain
supervised "frozen_random_plain_s$SEED" --freeze-encoder --loss plain
supervised "finetune_generated_plain_s$SEED" --init "$RUNS/pretrain_generated_s$SEED/best.pt" --loss plain

echo "seed $SEED done"
