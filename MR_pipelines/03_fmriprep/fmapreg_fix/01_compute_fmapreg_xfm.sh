#!/usr/bin/env bash
# Recompute the boldref->fieldmap transforms of one session (lmc02, fMRIPrep 25.1.4 container)
# and write them to $XFM as precomputed derivatives for pass 2 of launch_fmriprep_fmapfix.sh.
#
# Usage:  bash 01_compute_fmapreg_xfm.sh <sub> <ses> <fmriprep dir holding that session>
#   ses-05: fieldmaps unchanged -> use the April folder (November results are there)
#     bash 01_compute_fmapreg_xfm.sh 10 05 /bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest
#   ses-04: fieldmaps changed (run-3 added) -> use the pass-1 output
#     bash 01_compute_fmapreg_xfm.sh 10 04 /bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/derivatives/fmriprep-25.1.4_fmapfix_pass1
set -euo pipefail
umask 0002
sub=$1; ses=$2; FP=$3
HERE=$(cd "$(dirname "$0")" && pwd)
M=/bcbl/home/public/Gari/VOTCLOC/main_exp
XFM=$M/code/fmapreg_fix_2026-11/precomputed_xfm
SIF=${SIF:-/export/home/siwang/containers/fmriprep_25.1.4.sif}
WORK=${WORK:-/export/home/siwang/fmapreg_fix_work}
mkdir -p "$XFM" "$WORK" "$M/code/fmapreg_fix_2026-11/logs"
log=$M/code/fmapreg_fix_2026-11/logs/compute_xfm_sub-${sub}_ses-${ses}_$(date +%Y-%m-%dT%H-%M).log
echo "log: $log"
singularity exec --cleanenv -B /bcbl -B "$WORK" "$SIF" python "$HERE/compute_fmapreg_xfm.py" \
  --fp-dir "$FP" --bids "$M/BIDS" --sub "$sub" --ses "$ses" \
  --out "$XFM" --work "$WORK" --nprocs "${NPROCS:-20}" > "$log" 2>&1
sed -n '/^run /,$p' "$log"
