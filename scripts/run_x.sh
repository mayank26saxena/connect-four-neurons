#!/usr/bin/env bash
# PLAN.md addendum (x) on the GPU host: X2 matched switches, X1 bases on the main model, X3 second-seed trainings with rates and
# 39, then rotated bases on two ladder models. One log per stage in runs/. SMOKE=1 runs every analysis stage on small sets
# (no training).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p runs
uv run python -c "import torch; assert torch.cuda.is_available(), 'no CUDA'; print(torch.cuda.get_device_name(0))" > runs/x_cuda.txt
LOG=runs/x.log
stage() {
  local name=$1; shift
  echo "$(date -u +%FT%TZ) start $name" >> $LOG
  env "$@" > "runs/x_$name.log" 2>&1 || { echo "$(date -u +%FT%TZ) FAILED $name" >> $LOG; exit 1; }
  echo "$(date -u +%FT%TZ) done $name" >> $LOG
}
PY="uv run python -W ignore"
if [ "${SMOKE:-}" = 1 ]; then
  stage smoke_57 SMOKE=1 $PY scripts/57_resample_switches.py
  stage smoke_56 SMOKE=1 $PY scripts/56_bases.py
  echo "$(date -u +%FT%TZ) smoke done" >> $LOG; exit 0
fi
stage x2_switches $PY scripts/57_resample_switches.py
stage x1_bases $PY scripts/56_bases.py
for c in L6d64_s2 L6d128_s2 L6d192_s2 L6d512h16; do
  stage "train_$c" C4N_CONFIG="x/$c" $PY scripts/02_train.py
  stage "rates_$c" C4N_MODEL="checkpoints/x/$c/step_008000.pt" C4N_RESULTS="results/x/$c" $PY scripts/53_rates.py
  stage "orient_$c" C4N_MODEL="checkpoints/x/$c/step_008000.pt" C4N_RESULTS="results/x/$c" $PY scripts/39_orientation_followup.py
done
stage x9_bases_d64 BASES=neurons,rot C4N_MODEL=checkpoints/w/L6d64/step_008000.pt C4N_RESULTS=results/w/L6d64 $PY scripts/56_bases.py
stage x9_bases_d512 BASES=neurons,rot C4N_MODEL=checkpoints/robust/dm512_ff2048/step_008000.pt C4N_RESULTS=results/w/L6d512 $PY scripts/56_bases.py
echo "$(date -u +%FT%TZ) all done" >> $LOG
