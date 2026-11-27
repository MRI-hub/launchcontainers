#!/usr/bin/env bash
# Replace the sub-10 ses-04 / ses-05 fMRIPrep outputs in the April folder by the
# fieldmap-fixed pass-2 outputs. Old outputs are MOVED to a backup folder (nothing
# is deleted). The precomputed transforms that pass 2 applied are copied next to
# the new func outputs, because fMRIPrep does not re-save reused transforms.
#
# Usage:  bash 02_swap_into_april.sh 04 05            # dry run
#         bash 02_swap_into_april.sh --execute 04 05
set -euo pipefail
umask 0002
D=/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/derivatives
DST=$D/fmriprep-25.1.4_t2w_fmapsbref_newest
NEW=$D/fmriprep-25.1.4_fmapfix
BK=$D/backup_fmriprep-25.1.4_before_fmapfix_2026-11
XFM=/bcbl/home/public/Gari/VOTCLOC/main_exp/code/fmapreg_fix_2026-11/precomputed_xfm
sub=10
EXEC=0; [[ "${1:-}" == "--execute" ]] && { EXEC=1; shift; }
[[ $# -ge 1 ]] || { sed -n '2,10p' "$0"; exit 1; }

mv_() { # mv_ <src> <dst>   (never overwrites)
  if [[ -e "$2" ]]; then echo "  !! target exists, skip: $2"; return; fi
  if (( EXEC )); then mkdir -p "$(dirname "$2")"; mv -n "$1" "$2"; else echo "  mv ${1#$D/} -> ${2#$D/}"; fi
}

for ses in "$@"; do
  echo "== sub-$sub ses-$ses"
  [[ -d $NEW/sub-$sub/ses-$ses/func ]] || { echo "  no pass-2 output for ses-$ses, skip"; continue; }
  n=$(ls "$NEW"/sub-$sub/ses-$ses/func/*space-T1w_desc-preproc_bold.nii.gz | wc -l)
  echo "  pass-2 output has $n preproc runs"
  echo "  -- old -> backup"
  mv_ "$DST/sub-$sub/ses-$ses" "$BK/sub-$sub/ses-$ses"
  mv_ "$DST/sub-${sub}_ses-${ses}_func.html" "$BK/sub-${sub}_ses-${ses}_func.html"
  nf=0; for f in "$DST"/sub-$sub/figures/sub-${sub}_ses-${ses}_*; do [[ -e $f ]] || continue; nf=$((nf+1))
    if (( EXEC )); then mkdir -p "$BK/sub-$sub/figures"; mv -n "$f" "$BK/sub-$sub/figures/"; fi; done
  echo "  figures ses-$ses -> backup: $nf files"
  echo "  -- new -> April"
  mv_ "$NEW/sub-$sub/ses-$ses" "$DST/sub-$sub/ses-$ses"
  mv_ "$NEW/sub-${sub}_ses-${ses}_func.html" "$DST/sub-${sub}_ses-${ses}_func.html"
  nf=0; for f in "$NEW"/sub-$sub/figures/sub-${sub}_ses-${ses}_*; do [[ -e $f ]] || continue; nf=$((nf+1))
    if (( EXEC )); then mv -n "$f" "$DST/sub-$sub/figures/"; fi; done
  echo "  figures ses-$ses -> April: $nf files"
  nx=$(ls "$XFM"/sub-$sub/ses-$ses/func/* | wc -l)
  echo "  copy $nx precomputed transform files (+json) into April func/"
  if (( EXEC )); then cp -n "$XFM"/sub-$sub/ses-$ses/func/* "$DST/sub-$sub/ses-$ses/func/"; fi
done
echo "== logs"
for r in "$NEW"/sub-$sub/log/*/; do [[ -d $r ]] && mv_ "${r%/}" "$DST/sub-$sub/log/$(basename "$r")"; done
for f in "$NEW"/logs/*; do [[ -e $f ]] && mv_ "$f" "$DST/logs/25.1.4_fmapfix_2026-11/$(basename "$f")"; done
if (( EXEC )); then echo "DONE (backup in $BK)"; else echo "DRY RUN - add --execute as first argument"; fi
