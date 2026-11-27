"""Recompute fMRIPrep's boldref->fieldmap rigid transforms ("fmapreg") outside fMRIPrep.

Why: in the April/November fMRIPrep 25.1.4 runs, the stored
`*_from-boldref_to-autoXXXXX_mode-image_xfm.txt` of sub-10 shift the fieldmap by
7-17 mm, although fieldmap and sbref were acquired minutes apart with the same
slice prescription. Running the very same sdcflows registration (same container,
same images) outside fMRIPrep gives ~1-1.5 mm. These recomputed transforms are
fed back to fMRIPrep as precomputed derivatives (`--derivatives fmapreg=...`),
so fMRIPrep skips its own fmapreg step and uses them.

What it does, per BOLD run (mimics fmriprep/workflows/bold/fit.py, 25.x):
  target_ref / target_mask = niworkflows enhance_and_skullstrip_bold_wf(raw sbref)
  fmap_ref                 = <fp-dir>/.../*fmapid-<id>_desc-epi_fieldmap.nii.gz
  fmap_mask                = sdcflows init_brainextraction_wf(fmap_ref)
  registration             = sdcflows init_coeff2epi_wf (fmap-any_registration.json)
The ANTs transform is converted to the format fMRIPrep stores (center folded
into the translation, FixedParameters 0 0 0) and written to
<out>/sub-XX/ses-YY/func/<run>_from-boldref_to-<fmapid>_mode-image_xfm.txt

The fieldmap id of each run is read from the transform files that a previous
fMRIPrep run (<fp-dir>) wrote, so ids always match that run.

Run INSIDE the fMRIPrep container, e.g.
  singularity exec -B /bcbl fmriprep_25.1.4.sif python compute_fmapreg_xfm.py \
     --fp-dir <fmriprep out> --bids <BIDS> --sub 10 --ses 05 --out <dir> --work <dir>
"""
import argparse
import glob
import json
import os
import re
import subprocess

import nibabel as nib
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument('--fp-dir', required=True, help='fMRIPrep output that holds the pass-1 results')
ap.add_argument('--bids', required=True)
ap.add_argument('--sub', required=True)
ap.add_argument('--ses', required=True)
ap.add_argument('--out', required=True, help='precomputed-derivatives folder to write')
ap.add_argument('--work', required=True)
ap.add_argument('--nprocs', type=int, default=16)
ap.add_argument('--only', default=None, help='regex: process only matching runs (testing)')
a = ap.parse_args()

sub, ses = a.sub, a.ses
fdir = f'{a.fp_dir}/sub-{sub}/ses-{ses}'
olds = sorted(glob.glob(f'{fdir}/func/*_from-boldref_to-auto*_mode-image_xfm.txt'))
if a.only:
    olds = [x for x in olds if re.search(a.only, os.path.basename(x))]
if not olds:
    raise SystemExit(f'No boldref->fieldmap transforms in {fdir}/func')

runs = []  # (prefix, fmapid, sbref, fmap_ref, coeff, old_xfm)
for x in olds:
    prefix = os.path.basename(x).split('_from-boldref')[0]
    fid = re.search(r'_to-(auto\d+)_', x).group(1)
    sbref = f'{a.bids}/sub-{sub}/ses-{ses}/func/{prefix}_sbref.nii.gz'
    ref = glob.glob(f'{fdir}/fmap/*fmapid-{fid}_desc-epi_fieldmap.nii.gz')
    coeff = glob.glob(f'{fdir}/fmap/*fmapid-{fid}_desc-coeff_fieldmap.nii.gz')
    if not (os.path.exists(sbref) and ref and coeff):
        raise SystemExit(f'Missing input for {prefix}: sbref={sbref} ref={ref} coeff={coeff}')
    runs.append((prefix, fid, sbref, ref[0], coeff[0], x))

from nipype.pipeline import engine as pe  # noqa: E402
from niworkflows.func.util import init_enhance_and_skullstrip_bold_wf  # noqa: E402
from sdcflows.workflows.ancillary import init_brainextraction_wf  # noqa: E402
from sdcflows.workflows.apply.registration import init_coeff2epi_wf  # noqa: E402

wf = pe.Workflow(name=f'fmapreg_fix_sub{sub}_ses{ses}', base_dir=a.work)
bx = {}
for fid in sorted({r[1] for r in runs}):
    ref = [r[3] for r in runs if r[1] == fid][0]
    b = init_brainextraction_wf(name=f'bx_{fid}')
    b.inputs.inputnode.in_file = ref
    bx[fid] = b
