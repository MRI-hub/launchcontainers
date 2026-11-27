import nibabel as nib, numpy as np, glob, re, os, json, sys
from scipy.ndimage import map_coordinates
from concurrent.futures import ThreadPoolExecutor
D='/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest/sub-10'
B='/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/sub-10'
F=np.diag([-1,-1,1])
def rd(f):
    p=[float(x) for x in re.search(r'Parameters: (.*)',open(f).read()).group(1).split()]
    return np.array(p[:9]).reshape(3,3),np.array(p[9:12])
def job(xf):
    ses=re.search(r'ses-(\d+)',xf).group(1); run=os.path.basename(xf).split('_from')[0]
    fid=re.search(r'to-(auto\d+)',xf).group(1)
    epi=glob.glob(f'{D}/ses-{ses}/fmap/*fmapid-{fid}_desc-preproc_fieldmap.json')[0]
    fmrun=re.search(r'run-(\d+)_fmapid',epi).group(1)
    ap=f'{B}/ses-{ses}/fmap/sub-10_ses-{ses}_acq-fMRI_dir-AP_run-{fmrun}_epi.nii.gz'
    sb=f'{B}/ses-{ses}/func/{run}_sbref.nii.gz'
    s=nib.load(sb); S=s.get_fdata(); a=nib.load(ap); Aimg=a.get_fdata()
    M,t=rd(xf)
    ijk=np.indices(S.shape).reshape(3,-1); ras=s.affine[:3,:3]@ijk+s.affine[:3,3:4]
    m=(S>np.percentile(S,60)).ravel()
    out={}
    for name,(MM,tt) in {'identity':(np.eye(3),np.zeros(3)),'fmriprep':(M,t),'inverse':(np.linalg.inv(M),-np.linalg.inv(M)@t)}.items():
        lps=F@ras; y=MM@lps+tt[:,None]; yr=F@y
        vox=np.linalg.inv(a.affine)[:3,:3]@yr+np.linalg.inv(a.affine)[:3,3:4]
        R=map_coordinates(Aimg,vox,order=1)
        out[name]=np.corrcoef(S.ravel()[m],R[m])[0,1]
    disp=np.linalg.norm((F@(M@(F@ras[:,m])+t[:,None]))-ras[:,m],axis=0).mean()
    return f"ses-{ses} {run.split('task-')[1]:13s} fmap run-{fmrun}  meanDisp={disp:5.1f}mm  r(identity)={out['identity']:.3f}  r(fmriprep xfm)={out['fmriprep']:.3f}  r(inverse)={out['inverse']:.3f}"
xfs=[]
for ses in sys.argv[1:]: xfs+=sorted(glob.glob(f'{D}/ses-{ses}/func/*from-boldref_to-auto*_xfm.txt'))
with ThreadPoolExecutor(8) as ex:
    for r in ex.map(job,xfs): print(r,flush=True)
