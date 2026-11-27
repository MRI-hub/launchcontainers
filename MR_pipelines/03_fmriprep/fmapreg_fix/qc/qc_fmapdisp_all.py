import glob,re,os,numpy as np,nibabel as nib,collections
D='/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest'
F=np.diag([-1,-1,1])
# points on a 60mm-radius ball grid around each sbref's center
g=np.mgrid[-60:61:15,-60:61:15,-60:61:15].reshape(3,-1); g=g[:,np.linalg.norm(g,axis=0)<=60]
res=collections.defaultdict(list)
for xf in sorted(glob.glob(f'{D}/sub-*/ses-*/func/*from-boldref_to-auto*_xfm.txt')):
    p=[float(x) for x in re.search(r'Parameters: (.*)',open(xf).read()).group(1).split()]
    M=np.array(p[:9]).reshape(3,3); t=np.array(p[9:12])
    sub,ses=re.search(r'(sub-\d+)_(ses-\d+)',xf).groups()
    raw=xf.split('_from')[0]+'_desc-hmc_boldref.nii.gz'
    h=nib.load(raw); c=h.affine[:3,:3]@(np.array(h.shape[:3])/2)+h.affine[:3,3]
    pts=g+c[:,None]
    d=np.linalg.norm(F@(M@(F@pts)+t[:,None])-pts,axis=0).mean()
    res[(sub,ses)].append(d)
print('sub ses  nRuns  median  max   (mean displacement of fieldmap by fmapCoreg, mm)')
allm=[]
for k in sorted(res):
    v=np.array(res[k]); allm.append(np.median(v))
    flag=' <==' if np.median(v)>6 else ''
    print(f'{k[0]} {k[1]}  {len(v):3d}  {np.median(v):5.1f}  {v.max():5.1f}{flag}')
allm=np.array(allm); print('sessions:',len(allm),' median>6mm:',(allm>6).sum(),' median>3mm:',(allm>3).sum())
