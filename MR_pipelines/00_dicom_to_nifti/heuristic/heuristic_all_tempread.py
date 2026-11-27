# """
# MIT License
# Copyright (c) 2024-2025 Yongning Lei
# """
"""
heudiconv heuristic for TEMPREAD (BfLoc pilot).

Protocol per functional run (in scan order):
    fmap_AP (1 vol), fmap_PA (1 vol), SBRef, SBRef_Pha, BOLD, BOLD_Pha

Tasks (identified by protocol name, validated by number of volumes):
    BfLoc_..._8cat_runXX       -> task-BfLoc8cat     (339 vols)
    BfLoc_..._6cat_runXX_8s    -> task-BfLoc6cat8s   (211 vols)
    BfLoc_..._6cat_runXX       -> task-BfLoc6cat     (160 vols at TR2, 319 at TR1)

Acquisition (from the protocol name; added as acq-<label> to func and fmap):
    BfLoc_TR2_1.5iso_* / fmap_*_iso1.5_TR2_*   -> acq-TR2iso1d5   (92x92x80)
    BfLoc_TR1_2iso_*   / fmap_*_iso2_TR1_*     -> acq-TR1iso2     (106x106x60)
    no TR/iso tag                              -> no acq (func), acq-fMRI (fmap)
    NOTE: pilot02 was converted before acq labels existed, so its files have
    no acq- entity. Reconverting pilot02 with this file would rename them.

stPRF (added 2026-11-26, pilot04; TR 1 s, 2 mm, 106x106x60, 221 vols):
    stPRF_runXX                                -> task-stprf (no acq; one sequence)
    fmap_{AP,PA}_SE_iso2_runXX before stPRF    -> fmap acq-stprf

Other (added 2026-11-26):
    t2w_space_sag_p2_1iso_MGH                  -> anat/_run-XX_T2w
    dMRI_dir104_AP (105 vols), dMRI_b06_PA (6) -> dwi/_acq-dmri_dir-{AP,PA}_run-XX_{magnitude,phase}
                                                  (input for NORDIC dwi; SBRefs not converted)

Not converted: SWI, scouts.

Rules:
    * BOLD runs with fewer volumes than expected (aborted runs) are dropped.
    * An SBRef is kept only if the BOLD magnitude 2 series later is kept.
    * An fmap AP/PA pair is kept only if the SBRef 2 series later is kept
      (fmaps acquired before an aborted run are dropped). The fmap acq label
      is the acq of that run (BfLoc), or `stprf` for stPRF runs.
    * Runs are numbered by acquisition order within each task+acq ({item}),
      NOT by the runXX label typed at the scanner.
"""
from __future__ import annotations

import re

# expected number of volumes for a complete run, per (task, acq)
EXPECTED_VOLS = {
    ('BfLoc8cat', None): 339,
    ('BfLoc6cat8s', None): 211,
    ('BfLoc6cat', None): 160,
    ('BfLoc8cat', 'TR2iso1d5'): 339,
    ('BfLoc6cat8s', 'TR2iso1d5'): 211,
    ('BfLoc6cat', 'TR2iso1d5'): 160,
    ('BfLoc6cat', 'TR1iso2'): 319,
    ('stprf', None): 221,
}

# DWI: number of volumes per phase-encoding direction
DWI_VOLS = {'AP': 105, 'PA': 6}

# accepted EPI grids (dim1, dim3)
EPI_GRIDS = {(92, 80), (106, 60)}


def create_key(template, outtype=('nii.gz',), annotation_classes=None):
    if template is None or not template:
        raise ValueError('Template must be a valid format string')
    return template, outtype, annotation_classes


def _series_num(s):
    """'12-BfLoc_TR2...' -> 12"""
    return int(str(s.series_id).split('-')[0])


def _task_of(protocol_name):
    """Map a BfLoc or stPRF protocol name to a BIDS task label, or None."""
    if 'stprf' in protocol_name.lower():
        return 'stprf'
    if 'BfLoc' not in protocol_name and 'bfloc' not in protocol_name.lower():
        return None
    if '8cat' in protocol_name:
        return 'BfLoc8cat'
    if '6cat' in protocol_name:
        if re.search(r'_8s($|_)', protocol_name):
            return 'BfLoc6cat8s'
        return 'BfLoc6cat'
    return None


def _acq_of(protocol_name):
    """Acquisition label from the TR/resolution tag in func or fmap names.
    stPRF has a single sequence, so it never gets an acq label."""
    if _task_of(protocol_name) == 'stprf':
        return None
    if 'TR2_1.5iso' in protocol_name or 'iso1.5_TR2' in protocol_name:
        return 'TR2iso1d5'
    if 'TR1_2iso' in protocol_name or 'iso2_TR1' in protocol_name:
        return 'TR1iso2'
    return None


def _on_epi_grid(s):
    return (s.dim1, s.dim3) in EPI_GRIDS


def _func_keys(task, acq):
    ent = 'task-' + task + (f'_acq-{acq}' if acq else '')
    base = 'sub-{subject}/{session}/func/sub-{subject}_{session}_' + ent + '_run-{item:02d}'
    return {
        'sbref': create_key(base + '_sbref'),
        'mag': create_key(base + '_magnitude'),
        'pha': create_key(base + '_phase'),
    }


