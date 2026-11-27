#!/usr/bin/env bash
# Build a per-file symlink view of a DICOM session folder, keeping only the
# files of one acquisition date. Use it when the lab uploaded two studies into
# one session folder (same series folder names, files side by side).
#
# Nothing in the source is moved or deleted. The destination is a real
# directory tree: <dest>/<series>/<file>.dcm -> <src>/<series>/<file>.dcm
# Series without any KEEP_DATE file are skipped (no empty folders).
#
# The date is read from the file-name UID: ...167004.<YYYYMMDD>....dcm
#
# Usage:
#   bash link_keepdate_dcm.sh <src_session_dir> <dest_session_dir> <keep_date>
# e.g.
#   bash link_keepdate_dcm.sh \
#     /bcbl/home/public/Gari/VOTCLOC/main_exp/dicom_manual/sub-05_ses-08 \
#     /bcbl/home/public/Gari/VOTCLOC/main_exp/dicom/sub-05/ses-08 \
#     20250820
set -euo pipefail

[[ $# -eq 3 ]] || { sed -n '2,18p' "$0"; exit 1; }
SRC="${1%/}"; DEST="${2%/}"; KEEP_DATE="$3"

[[ -d "$SRC" ]] || { echo "Source missing: $SRC"; exit 1; }
[[ "$SRC" == /* && "$DEST" == /* ]] || { echo "Use absolute paths."; exit 1; }
if [[ -e "$DEST" || -L "$DEST" ]]; then
  echo "Destination already exists: $DEST — refusing to touch it."; exit 1
fi

mkdir -p "$DEST"
n_series=0; n_files=0
for d in "$SRC"/*/; do
  s=$(basename "$d")
  mapfile -t files < <(find "$d" -maxdepth 1 -type f -name "*.167004.${KEEP_DATE}*.dcm" | sort)
  (( ${#files[@]} )) || continue
  mkdir "$DEST/$s"
  for f in "${files[@]}"; do
    ln -s "$f" "$DEST/$s/$(basename "$f")"
  done
  n_series=$((n_series + 1)); n_files=$((n_files + ${#files[@]}))
done

echo "$DEST: $n_series series, $n_files links (keep=$KEEP_DATE, src=$SRC)"
