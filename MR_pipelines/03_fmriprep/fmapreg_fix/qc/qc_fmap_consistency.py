"""Consistency of boldref->fieldmap transforms using the independent BBR boldref->T1w transforms.
Runs sharing one fieldmap must place that fieldmap at the same position in T1w space:
G_run = T_T1w^-1 o T_fmap  (ITK, LPS) should be identical for all runs of one fmapid.
Prints, per run, the mean distance (60 mm ball around the fieldmap centre) of G_run from the
group mean position."""
import sys, re, glob, numpy as np, nibabel as nib
def itk(p):
    t=open(p).read(); P=np.array(re.search(r'Parameters: (.*)',t).group(1).split(),float)
    c=np.array(re.search(r'FixedParameters: (.*)',t).group(1).split(),float)
    A=np.eye(4); A[:3,:3]=P[:9].reshape(3,3); A[:3,3]=P[9:12]+c-A[:3,:3]@c; return A
fmapdir, t1dir, fmapxfmdir, ses = sys.argv[1:5]
g=np.mgrid[-60:61:15,-60:61:15,-60:61:15].reshape(3,-1); g=g[:,np.linalg.norm(g,axis=0)<=60]
groups={}
for f in sorted(glob.glob(f'{fmapxfmdir}/*_from-boldref_to-auto*_xfm.txt')):
    pre=f.split('/')[-1].split('_from-')[0]; fid=re.search(r'to-(auto\d+)',f).group(1)
    t1=glob.glob(f'{t1dir}/{pre}_from-boldref_to-T1w_mode-image_desc-coreg_xfm.txt')[0]
    groups.setdefault(fid,[]).append((pre,np.linalg.inv(itk(t1))@itk(f)))
for fid,runs in groups.items():
    ref=glob.glob(f'{fmapdir}/*fmapid-{fid}_desc-epi_fieldmap.nii.gz')[0]; im=nib.load(ref)
    c=im.affine[:3,:3]@(np.array(im.shape[:3])/2)+im.affine[:3,3]; c[:2]*=-1   # RAS->LPS
    P=np.vstack([g+c[:,None],np.ones(g.shape[1])])
    Y=np.array([(G@P)[:3] for _,G in runs]); m=Y.mean(0)
    print(f'{ses} {fid} ({len(runs)} runs)')
    for (pre,_),y in zip(runs,Y): print(f'   {pre.split("_",2)[2]:18s} {np.linalg.norm(y-m,axis=0).mean():5.1f} mm')
