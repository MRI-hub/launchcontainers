#!/usr/bin/env bash
# fMRIPrep 25.1.4 rerun of single sessions for the fieldmap-registration fix (lmc02).
# Same settings as ../run_local/launch_fmriprep_votcloc_missing.sh, plus:
#   pass 1: normal run into $OUT1 (only needed when the session's fieldmaps changed,
#           e.g. sub-10 ses-04 after adding fmap run-3) -> gives fieldmap ids + refs
#   pass 2: adds  --derivatives fmapreg=$XFM  so fMRIPrep REUSES the recomputed
#           boldref->fieldmap transforms instead of its own (broken) fmapreg step.
#
# Usage:  bash launch_fmriprep_fmapfix.sh <1|2> <sub,ses> [<sub,ses> ...]
#   e.g.  bash launch_fmriprep_fmapfix.sh 1 10,04
#         bash launch_fmriprep_fmapfix.sh 2 10,04 10,05
set -uo pipefail
umask 0002

fp_version=25.1.4
MAIN=/bcbl/home/public/Gari/VOTCLOC/main_exp
BIDS_DIR=$MAIN/BIDS
CODE_DIR=$MAIN/code
OLD_FP=$BIDS_DIR/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest
FS_DIR=$BIDS_DIR/derivatives/freesurfer-with_t2
OUT1=$BIDS_DIR/derivatives/fmriprep-25.1.4_fmapfix_pass1
OUT2=$BIDS_DIR/derivatives/fmriprep-25.1.4_fmapfix
XFM=$CODE_DIR/fmapreg_fix_2026-11/precomputed_xfm
SIF=${SIF:-/export/home/siwang/containers/fmriprep_${fp_version}.sif}
CACHE=${CACHE:-/export/home/siwang/fmriprep_work_missing}
FILTER_DIR=$CODE_DIR/bids_filter_fmriprep_missing
BIDSDB_ROOT=${BIDSDB_ROOT:-/tmp/${USER}_fmriprep_bidsdb}
NTHREADS=${NTHREADS:-20}
OMP=${OMP:-10}
MEM_MB=${MEM_MB:-50000}
# NO_STOP=1 drops --stop-on-first-crash. Needed for sub-10 ses-04: the report figure of
# fieldmap auto_00001 (fmap_rpt) always fails with a nilearn KeyError (plot only, the
# fieldmap itself is fine). With NO_STOP=1 fMRIPrep finishes everything else and exits 1.
STOP=(--stop-on-first-crash); [[ "${NO_STOP:-0}" == 1 ]] && STOP=()

