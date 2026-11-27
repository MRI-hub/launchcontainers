import glob,numpy as np,nibabel as nib
from concurrent.futures import ThreadPoolExecutor
A="/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest"
def med(ses):
    fs=sorted(glob.glob(f"{A}/sub-10/ses-{ses}/func/*space-T1w_boldref.nii.gz"))
    im=nib.load(fs[0]); return ses,im.shape,np.median(np.stack([nib.load(f).get_fdata() for f in fs]),0)
with ThreadPoolExecutor(10) as ex: M=list(ex.map(med,[f"{i:02d}" for i in range(1,11)]))
print("shapes:",{s:sh for s,sh,_ in M})
def c(a,b):
    m=(a>np.percentile(a,60))|(b>np.percentile(b,60)); return np.corrcoef(a[m],b[m])[0,1]
X=np.array([[c(a[2],b[2]) for b in M] for a in M])
print("      "+" ".join(s for s,_,_ in M))
for i,(s,_,_) in enumerate(M): print(s,"  "," ".join(f"{v:.2f}" for v in X[i]), "| mean vs others %.3f"%np.mean(np.delete(X[i],i)))
