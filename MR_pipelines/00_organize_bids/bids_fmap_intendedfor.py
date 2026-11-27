#!/usr/bin/env python
"""Write IntendedFor into every fmap/*_epi.json of one session.

Each AP/PA pair points to the sbref and bold of the run it was acquired for,
matched by the fmap acq label and run number:

    fmap acq-TR2iso1d5 run-02  ->  func/*_acq-TR2iso1d5_run-02_{sbref,bold}.nii.gz   (BfLoc)
    fmap acq-stprf     run-02  ->  func/*_task-stprf_run-02_{sbref,bold}.nii.gz      (stPRF)

Field maps without a TR/iso tag (acq-fMRI, pilot02 only) are numbered across the
whole session, not per run, so they cannot be matched here: the script stops.
pilot02 keeps the IntendedFor written by 02_prepare_fmap_intendedfor.py.

Replaces 02_prepare_fmap_intendedfor.py from pilot03 on (that script ignores acq).
Run after NORDIC, when func/ holds the _bold files. Dry run by default.

    python bids_fmap_intendedfor.py --bids <BIDS> --sub pilot04 --ses 01 [--execute]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def targets(func: Path, ses: str, acq: str, run: str) -> list[str]:
    files = sorted(p for p in func.glob(f'*_run-{run}_*.nii.gz')
                   if p.name.endswith(('_bold.nii.gz', '_sbref.nii.gz')))
    if acq == 'stprf':
        keep = [p for p in files if '_task-stprf_' in p.name]
    else:
        keep = [p for p in files if f'_acq-{acq}_' in p.name]
    return [f'ses-{ses}/func/{p.name}' for p in keep]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--bids', required=True, type=Path)
    ap.add_argument('--sub', required=True)
    ap.add_argument('--ses', required=True)
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args()

    d = a.bids / f'sub-{a.sub}' / f'ses-{a.ses}'
    jsons = sorted((d / 'fmap').glob('*_epi.json'))
    if not jsons:
        sys.exit(f'ERROR: no fmap/*_epi.json in {d}')
    bad = 0
    for j in jsons:
        acq = re.search(r'_acq-([^_]+)', j.name).group(1)
        run = re.search(r'_run-(\d+)', j.name).group(1)
        if acq == 'fMRI':
            sys.exit(f'ERROR: {j.name}: acq-fMRI fmaps are numbered per session, not per run '
                     '(pilot02); use 02_prepare_fmap_intendedfor.py')
        tgt = targets(d / 'func', a.ses, acq, run)
        ok = len(tgt) == 2
        bad += not ok
        print(f'{"" if ok else "CHECK "}{j.name}: {", ".join(Path(t).name for t in tgt) or "NOTHING"}')
        if a.execute and tgt:
            js = json.loads(j.read_text())
            js['IntendedFor'] = tgt
            j.write_text(json.dumps(js, indent=2) + '\n')
    print(f'\n{len(jsons)} fmaps, {bad} without exactly one sbref + one bold'
          + ('' if a.execute else '   (DRY RUN; add --execute)'))
    if bad:
        sys.exit(1)


if __name__ == '__main__':
    main()
