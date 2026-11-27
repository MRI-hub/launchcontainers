#!/bin/bash
# Re-run fMRIPrep's fieldmap->sbref registration for sub-10 and sub-01 ses-05 fLoc run-01
# with the container given as $1 (default: 25.1.4 on lmc02). Writes only into this folder.
SIF=${1:-/export/home/siwang/containers/fmriprep_25.1.4.sif}
T=/bcbl/home/home_n-z/siwang/fmapreg_debug
D=/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest
B=/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS
tag=$(basename $SIF .sif)
run(){ sub=$1; fid=$2
  F=$(ls $D/sub-$sub/ses-05/fmap/*fmapid-${fid}_desc-epi_fieldmap.nii.gz); C=$(ls $D/sub-$sub/ses-05/fmap/*fmapid-${fid}_desc-coeff_fieldmap.nii.gz)
  singularity exec -B /bcbl $SIF python $T/faithful.py $B/sub-$sub/ses-05/func/sub-${sub}_ses-05_task-fLoc_run-01_sbref.nii.gz \
     $F $T/sub-${sub}_ses-05_sdcmask.nii.gz $C $T/wd_${tag}_$sub $T/${tag}_$sub.txt > $T/${tag}_$sub.log 2>&1; }
run 10 auto00000 & run 01 auto00010 & wait
for s in 10 01; do echo "== sub-$s  ($tag)"; grep -E 'Parameters' $T/${tag}_$s.txt; done
echo "== stored by the real fMRIPrep run:"
grep Parameters: $D/sub-10/ses-05/func/sub-10_ses-05_task-fLoc_run-01_from-boldref_to-auto00000_mode-image_xfm.txt
grep Parameters: $D/sub-01/ses-05/func/sub-01_ses-05_task-fLoc_run-01_from-boldref_to-auto00010_mode-image_xfm.txt
singularity exec $SIF python -c "import sdcflows,niworkflows,fmriprep;print('versions sdcflows',sdcflows.__version__,'niworkflows',niworkflows.__version__)"
singularity exec $SIF antsRegistration --version | head -1
singularity exec $SIF python -c "import fmriprep.workflows.bold.fit as f,inspect;print('precomputed fmapreg supported:', 'boldref2fmap_xform' in inspect.getsource(f))"
