#!/usr/bin/env bash
# sub-10 ses-04: add the part-2 spin-echo fieldmap pair that the April conversion
# missed, as BIDS fmap run-3, and point fLoc runs 06-10 (scanned in part 2, after
# the subject re-entered the scanner) to it instead of the part-1 run-2 fieldmap.
#
#   DICOM: /bcbl/data/MRI/VOTCLOC_22324/DATA/images/sub-10_ses-04part2/
#          fmap_AP_SE_iso1.5_5  -> sub-10_ses-04_acq-fMRI_dir-AP_run-3_epi
#          fmap_PA_SE_iso1.5_6  -> sub-10_ses-04_acq-fMRI_dir-PA_run-3_epi
#   IntendedFor: fLoc run-06..10 (bold + sbref) moved from run-2 (AP+PA) to run-3 (AP+PA)
#
# Backups of the two run-2 JSONs go to $BK before they are edited. Nothing is deleted.
# Usage:  bash 00_add_ses04_part2_fmap.sh            # dry run: convert to staging + show plan
#         bash 00_add_ses04_part2_fmap.sh --execute  # copy into BIDS and edit JSONs
set -euo pipefail
umask 0002

M=/bcbl/home/public/Gari/VOTCLOC/main_exp
FM=$M/BIDS/sub-10/ses-04/fmap
DCM=/bcbl/data/MRI/VOTCLOC_22324/DATA/images/sub-10_ses-04part2
SIF=/bcbl/home/public/Gari/containers/heudiconv_1.3.4.sif
STAGE=$M/code/fmapreg_fix_2026-11/staging_sub-10_ses-04_part2_fmap
BK=$M/code/fmapreg_fix_2026-11/backup_bids_json_sub-10_ses-04
EXEC=0; [[ "${1:-}" == "--execute" ]] && EXEC=1

for f in "$FM/sub-10_ses-04_acq-fMRI_dir-AP_run-3_epi.nii.gz" "$FM/sub-10_ses-04_acq-fMRI_dir-PA_run-3_epi.nii.gz"; do
  [[ -e $f ]] && { echo "Already exists: $f  -> nothing to do"; exit 1; }
done

# 1) convert the two series into staging (safe, outside BIDS)
mkdir -p "$STAGE"
if [[ ! -e $STAGE/AP.nii.gz ]]; then
  singularity exec -B /bcbl "$SIF" dcm2niix -z y -b y -f AP -o "$STAGE" "$DCM/fmap_AP_SE_iso1.5_5" >/dev/null
  singularity exec -B /bcbl "$SIF" dcm2niix -z y -b y -f PA -o "$STAGE" "$DCM/fmap_PA_SE_iso1.5_6" >/dev/null
fi

# 2) check + (optionally) install
python3 - "$STAGE" "$FM" "$BK" "$EXEC" <<'EOF'
import json, sys, os, shutil, gzip, struct
stage, fm, bk, ex = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == '1'
func = os.path.join(os.path.dirname(fm), 'func')
ref = json.load(open(f'{func}/sub-10_ses-04_task-fLoc_run-06_bold.json'))
moved = [f'ses-04/func/sub-10_ses-04_task-fLoc_run-{r:02d}_{s}.nii.gz'
         for r in range(6, 11) for s in ('sbref', 'bold')]
ok = True
for d, pe in (('AP', 'j-'), ('PA', 'j')):
    j = json.load(open(f'{stage}/{d}.json'))
    with gzip.open(f'{stage}/{d}.nii.gz') as g:
        dims = struct.unpack('<8h', g.read(56)[40:56])[1:4]
    same_ori = all(abs(a - b) < 1e-3 for a, b in zip(j['ImageOrientationPatientDICOM'], ref['ImageOrientationPatientDICOM']))
    print(f"{d}: series {j['SeriesNumber']} {j['SeriesDescription']} time {j['AcquisitionTime']} dims {dims} "
          f"PE {j.get('PhaseEncodingDirection')} TRT {j.get('TotalReadoutTime')} same slab as fLoc-06: {same_ori}")
    if j.get('PhaseEncodingDirection') != pe or tuple(dims) != (92, 92, 80) or not same_ori:
        ok = False
print(f"fLoc-06 bold starts {ref['AcquisitionTime']} (fieldmap must be earlier)")
if not ok:
    sys.exit('CHECK FAILED - not installing')
for d in ('AP', 'PA'):
    old = f'{fm}/sub-10_ses-04_acq-fMRI_dir-{d}_run-2_epi.json'
    jo = json.load(open(old))
    keep = [x for x in jo['IntendedFor'] if x not in moved]
    print(f'{d} run-2 IntendedFor: {len(jo["IntendedFor"])} -> {len(keep)} entries;  run-3 gets {len(moved)}')
    if ex:
        os.makedirs(bk, exist_ok=True)
        shutil.copy2(old, bk)
        jo['IntendedFor'] = keep
        json.dump(jo, open(old, 'w'), indent=2)
        new = json.load(open(f'{stage}/{d}.json'))
        new['IntendedFor'] = moved
        base = f'{fm}/sub-10_ses-04_acq-fMRI_dir-{d}_run-3_epi'
        shutil.copy2(f'{stage}/{d}.nii.gz', base + '.nii.gz')
        json.dump(new, open(base + '.json', 'w'), indent=2)
        print('  installed', base + '.{nii.gz,json}')
print('DONE' if ex else 'DRY RUN OK - add --execute to install')
EOF
