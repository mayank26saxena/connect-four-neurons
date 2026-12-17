#!/usr/bin/env bash
# (x) rerun on the GPU host: X1 bases on the main model and rotated bases on 6x64, with the replacement patch of PLAN (x).
# SMOKE=1 runs a wiring check only. One log per stage in runs/.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p runs
uv run python -c "import torch; assert torch.cuda.is_available(), 'no CUDA'; print(torch.cuda.get_device_name(0))" > runs/xr_cuda.txt
LOG=runs/xr.log
stage() {
  local name=$1; shift
  echo "$(date -u +%FT%TZ) start $name" >> $LOG
  env "$@" > "runs/xr_$name.log" 2>&1 || { echo "$(date -u +%FT%TZ) FAILED $name" >> $LOG; exit 1; }
  echo "$(date -u +%FT%TZ) done $name" >> $LOG
}
PY="uv run python -W ignore"
if [ "${SMOKE:-}" = 1 ]; then
  stage smoke_56 SMOKE=1 $PY scripts/56_bases.py
  echo "$(date -u +%FT%TZ) smoke done" >> $LOG; exit 0
fi
if [ "${ONLY:-}" = d512 ]; then
  stage x9_bases_d512 BASES=neurons,rot C4N_MODEL=checkpoints/robust/dm512_ff2048/step_008000.pt C4N_RESULTS=results/w/L6d512 $PY scripts/56_bases.py
  echo "$(date -u +%FT%TZ) all done" >> $LOG; exit 0
fi
stage x1_bases $PY scripts/56_bases.py
stage x9_bases_d64 BASES=neurons,rot C4N_MODEL=checkpoints/w/L6d64/step_008000.pt C4N_RESULTS=results/w/L6d64 $PY scripts/56_bases.py
echo "$(date -u +%FT%TZ) all done" >> $LOG