key = {}
for prefix, fid, sbref, ref, coeff, _ in runs:
    k = re.sub(r'[^a-zA-Z0-9]', '_', prefix)
    key[prefix] = k
    ess = init_enhance_and_skullstrip_bold_wf(omp_nthreads=4, name=f'ess_{k}')
    ess.inputs.inputnode.in_file = sbref
    c2e = init_coeff2epi_wf(omp_nthreads=4, name=f'c2e_{k}')
    c2e.inputs.inputnode.fmap_ref = ref
    c2e.inputs.inputnode.fmap_coeff = [coeff]
    wf.connect([
        (ess, c2e, [('outputnode.bias_corrected_file', 'inputnode.target_ref'),
                    ('outputnode.mask_file', 'inputnode.target_mask')]),
        (bx[fid], c2e, [('outputnode.out_mask', 'inputnode.fmap_mask')]),
    ])
wf.run(plugin='MultiProc', plugin_args={'n_procs': a.nprocs, 'raise_insufficient': False})


def read_itk(path):
    t = open(path).read()
    p = np.array(re.search(r'Parameters: (.*)', t).group(1).split(), float)
    c = np.array(re.search(r'FixedParameters: (.*)', t).group(1).split(), float)
    return p[:9].reshape(3, 3), p[9:12], c


F = np.diag([-1.0, -1.0, 1.0])
grid = np.mgrid[-60:61:15, -60:61:15, -60:61:15].reshape(3, -1)
grid = grid[:, np.linalg.norm(grid, axis=0) <= 60]


def mean_disp(M, t, img):
    """Mean displacement (mm) of points within 60 mm of the image centre."""
    im = nib.load(img)
    c = im.affine[:3, :3] @ (np.array(im.shape[:3]) / 2) + im.affine[:3, 3]
    pts = grid + c[:, None]
    return np.linalg.norm(F @ (M @ (F @ pts) + t[:, None]) - pts, axis=0).mean()


os.makedirs(a.out, exist_ok=True)
dd = f'{a.out}/dataset_description.json'
if not os.path.exists(dd):
    json.dump({'Name': 'Recomputed fMRIPrep boldref->fieldmap transforms (fmapreg fix)',
               'BIDSVersion': '1.9.0', 'DatasetType': 'derivative',
               'GeneratedBy': [{'Name': 'compute_fmapreg_xfm.py'}]}, open(dd, 'w'), indent=2)
odir = f'{a.out}/sub-{sub}/ses-{ses}/func'
os.makedirs(odir, exist_ok=True)

print(f'{"run":36s} {"fmapid":10s} {"old (mm)":>9s} {"new (mm)":>9s}')
for prefix, fid, sbref, ref, coeff, old in runs:
    mat = f'{a.work}/{wf.name}/c2e_{key[prefix]}/coregister/transform0GenericAffine.mat'
    txt = mat.replace('.mat', '.txt')
    subprocess.run(['ConvertTransformFile', '3', mat, txt], check=True)
    M, t, c = read_itk(txt)
    t0 = t + c - M @ c  # fold the centre: y = M x + t0
    out = f'{odir}/{prefix}_from-boldref_to-{fid}_mode-image_xfm.txt'
    with open(out, 'w') as f:
        f.write('#Insight Transform File V1.0\n#Transform 0\nTransform: AffineTransform_float_3_3\n')
        f.write('Parameters: ' + ' '.join(f'{v:.8g}' for v in list(M.ravel()) + list(t0)) + '\n')
        f.write('FixedParameters: 0 0 0\n')
    json.dump({'Sources': [f'bids:raw:sub-{sub}/ses-{ses}/func/{prefix}_bold.nii.gz'],
               'Description': 'recomputed outside fMRIPrep by compute_fmapreg_xfm.py'},
              open(out.replace('.txt', '.json'), 'w'), indent=2)
    Mo, to, co = read_itk(old)
    to = to + co - Mo @ co
    dn, do = mean_disp(M, t0, sbref), mean_disp(Mo, to, sbref)
    flag = '  <-- CHECK: new > 4 mm' if dn > 4 else ''
    print(f'{prefix:36s} {fid:10s} {do:9.1f} {dn:9.1f}{flag}')
print(f'\nwritten to {odir}')
