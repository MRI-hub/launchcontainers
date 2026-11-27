#!/usr/bin/env python
"""Put the stimulus-PC logs of one session into BIDS sourcedata, BIDS-named.

Every log folder exported from the stimulus PC (votcloc fLoc: *_votclocSession.mat,
*_votclocSequence.mat, *_backup_runN.mat, EyeLink *.edf) goes to

    <BIDS>/sourcedata/sub-<sub>/ses-<ses>/beh/task-<task>[_acq-<acq>]/

with its files unchanged. Which folder belongs to which task/acq is defined by
the session logmap TSV (one row per log folder):

    log_folder                                                         task       acq        onset_offset
    sub-02_ses-01_task-fLoc_06-Nov-2026_CN_Stimset1_1back_3runs_6sblock BfLoc6cat  TR2iso1d5  10
    sub-02_ses-02_task-fLoc_06-Nov-2026_CN_Stimset1_1back_3runs_6sblock BfLoc6cat  TR1iso2    10

(`acq` = n/a when the BOLD files have no acq entity.) The logmap is copied to
sourcedata/sub-<sub>/ses-<ses>/sub-<sub>_ses-<ses>_logmap.tsv as the record of
the original names.

Source of each folder, in this order:
  1. --zip: the folder with that name anywhere inside the zip
  2. --src: the folder with that name inside a directory
  3. sourcedata/sub-<sub>/ses-<ses>/<log_folder>   (old layout: it is moved)

Dry run by default; --execute to copy/move. Existing files are never overwritten.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def read_logmap(path: Path) -> list[dict]:
    with path.open() as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    need = {'log_folder', 'task', 'acq', 'onset_offset'}
    if not rows or not need.issubset(rows[0]):
        sys.exit(f'ERROR: {path} needs the columns {sorted(need)}')
    return rows


def bids_folder(row: dict) -> str:
    acq = row['acq'].strip()
    return f"task-{row['task']}" + ('' if acq in ('', 'n/a') else f'_acq-{acq}')


def edf_runs(folder: Path) -> list[str]:
    out = []
    for f in sorted(folder.glob('*.edf')):
        m = re.search(r'_(\d+)_(\d{2}-\w{3}-\d{4}) ([\d:]+)\.edf$', f.name)
        out.append(f'run {m.group(1)} {m.group(3)}' if m else f.name)
    return out


def bold_times(bids: Path, sub: str, ses: str) -> list[str]:
    out = []
    for j in sorted((bids / f'sub-{sub}' / f'ses-{ses}' / 'func').glob('*_bold.json')):
        t = json.loads(j.read_text()).get('AcquisitionTime', '?')
        out.append(f"{str(t).split('.')[0]}  {j.name.replace('_bold.json', '')}")
    return sorted(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--bids', required=True, type=Path)
    ap.add_argument('--sub', required=True)
    ap.add_argument('--ses', required=True)
    ap.add_argument('--logmap', required=True, type=Path)
    ap.add_argument('--zip', type=Path, help='zip exported from the stimulus PC')
    ap.add_argument('--src', type=Path, help='directory that contains the log folders')
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args()

    rows = read_logmap(a.logmap)
    sesdir = a.bids / 'sourcedata' / f'sub-{a.sub}' / f'ses-{a.ses}'
    print(f'sourcedata: {sesdir}')
    print('mode      : ' + ('EXECUTE' if a.execute else 'DRY RUN (add --execute)'))

    tmp = None
    search = []
    if a.zip:
        tmp = Path(tempfile.mkdtemp())
        with zipfile.ZipFile(a.zip) as z:
            z.extractall(tmp)
        search.append(tmp)
    if a.src:
        search.append(a.src)

    try:
        print('\n=== scanner BOLD runs (AcquisitionTime, scanner clock)')
        for line in bold_times(a.bids, a.sub, a.ses):
            print('  ' + line)
        print('\n=== log folders (run start from .edf names, stimulus-PC clock; compare the gaps)')
        plan = []
        for row in rows:
            name = row['log_folder'].strip()
            dst = sesdir / 'beh' / bids_folder(row)
            src, how = None, None
            for root in search:
                hits = [p for p in root.rglob(name) if p.is_dir()]
                if hits:
                    src, how = hits[0], 'copy'
                    break
            if src is None and (sesdir / name).is_dir():
                src, how = sesdir / name, 'move'
            if src is None and dst.is_dir():
                print(f'  {bids_folder(row):28s} already organized ({dst})')
                for r in edf_runs(dst):
                    print(f'      {r}')
                continue
            if src is None:
                sys.exit(f'ERROR: log folder not found: {name}')
            if not list(src.glob('*_votclocSession.mat')):
                sys.exit(f'ERROR: no *_votclocSession.mat in {src}')
            print(f'  {bids_folder(row):28s} <- {how} {src}')
            for r in edf_runs(src):
                print(f'      {r}')
            plan.append((src, dst, how))

        print('\n=== actions')
        for src, dst, how in plan:
            if dst.exists():
                print(f'  {dst} exists: only missing files are added')
            if not a.execute:
                print(f'  [DRY] {how} {src.name} -> {dst}')
                continue
            dst.mkdir(parents=True, exist_ok=True)
            for f in src.iterdir():
                if not (dst / f.name).exists():
                    (shutil.move if how == 'move' else shutil.copy2)(str(f), str(dst / f.name))
            if how == 'move' and not any(src.iterdir()):
                src.rmdir()
            print(f"  {'moved' if how == 'move' else 'copied'} {src.name} -> {dst}")
        rec = sesdir / f'sub-{a.sub}_ses-{a.ses}_logmap.tsv'
        if a.execute:
            sesdir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(a.logmap, rec)
            subprocess.run(['chmod', '-R', 'g+rwX', str(sesdir)], check=False)
            print(f'  logmap recorded: {rec}')
        else:
            print(f'  [DRY] logmap -> {rec}')
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