PASS=${1:-}; shift || true
[[ "$PASS" == 1 || "$PASS" == 2 ]] && [[ $# -ge 1 ]] || { sed -n '2,12p' "$0"; exit 1; }
if [[ $PASS == 1 ]]; then OUT_DIR=$OUT1; else OUT_DIR=$OUT2; fi
for f in "$SIF" "$BIDS_DIR/.license" "$OLD_FP/dataset_description.json"; do
  [[ -e "$f" ]] || { echo "Missing: $f"; exit 1; }
done
mkdir -p "$OUT_DIR/logs" "$CACHE/templateflow" "$FILTER_DIR"

for pair in "$@"; do
  sub=${pair%,*}; ses=${pair#*,}
  if [[ $PASS == 2 ]]; then
    n=$(ls "$XFM/sub-$sub/ses-$ses/func/"*_from-boldref_to-auto*_xfm.txt 2>/dev/null | wc -l)
    nb=$(ls "$BIDS_DIR/sub-$sub/ses-$ses/func/"*_bold.nii.gz | wc -l)
    [[ $n -eq $nb ]] || { echo "sub-$sub ses-$ses: $n precomputed transforms for $nb bold runs -> run 01_compute first. skip"; continue; }
  fi

  filt=$FILTER_DIR/bids_filter_sub-${sub}_ses-${ses}.json
  cat > "$filt" <<EOF
{
  "t1w":   {"datatype": "anat", "session": "01", "suffix": "T1w"},
  "t2w":   {"datatype": "anat", "session": "01", "suffix": "T2w"},
  "bold":  {"datatype": "func", "session": "${ses}", "suffix": "bold"},
  "sbref": {"datatype": "func", "session": "${ses}", "suffix": "sbref"},
  "fmap":  {"datatype": "fmap", "session": "${ses}"}
}
EOF

  now=$(date +"%Y-%m-%dT%H-%M")
  log=$OUT_DIR/logs/sub-${sub}_ses-${ses}_pass${PASS}_${now}
  work=$CACHE/work_sub-${sub}_ses-${ses}          # pass 2 reuses pass-1 / November work dir
  bidsdb=$BIDSDB_ROOT/sub-${sub}_ses-${ses}_fmapfix_pass${PASS}_${now}   # fresh pybids index (BIDS may have changed)
  mkdir -p "$work" "$bidsdb"

  prev=$CACHE/prev_anat_sub-${sub}                 # anat-only copy of the April output
  if [[ ! -d "$prev/sub-$sub/ses-01/anat" ]]; then
    mkdir -p "$prev/sub-$sub/ses-01"
    cp "$OLD_FP/dataset_description.json" "$prev/"
    cp -r "$OLD_FP/sub-$sub/ses-01/anat" "$prev/sub-$sub/ses-01/"
  fi
  DERIV=(--derivatives anat=/prev_fmriprep)
  BIND_XFM=()
  if [[ $PASS == 2 ]]; then DERIV=(--derivatives anat=/prev_fmriprep fmapreg=/fmapreg); BIND_XFM=(-B "$XFM":/fmapreg:ro); fi

  echo "### fMRIPrep ${fp_version} pass $PASS: sub-$sub ses-$ses  (log: $log.{o,e})"
  unset PYTHONPATH
  export PYTHONDONTWRITEBYTECODE=1
  export SINGULARITYENV_TEMPLATEFLOW_HOME=/templateflow
  export SINGULARITYENV_HDF5_USE_FILE_LOCKING=FALSE
  singularity run --cleanenv --no-home --containall --writable-tmpfs \
    -B "$BIDS_DIR":/bids:ro \
    -B "$OUT_DIR":/output \
    -B "$prev":/prev_fmriprep:ro \
    "${BIND_XFM[@]}" \
    -B "$FS_DIR":/fsdir \
    -B "$FILTER_DIR":/filters:ro \
    -B "$CACHE/templateflow":/templateflow \
    -B "$work":/work \
    -B "$bidsdb":/bids_db \
    --pwd /work \
    "$SIF" \
    /bids /output participant \
    --participant-label "$sub" \
    --bids-filter-file /filters/$(basename "$filt") \
    "${DERIV[@]}" \
    --bids-database-dir /bids_db \
    -w /work -vv \
    --fs-license-file /bids/.license \
    --fs-subjects-dir /fsdir \
    --omp-nthreads "$OMP" --nthreads "$NTHREADS" --mem_mb "$MEM_MB" \
    --skip-bids-validation \
    --force bbr --bold2anat-init t2w \
    --output-spaces T1w func MNI152NLin2009cAsym fsnative fsaverage \
    --notrack "${STOP[@]}" \
    > "$log.o" 2> "$log.e"
  rc=$?
  echo "    exit code $rc for sub-$sub ses-$ses"
  echo "    crashed nodes: $(grep -o 'Node: [^ ]*' "$OUT_DIR"/sub-$sub/log/*/crash-*.txt 2>/dev/null | sed 's/.*Node: //' | sort -u | tr '\n' ' ')"
  if [[ $PASS == 2 ]]; then
    n=$(grep -c 'fmapreg_wf.coregister' "$log.o")
    echo "    fMRIPrep's own fmapreg ran $n times (must be 0 = precomputed transforms were used)"
  fi
done
