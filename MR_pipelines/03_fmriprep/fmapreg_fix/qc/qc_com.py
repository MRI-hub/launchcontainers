import nibabel as nib, numpy as np, glob, re, os, sys
D='/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest'
F=np.diag([-1,-1,1])
def com(f):
    im=nib.load(f); d=np.clip(np.asanyarray(im.dataobj).astype(float),0,None)
    if d.ndim==4: d=d.mean(-1)
    ijk=np.indices(d.shape).reshape(3,-1); w=d.ravel()
    c=(ijk*w).sum(1)/w.sum(); return F@(im.affine[:3,:3]@c+im.affine[:3,3])  # LPS
for sub,ses in [a.split(',') for a in sys.argv[1:]]:
    for xf in sorted(glob.glob(f'{D}/sub-{sub}/ses-{ses}/func/*from-boldref_to-auto*_xfm.txt'))[:6]:
        p=[float(x) for x in re.search(r'Parameters: (.*)',open(xf).read()).group(1).split()]
        t=np.array(p[9:12]); fid=re.search(r'to-(auto\d+)',xf).group(1)
        ref=glob.glob(f'{D}/sub-{sub}/ses-{ses}/fmap/*{fid}_desc-epi_fieldmap.nii.gz')[0]
        bref=xf.split('_from')[0]+'_desc-hmc_boldref.nii.gz'
        d=com(bref)-com(ref)
        run=os.path.basename(xf).split('task-')[1].split('_from')[0]
        print(f'sub-{sub} ses-{ses} {run:13s} xfm t={np.round(t,1)}  COM(bold)-COM(fmapref)={np.round(d,1)}  |t|={np.linalg.norm(t):4.1f} |dCOM|={np.linalg.norm(d):4.1f}')
