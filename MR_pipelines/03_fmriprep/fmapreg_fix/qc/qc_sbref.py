import sys,glob,os,numpy as np,nibabel as nib
from concurrent.futures import ThreadPoolExecutor
B="/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS"; A=B+"/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest"
sub="10"
def c(a,b):
    m=(a>np.percentile(a,60))|(b>np.percentile(b,60)); return np.corrcoef(a[m],b[m])[0,1]
for ses in sys.argv[1:]:
    d=f"{B}/sub-{sub}/ses-{ses}/func"; runs=sorted(os.path.basename(f).split("_task-")[1][:-12] for f in glob.glob(d+"/*_bold.nii.gz"))
    def load(r):
        sb=nib.load(f"{d}/sub-{sub}_ses-{ses}_task-{r}_sbref.nii.gz").get_fdata()
        bo=np.asarray(nib.load(f"{d}/sub-{sub}_ses-{ses}_task-{r}_bold.nii.gz").dataobj[...,5:15]).mean(-1)
        rf=nib.load(f"{A}/sub-{sub}/ses-{ses}/func/sub-{sub}_ses-{ses}_task-{r}_space-T1w_boldref.nii.gz").get_fdata()
        return r,sb,bo,rf
    with ThreadPoolExecutor(8) as ex: L=list(ex.map(load,runs))
    S=np.array([[c(a[1],b[2]) for b in L] for a in L])   # sbref_i vs bold_j (raw space)
    R=np.stack([x[3] for x in L]); med=np.median(R,0)
    print(f"### sub-{sub} ses-{ses}: run | corr(sbref,own bold) | best other bold (corr) | fMRIPrep T1w boldref vs median of runs")
    for i,(r,*_) in enumerate(L):
        o=np.argsort(S[i])[::-1]; j=[k for k in o if k!=i][0]
        flag="  <-- sbref matches another run better" if S[i,j]>S[i,i] else ""
        print(f"{r:14s} {S[i,i]:.3f} | {L[j][0]:14s} ({S[i,j]:.3f}) | {c(R[i],med):.3f}{flag}")
