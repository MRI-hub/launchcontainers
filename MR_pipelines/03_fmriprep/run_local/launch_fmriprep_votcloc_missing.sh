#!/usr/bin/env bash
# fMRIPrep 25.1.4 for VOTCLOC sessions that were missing from the April 2026
# run (derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest), so they match it.
#
# Same as tlei's run (logs/25.1.4_main_2026-04-14/*.o, sub-*/log/*/fmriprep.toml):
#   fmriprep 25.1.4, --fs-subjects-dir = freesurfer-with_t2, --force bbr,
#   --bold2anat-init t2w, --output-spaces T1w func MNI152NLin2009cAsym fsnative fsaverage
#
# Same anatomy:
#   * The April run used ONLY ses-01 run-01 T1w + T2w (outputs are named
#     sub-XX_ses-01_run-01_desc-preproc_T1w ...). A BIDS filter restricts
#     t1w/t2w to ses-01 run-01, and bold/sbref/fmap to the missing session.
#   * --derivatives anat=<copy of April sub-XX/ses-01/anat ONLY> reuses the precomputed
#     T1w preproc, brain mask, segmentation, MNI and fsnative transforms
#     instead of recomputing them. It is mounted READ-ONLY.
#
# Output goes to a NEW folder (…_missing), so tlei's output is never touched.
#
# Usage:  bash launch_fmriprep_votcloc_missing.sh <sub>,<ses> [<sub>,<ses> ...]
#   e.g.  bash launch_fmriprep_votcloc_missing.sh 05,08 08,04 10,05
# Runs the pairs one after the other.

set -uo pipefail

fp_version=25.1.4
MAIN=/bcbl/home/public/Gari/VOTCLOC/main_exp
BIDS_DIR=$MAIN/BIDS
CODE_DIR=$MAIN/code
OLD_FP=$BIDS_DIR/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest
FS_DIR=$BIDS_DIR/derivatives/freesurfer-with_t2
OUT_DIR=$BIDS_DIR/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest_missing
SIF=${SIF:-/bcbl/home/public/Gari/containers/fmriprep_${fp_version}.sif}
CACHE=${CACHE:-$MAIN/fmriprep_tmps_${fp_version}_missing}   # work dir; set CACHE=/local/disk/... to keep it off /bcbl
FILTER_DIR=$CODE_DIR/bids_filter_fmriprep_missing
# pybids' SQLite index fails on NFS/GPFS ("disk I/O error"): keep it on a LOCAL disk
BIDSDB_ROOT=${BIDSDB_ROOT:-/tmp/${USER}_fmriprep_bidsdb}

NTHREADS=${NTHREADS:-20}
OMP=${OMP:-10}
MEM_MB=${MEM_MB:-50000}

[[ $# -ge 1 ]] || { sed -n '2,23p' "$0"; exit 1; }
for f in "$SIF" "$BIDS_DIR/.license" "$OLD_FP/dataset_description.json"; do
  [[ -e "$f" ]] || { echo "Missing: $f"; exit 1; }
done

mkdir -p "$OUT_DIR/logs" "$CACHE/templateflow" "$FILTER_DIR"

for pair in "$@"; do
  sub=${pair%,*}; ses=${pair#*,}
  [[ -d "$BIDS_DIR/sub-$sub/ses-$ses/func" ]] || { echo "No func for sub-$sub ses-$ses, skip"; continue; }
  [[ -d "$FS_DIR/sub-$sub/surf" ]] || { echo "No FreeSurfer for sub-$sub in $FS_DIR, skip"; continue; }
  ls "$OLD_FP"/sub-$sub/ses-01/anat/sub-${sub}_ses-01_run-01_desc-preproc_T1w.nii.gz >/dev/null 2>&1 \
    || { echo "No April anat for sub-$sub, skip"; continue; }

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
  log=$OUT_DIR/logs/sub-${sub}_ses-${ses}_${now}
  work=$CACHE/work_sub-${sub}_ses-${ses}
  bidsdb=$BIDSDB_ROOT/sub-${sub}_ses-${ses}
  mkdir -p "$work" "$bidsdb"

  # Anat-ONLY copy of the April output. Pointing --derivatives at the whole
  # April folder made fMRIPrep also pick up OTHER sessions' fieldmaps
  # (fmapid-auto00000/1 from ses-01..) as "precomputed" -> crash / wrong SDC.
  prev=$CACHE/prev_anat_sub-${sub}
  if [[ ! -d "$prev/sub-$sub/ses-01/anat" ]]; then
    mkdir -p "$prev/sub-$sub/ses-01"
    cp "$OLD_FP/dataset_description.json" "$prev/"
    cp -r "$OLD_FP/sub-$sub/ses-01/anat" "$prev/sub-$sub/ses-01/"
  fi

  echo "### fMRIPrep ${fp_version}: sub-$sub ses-$ses  (log: $log.{o,e})"
  unset PYTHONPATH
  export PYTHONDONTWRITEBYTECODE=1
  export SINGULARITYENV_TEMPLATEFLOW_HOME=/templateflow
  # HDF5 file locking fails on NFS (/export): parallel antsApplyTransforms on the
  # same .h5 transform crashed with "H5Fopen(): unable to synchronously open file"
  export SINGULARITYENV_HDF5_USE_FILE_LOCKING=FALSE
  singularity run --cleanenv --no-home --containall --writable-tmpfs \
    -B "$BIDS_DIR":/bids:ro \
    -B "$OUT_DIR":/output \
    -B "$prev":/prev_fmriprep:ro \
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
    --derivatives anat=/prev_fmriprep \
    --bids-database-dir /bids_db \
    -w /work -vv \
    --fs-license-file /bids/.license \
    --fs-subjects-dir /fsdir \
    --omp-nthreads "$OMP" --nthreads "$NTHREADS" --mem_mb "$MEM_MB" \
    --skip-bids-validation \
    --force bbr --bold2anat-init t2w \
    --output-spaces T1w func MNI152NLin2009cAsym fsnative fsaverage \
    --notrack --stop-on-first-crash \
    > "$log.o" 2> "$log.e"
  echo "    exit code $? for sub-$sub ses-$ses"
done
