#!/usr/bin/env bash
# PLAN.md addendum (w) on the GPU host: W3 progress measures, then the W1 seed and W2 width trainings, rates, 40 and 39 per model.
# One log per stage in runs/.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p runs
uv run python -c "import torch; assert torch.cuda.is_available(), 'no CUDA'; print(torch.cuda.get_device_name(0))" > runs/w_cuda.txt
stage() {
  local name=$1; shift
  echo "$(date -u +%FT%TZ) start $name" >> runs/w.log
  env "$@" > "runs/$name.log" 2>&1 || { echo "$(date -u +%FT%TZ) FAILED $name" >> runs/w.log; exit 1; }
  echo "$(date -u +%FT%TZ) done $name" >> runs/w.log
}
PY="uv run python -W ignore"
stage w3_progress $PY scripts/52_progress.py
for c in main_s2 main_s3 L6d64 L6d128 L6d192; do
  stage "train_$c" C4N_CONFIG="w/$c" $PY scripts/02_train.py
done
stage rates_main C4N_RESULTS=results/w/main $PY scripts/53_rates.py
for c in main_s2 main_s3 L6d64 L6d128 L6d192; do
  stage "rates_$c" C4N_MODEL="checkpoints/w/$c/step_008000.pt" C4N_RESULTS="results/w/$c" $PY scripts/53_rates.py
done
stage rates_d512 C4N_MODEL=checkpoints/robust/dm512_ff2048/step_008000.pt C4N_RESULTS=results/w/L6d512 $PY scripts/53_rates.py
for c in main_s2 main_s3; do
  stage "vmap_$c" C4N_MODEL="checkpoints/w/$c/step_008000.pt" C4N_RESULTS="results/w/$c" $PY scripts/40_vertical_map.py
done
for c in main_s2 main_s3 L6d64 L6d128 L6d192; do
  stage "orient_$c" C4N_MODEL="checkpoints/w/$c/step_008000.pt" C4N_RESULTS="results/w/$c" $PY scripts/39_orientation_followup.py
done
stage orient_d512 C4N_MODEL=checkpoints/robust/dm512_ff2048/step_008000.pt C4N_RESULTS=results/w/L6d512 $PY scripts/39_orientation_followup.py
echo "$(date -u +%FT%TZ) all done" >> runs/w.log
