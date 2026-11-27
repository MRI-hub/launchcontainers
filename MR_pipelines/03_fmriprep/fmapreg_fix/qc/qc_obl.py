import glob,re,os,numpy as np,nibabel as nib,json
D='/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS/derivatives/fmriprep-25.1.4_t2w_fmapsbref_newest'
F=np.diag([-1,-1,1])
g=np.mgrid[-60:61:15,-60:61:15,-60:61:15].reshape(3,-1); g=g[:,np.linalg.norm(g,axis=0)<=60]
def obl(aff):
    R=aff[:3,:3]/np.linalg.norm(aff[:3,:3],axis=0)
    return np.degrees(np.arccos(np.clip(np.abs(R).max(0),0,1))).max()
rows=[]
for xf in sorted(glob.glob(f'{D}/sub-*/ses-*/func/*from-boldref_to-auto*_xfm.txt')):
    p=[float(x) for x in re.search(r'Parameters: (.*)',open(xf).read()).group(1).split()]
    M=np.array(p[:9]).reshape(3,3); t=np.array(p[9:12])
    ref=nib.load(xf.split('_from')[0]+'_desc-hmc_boldref.nii.gz'); c=ref.affine[:3,:3]@(np.array(ref.shape[:3])/2)+ref.affine[:3,3]
    pts=g+c[:,None]; d=np.linalg.norm(F@(M@(F@pts)+t[:,None])-pts,axis=0).mean()
    fid=re.search(r'to-(auto\d+)',xf).group(1); sub,ses=re.search(r'(sub-\d+)/(ses-\d+)',xf).groups()
    fm=glob.glob(f'{D}/{sub}/{ses}/fmap/*fmapid-{fid}_desc-epi_fieldmap.nii.gz')[0]
    rows.append((sub,ses,d,obl(nib.load(fm).affine),obl(ref.affine)))
d=np.array([r[2] for r in rows]); o=np.array([r[3] for r in rows]); ob=np.array([r[4] for r in rows])
print('runs',len(rows),' corr(displacement, fmap obliquity)=%.2f  corr(disp, bold obliquity)=%.2f'%(np.corrcoef(d,o)[0,1],np.corrcoef(d,ob)[0,1]))
for lo,hi in [(0,2),(2,4),(4,6),(6,9),(9,30)]:
    s=(o>=lo)&(o<hi); 
    if s.any(): print(f'fmap obliquity {lo}-{hi} deg: n={s.sum():4d} median disp={np.median(d[s]):5.1f} mm')
import collections
bys=collections.defaultdict(list)
for r in rows: bys[(r[0],r[1])].append(r)
print('\nsub-10 per session: median disp, fmap obliquity range')
for k in sorted(bys):
    if k[0]=='sub-10':
        v=bys[k]; print(k[1], f'{np.median([x[2] for x in v]):5.1f} mm   obl {min(x[3] for x in v):.1f}-{max(x[3] for x in v):.1f} deg')
