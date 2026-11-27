#!/usr/bin/env python
"""Put the other raw (non-fLoc) data of one session into BIDS sourcedata.

The fLoc stimulus logs go through the `logs` step (bids_logs_to_sourcedata.py).
Everything else is listed in the session rawmap TSV
<code>/logmaps/sub-<sub>_ses-<ses>_rawmap.tsv, one row per source:

    kind      source
    stprf     /path/pilot04_mm.zip          (zip or folder from the stPRF stimulus PC)
    physio    /path/tempread_pilot04.acq    (BIOPAC AcqKnowledge, whole session)
    battery   /path/pilot04-battery.log     (Presentation log, reading battery)

Each kind has a fixed place, so every session looks the same:

    stprf   -> sourcedata/sub-<sub>/ses-<ses>/beh/task-stprf/        files unchanged
                (a zip is unpacked; its single top folder is dropped)
    battery -> sourcedata/sub-<sub>/ses-<ses>/beh/task-readingbattery/  file unchanged
    physio  -> sourcedata/sub-<sub>/ses-<ses>/physio/sub-<sub>_ses-<ses>_physio.acq
                (renamed: the original names can contain the participant's name)

The rawmap is copied to sourcedata/sub-<sub>/ses-<ses>/ as the record of the
original names. Dry run by default; --execute to copy. Sources are only copied,
and existing files are never overwritten.
"""
from __future__ import annotations

import argparse
import csv
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEST = {
    'stprf': 'beh/task-stprf',
    'battery': 'beh/task-readingbattery',
    'physio': 'physio',
}


def files_of(src: Path, tmp: Path) -> list[tuple[Path, str]]:
    """(file, relative name) pairs for a file, a folder or a zip."""
    if src.suffix == '.zip':
        out = tmp / src.stem
        with zipfile.ZipFile(src) as z:
            z.extractall(out)
        top = [p for p in out.iterdir() if not p.name.startswith(('__MACOSX', '.'))]
        root = top[0] if len(top) == 1 and top[0].is_dir() else out
        return [(f, str(f.relative_to(root))) for f in sorted(root.rglob('*'))
                if f.is_file() and '__MACOSX' not in f.parts]
    if src.is_dir():
        return [(f, str(f.relative_to(src))) for f in sorted(src.rglob('*')) if f.is_file()]
    return [(src, src.name)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--bids', required=True, type=Path)
    ap.add_argument('--sub', required=True)
    ap.add_argument('--ses', required=True)
    ap.add_argument('--rawmap', required=True, type=Path)
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args()

    with a.rawmap.open() as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    sesdir = a.bids / 'sourcedata' / f'sub-{a.sub}' / f'ses-{a.ses}'
    print(f'sourcedata: {sesdir}')
    print('mode      : ' + ('EXECUTE' if a.execute else 'DRY RUN (add -x / --execute)'))

    with tempfile.TemporaryDirectory() as tmp:
        for row in rows:
            kind, src = row['kind'].strip(), Path(row['source'].strip()).expanduser()
            if kind not in DEST:
                sys.exit(f'ERROR: unknown kind {kind!r} (known: {", ".join(DEST)})')
            if not src.exists():
                sys.exit(f'ERROR: source not found: {src}')
            dst = sesdir / DEST[kind]
            pairs = files_of(src, Path(tmp))
            if kind == 'physio':
                if len(pairs) != 1:
                    sys.exit(f'ERROR: physio source must be one .acq file: {src}')
                pairs = [(pairs[0][0], f'sub-{a.sub}_ses-{a.ses}_physio{pairs[0][0].suffix}')]
            new = [(f, n) for f, n in pairs if not (dst / n).exists()]
            print(f'\n== {kind}: {src}\n   -> {dst}  ({len(pairs)} files, {len(pairs) - len(new)} already there)')
            for f, n in new[:60]:
                print(f'   {"copy" if a.execute else "[DRY]"} {n}')
            if len(new) > 60:
                print(f'   ... {len(new) - 60} more')
            if a.execute:
                for f, n in new:
                    (dst / n).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst / n)

    rec = sesdir / f'sub-{a.sub}_ses-{a.ses}_rawmap.tsv'
    if a.execute:
        sesdir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(a.rawmap, rec)
        subprocess.run(['chmod', '-R', 'g+rwX', str(sesdir)], check=False)
        print(f'\nrawmap recorded: {rec}')
    else:
        print(f'\n[DRY] rawmap -> {rec}')


if __name__ == '__main__':
    main()
