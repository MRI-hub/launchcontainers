import nibabel as nib, numpy as np, json, sys, glob, os
B='/bcbl/home/public/Gari/VOTCLOC/main_exp/BIDS'
sub='10'
for ses in sys.argv[1:]:
    print('== ses',ses)
    fm=f'{B}/sub-{sub}/ses-{ses}/fmap'
    for ap in sorted(glob.glob(f'{fm}/*dir-AP*_epi.nii.gz')):
        pa=ap.replace('dir-AP','dir-PA')
        a=nib.load(ap); p=nib.load(pa)
        A=a.get_fdata(); P=p.get_fdata()
        if A.ndim==4: A=A.mean(-1)
        if P.ndim==4: P=P.mean(-1)
        inten=json.load(open(ap.replace('.nii.gz','.json'))).get('IntendedFor',[])
        for t in inten[:1]+inten[-1:]:
            sb=f'{B}/sub-{sub}/'+t.split('bids::sub-%s/'%sub)[-1] if 'bids::' in t else f'{B}/sub-{sub}/'+t
            sb=sb.replace('_bold.nii.gz','_sbref.nii.gz')
            if not os.path.exists(sb): print('  missing',sb); continue
            s=nib.load(sb); S=s.get_fdata()
            if S.ndim==4: S=S[...,0]
            same=np.allclose(s.affine,a.affine,atol=1e-3)
            m=S>np.percentile(S,60)
            ca=np.corrcoef(S[m],A[m])[0,1]; cp=np.corrcoef(S[m],P[m])[0,1]
            # PE-axis center of mass shift
            def com(X): w=X*m; return (w.sum((0,2))*np.arange(X.shape[1])).sum()/w.sum()
            print(f'  {os.path.basename(ap)[:40]:40s} -> {os.path.basename(sb)[13:40]:28s} sameAff={same} r(AP)={ca:.3f} r(PA)={cp:.3f} comY sb={com(S):.2f} AP={com(A):.2f} PA={com(P):.2f}')