def _fmap_label(task, acq):
    """fmap acq label for the run the fmap belongs to."""
    if task == 'stprf':
        return 'stprf'
    return acq or 'fMRI'


def _fmap_keys(lab):
    base = 'sub-{subject}/{session}/fmap/sub-{subject}_{session}_acq-' + lab
    return {
        'AP': create_key(base + '_dir-AP_run-{item:02d}_epi'),
        'PA': create_key(base + '_dir-PA_run-{item:02d}_epi'),
    }


def infotodict(seqinfo):
    # anat: MP2RAGE
    t1_i1 = create_key('sub-{subject}/{session}/anat/sub-{subject}_{session}_run-{item:02d}_T1_inv1')
    t1_i2 = create_key('sub-{subject}/{session}/anat/sub-{subject}_{session}_run-{item:02d}_T1_inv2')
    t1_un = create_key('sub-{subject}/{session}/anat/sub-{subject}_{session}_run-{item:02d}_T1_uni')

    t2w = create_key('sub-{subject}/{session}/anat/sub-{subject}_{session}_run-{item:02d}_T2w')
    dwi_base = 'sub-{subject}/{session}/dwi/sub-{subject}_{session}_acq-dmri_dir-'
    dwi = {(d, part): create_key(dwi_base + d + '_run-{item:02d}_' + part)
           for d in DWI_VOLS for part in ('magnitude', 'phase')}

    func = {ta: _func_keys(*ta) for ta in EXPECTED_VOLS}
    fmap = {lab: _fmap_keys(lab) for lab in {_fmap_label(t, a) for t, a in EXPECTED_VOLS}}

    info = {t1_i1: [], t1_i2: [], t1_un: [], t2w: []}
    for k in dwi.values():
        info[k] = []
    for keys in list(func.values()) + list(fmap.values()):
        for k in keys.values():
            info[k] = []

    by_num = {_series_num(s): s for s in seqinfo}

    def expected(s):
        """Expected volumes for this series' task+acq, or None if unknown."""
        task = _task_of(s.protocol_name)
        if task is None:
            return None
        return EXPECTED_VOLS.get((task, _acq_of(s.protocol_name)))

    def is_full_bold(s):
        n_exp = expected(s)
        return (
            n_exp is not None
            and _on_epi_grid(s)
            and s.series_files >= n_exp
            and 'SBRef' not in s.series_description
            and 'Pha' not in s.series_description
        )

    def is_kept_sbref(s):
        if s is None or s.series_files != 1:
            return False
        if 'SBRef' not in s.series_description or 'Pha' in s.series_description:
            return False
        bold = by_num.get(_series_num(s) + 2)
        return bold is not None and is_full_bold(bold) and bold.protocol_name == s.protocol_name

    for s in sorted(seqinfo, key=_series_num):
        n = _series_num(s)
        desc = s.series_description
        prot = s.protocol_name

        # ---- anat
        if (s.dim1 == 256) and (s.dim2 == 240) and (s.dim3 == 176) and ('mp2rage' in prot):
            if '_INV1' in desc:
                info[t1_i1].append(s.series_id)
            elif '_INV2' in desc:
                info[t1_i2].append(s.series_id)
            elif '_UNI' in desc:
                info[t1_un].append(s.series_id)
            continue

        # ---- anat: T2w
        if (s.dim1, s.dim2, s.dim3) == (256, 232, 176) and 't2w' in prot.lower():
            info[t2w].append(s.series_id)
            continue

        # ---- dwi: magnitude and phase (no SBRef)
        if 'dMRI' in prot and 'SBRef' not in desc:
            d = 'AP' if '_AP' in prot else 'PA' if '_PA' in prot else None
            if d and s.series_files == DWI_VOLS[d]:
                info[dwi[(d, 'phase' if 'Pha' in desc else 'magnitude')]].append(s.series_id)
            continue

        # ---- fmap: AP at n, PA at n+1, SBRef at n+2
        if 'fmap' in prot and _on_epi_grid(s) and s.series_files == 1:
            if '_AP_' in prot:
                d, sb = 'AP', by_num.get(n + 2)
            elif '_PA_' in prot:
                d, sb = 'PA', by_num.get(n + 1)
            else:
                continue
            if not is_kept_sbref(sb):
                continue
            task, acq = _task_of(sb.protocol_name), _acq_of(sb.protocol_name)
            # BfLoc: the fmap name must carry the same TR/iso tag as the run
            if task != 'stprf' and _acq_of(prot) != acq:
                continue
            lab = _fmap_label(task, acq)
            if lab in fmap:
                info[fmap[lab][d]].append(s.series_id)
            continue

        # ---- func
        task = _task_of(prot)
        n_exp = expected(s)
        if task is None or n_exp is None or not _on_epi_grid(s):
            continue
        keys = func[(task, _acq_of(prot))]
        if is_kept_sbref(s):
            info[keys['sbref']].append(s.series_id)
        elif is_full_bold(s):
            info[keys['mag']].append(s.series_id)
        elif 'Pha' in desc and 'SBRef' not in desc and s.series_files >= n_exp:
            info[keys['pha']].append(s.series_id)

    return info
