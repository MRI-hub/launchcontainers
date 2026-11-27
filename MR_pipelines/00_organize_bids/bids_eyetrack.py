#!/usr/bin/env python
"""Convert the EyeLink .edf of every BOLD run to BIDS eye-tracking files.

Input : sourcedata/sub-<sub>/ses-<ses>/beh/task-<task>[_acq-<acq>]/*_<N>_<date> <time>.edf
        (run N of that log folder = BIDS run-0N, as for the events)
Output: sub-<sub>/ses-<ses>/func/<bold base>_recording-eye1_physio.{tsv.gz,json}
                                 <bold base>_recording-eye1_physioevents.{tsv.gz,json}
                                 <bold base>_events.json   (StimulusPresentation; merges
                                 with the top-level task-*_events.json by BIDS inheritance)
(BIDS >= 1.10 eye-tracking.) Conversion is done by eye2bids (bids-standard), which
calls SR Research's edf2asc.

Timing: eye2bids writes StartTime as an EyeLink clock value. With --sync_msg the
StartTime is rewritten relative to the first saved BOLD volume:
    StartTime = (START - <first MSG matching sync_msg>) / 1000 + onset_offset
where the message marks the stimulus start (the same zero as the logged onsets).
Run once with --list_msgs to see which messages the .edf contains.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml


def bids_ent(row: dict) -> tuple[str, str]:
    acq = row['acq'].strip()
    acq_ent = '' if acq in ('', 'n/a') else f'_acq-{acq}'
    return f"task-{row['task']}{acq_ent}", acq_ent


def asc_lines(edf: Path, outdir: Path) -> list[str]:
    out = outdir / (edf.stem + '_msgs')
    subprocess.run(['edf2asc', '-y', '-e', str(edf), '-o', str(out)], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    f = out.with_suffix('.asc') if out.with_suffix('.asc').exists() else Path(str(out) + '.asc')
    return f.read_text(errors='replace').splitlines() if f.exists() else []


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--bids', required=True, type=Path)
    ap.add_argument('--sub', required=True)
    ap.add_argument('--ses', required=True)
    ap.add_argument('--logmap', required=True, type=Path)
    ap.add_argument('--metadata', required=True, type=Path, help='eye-tracking metadata yml (eye2bids format)')
    ap.add_argument('--edf2asc_dir', type=Path, default=Path('/bcbl/home/public/tempread/tools/eyelink'),
                    help='folder with bin/edf2asc and lib/libedfapi.so')
    ap.add_argument('--sync_msg', help='regex of the EyeLink MSG that marks stimulus start')
    ap.add_argument('--list_msgs', action='store_true', help='only print the MSG lines of the first .edf')
    ap.add_argument('--overwrite', action='store_true')
    a = ap.parse_args()

    os.environ['PATH'] = f"{a.edf2asc_dir / 'bin'}:{os.environ['PATH']}"
    os.environ['LD_LIBRARY_PATH'] = f"{a.edf2asc_dir / 'lib'}:{os.environ.get('LD_LIBRARY_PATH', '')}"
    if shutil.which('edf2asc') is None:
        sys.exit(f'ERROR: edf2asc not found (looked in {a.edf2asc_dir}/bin and PATH)')
    from eye2bids.edf2bids import edf2bids

    with a.logmap.open() as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    sesdir = a.bids / f'sub-{a.sub}' / f'ses-{a.ses}'
    srcdir = a.bids / 'sourcedata' / f'sub-{a.sub}' / f'ses-{a.ses}' / 'beh'
    meta = yaml.safe_load(a.metadata.read_text())

    for row in rows:
        folder, acq_ent = bids_ent(row)
        edfs = sorted((srcdir / folder).glob('*.edf'))
        print(f'== {folder}: {len(edfs)} .edf')
        for edf in edfs:
            m = re.search(r'_(\d+)_\d{2}-\w{3}-\d{4} [\d:]+\.edf$', edf.name)
            if not m:
                print(f'  skip {edf.name}: run number not in the name')
                continue
            run = int(m.group(1))
            base = f"sub-{a.sub}_ses-{a.ses}_task-{row['task']}{acq_ent}_run-{run:02d}"
            if not (sesdir / 'func' / f'{base}_bold.nii.gz').exists():
                print(f'  skip {edf.name}: no BOLD {base}')
                continue
            with tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                if a.list_msgs:
                    msgs = [line for line in asc_lines(edf, tmp) if line.startswith(('MSG', 'START', 'END'))]
                    print('\n'.join(msgs[:80]) + f'\n... ({len(msgs)} lines)')
                    return
                dst = sesdir / 'func' / f'{base}_recording-eye1_physio.tsv.gz'
                if dst.exists() and not a.overwrite:
                    print(f'  exists {dst.name} (use --overwrite)')
                    continue
                tin = tmp / f'{base}.edf'
                shutil.copy2(edf, tin)
                md = dict(meta, TaskName=row['task'])
                (tmp / 'metadata.yml').write_text(yaml.safe_dump(md))
                out = tmp / 'out'
                edf2bids(input_file=tin, metadata_file=tmp / 'metadata.yml', output_dir=out)

                if a.sync_msg:
                    lines = asc_lines(tin, tmp)
                    start = next(int(line.split()[1]) for line in lines if line.startswith('START'))
                    msg = next((int(line.split()[1]) for line in lines
                                if line.startswith('MSG') and re.search(a.sync_msg, line)), None)
                    if msg is None:
                        print(f'  WARNING {base}: no MSG matching {a.sync_msg!r}; StartTime left as EyeLink clock')
                    else:
                        for j in out.glob('*_physio.json'):
                            js = json.loads(j.read_text())
                            js['StartTime'] = (start - msg) / 1000 + float(row['onset_offset'])
                            js.pop('StopTime', None)
                            j.write_text(json.dumps(js, indent=2))
                else:
                    print(f'  NOTE {base}: StartTime is EyeLink clock (no --sync_msg)')

                n = 0
                for f in out.iterdir():
                    if f.name.startswith(base):
                        shutil.copy2(f, sesdir / 'func' / f.name)
                        n += 1
                print(f'  {edf.name} -> {base}_* ({n} files)')
    subprocess.run(['chmod', '-R', 'g+rwX', str(sesdir / 'func')], check=False)


if __name__ == '__main__':
    main()
