# Mimic fMRIPrep 25 bold_fit: target = enhance_and_skullstrip(raw sbref); fmap side = epi ref + sdcflows brain mask
import sys,shutil,glob,subprocess
from nipype.pipeline import engine as pe
from niworkflows.func.util import init_enhance_and_skullstrip_bold_wf
from sdcflows.workflows.apply.registration import init_coeff2epi_wf
sbref,fref,fmask,coeff,wd,out=sys.argv[1:7]
wf=pe.Workflow(name='faithful',base_dir=wd)
ess=init_enhance_and_skullstrip_bold_wf(omp_nthreads=8); ess.inputs.inputnode.in_file=sbref
c2e=init_coeff2epi_wf(omp_nthreads=8)
c2e.inputs.inputnode.fmap_ref=fref; c2e.inputs.inputnode.fmap_mask=fmask; c2e.inputs.inputnode.fmap_coeff=[coeff]
wf.connect([(ess,c2e,[('outputnode.bias_corrected_file','inputnode.target_ref'),('outputnode.mask_file','inputnode.target_mask')])])
r=wf.run()
for n in r.nodes():
    if n.name=='coregister':
        m=n.result.outputs.forward_transforms[0]
        subprocess.run(['ConvertTransformFile','3',m,out]); print('written',out)
    if n.name=='outputnode' and 'enhance' in n.fullname:
        o=n.result.outputs; shutil.copy(o.mask_file,out.replace('.txt','_sbrefmask.nii.gz')); shutil.copy(o.bias_corrected_file,out.replace('.txt','_sbrefN4.nii.gz'))
