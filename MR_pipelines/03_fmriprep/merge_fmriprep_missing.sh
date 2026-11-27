#!/usr/bin/env bash
# Move the fMRIPrep 25.1.4 outputs of the 3 sessions that were missing from the
# April 2026 run (…_missing) into the April folder, so one derivatives folder
# covers every BIDS session.
#
# Moved (only files that do NOT already exist in the April folder):
#   sub-XX/ses-YY/            (func + fmap of the new session)
#   sub-XX/figures/*          (new ses-YY figures; ses-01 anat figures already exist -> stay)
#   sub-XX/log/<run>/         (this run's log folder)
#   sub-XX_ses-YY_func.html
#   logs/*                    -> logs/25.1.4_missing_2026-11/
# Never moved (April already has them, April copies are kept):
#   sub-XX/ses-01/anat/*, sub-XX_anat.html, dataset_description.json, desc-*_dseg.tsv, .bidsignore
#
# Nothing is overwritten (mv -n) and nothing is deleted. Leftovers stay in _missing.
#
# Usage:  bash merge_fmriprep_missing.sh            # dry run: prints what would move
#         bash merge_fmriprep_missing.sh --execute  # move
set -euo pipefail

D=/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/derivatives
SRC=$D/fmriprep-25.1.4_t2w_fmapsbref_newest_missing
DST=$D/fmriprep-25.1.4_t2w_fmapsbref_newest
PAIRS="05,08 08,04 10,05"
EXEC=0; [[ "${1:-}" == "--execute" ]] && EXEC=1

n_move=0; n_skip=0
move() {  # move <src> <dst>; skip if dst exists
  local s=$1 d=$2
  if [[ -e "$d" ]]; then echo "  SKIP (exists in April): ${d#$DST/}"; n_skip=$((n_skip+1)); return; fi
  n_move=$((n_move+1))
  if (( EXEC )); then mkdir -p "$(dirname "$d")"; mv -n "$s" "$d"; else echo "  move ${s#$SRC/}"; fi
}

for p in $PAIRS; do
  sub=${p%,*}; ses=${p#*,}
  echo "== sub-$sub ses-$ses"
  [[ -d "$SRC/sub-$sub/ses-$ses" ]] || { echo "  no ses-$ses in _missing (already moved?)"; continue; }
  move "$SRC/sub-$sub/ses-$ses"                 "$DST/sub-$sub/ses-$ses"
  move "$SRC/sub-${sub}_ses-${ses}_func.html"   "$DST/sub-${sub}_ses-${ses}_func.html"
  for f in "$SRC"/sub-$sub/figures/*; do
    b=$(basename "$f")
    if [[ -e "$DST/sub-$sub/figures/$b" ]]; then n_skip=$((n_skip+1)); else move "$f" "$DST/sub-$sub/figures/$b"; fi
  done
  for r in "$SRC"/sub-$sub/log/*/; do
    move "${r%/}" "$DST/sub-$sub/log/$(basename "$r")"
  done
done

echo "== run logs"
for f in "$SRC"/logs/*; do
  move "$f" "$DST/logs/25.1.4_missing_2026-11/$(basename "$f")"
done

echo
if (( EXEC )); then echo "Moved $n_move items, skipped $n_skip that April already has."
else echo "DRY RUN: would move $n_move items, skip $n_skip that April already has. Add --execute to move."; fi
