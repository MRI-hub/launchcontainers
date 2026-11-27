#!/usr/bin/env python
"""Write / update the BIDS metadata files around one session.

1. task-<task>_events.json at the BIDS root for every task found in the
   session's events.tsv (column descriptions and trial_type levels).
2. .bidsignore (NORDIC g-factor maps and processing logs are not BIDS).
3. participants.tsv: add sub-<sub> if missing (other columns n/a: fill by hand).
4. sub-<sub>_ses-<ses>_scans.tsv: drop rows whose file no longer exists, add
   rows for imaging files that are missing (acq_time from the json), and add
   the 1-back task performance of every BOLD run (from its events.tsv):
   task_targets, task_hits, task_false_alarms. The old scans.tsv is kept in
   sourcedata/sub-<sub>/ses-<ses>/ as scans_<date>.tsv.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
from pathlib import Path

import pandas as pd

LEVELS = {
    'baseline': 'Blank screen with fixation (no images)',
    'RW': 'Real words',
    'FF': 'False fonts (letter-like strings in an artificial script)',
    'SC': 'Scrambled images',
    'face': 'Faces',
    'bodylimb': 'Bodies and limbs',
    'object': 'Objects',
    'hand': 'Hands',
    'instrument': 'Musical instruments',
    'dessert': 'Desserts',
}
LANG = {'ES': 'Spanish', 'CN': 'Chinese', 'EN': 'English', 'EU': 'Basque'}


def level_desc(k: str) -> str:
    """'ES_RW' -> 'Real words (Spanish stimulus set)'; 'face' -> 'Faces'."""
    lang, _, base = k.partition('_')
    if base and base in LEVELS:
        return f'{LEVELS[base]} ({LANG.get(lang, lang)} stimulus set)'
    return LEVELS.get(k, k)


COLUMNS = {
    'onset': {'Description': 'Onset relative to the first saved BOLD volume '
                             '(logged stimulus time + onset offset in the session logmap, 10 s)',
              'Units': 's'},
    'duration': {'Description': 'Block length for block rows; stimulus slot length (SOA, 2 Hz) for stimulus rows',
                 'Units': 's'},
    'trial_type': {'Description': 'Stimulus category of the block'},
    'event_type': {'Description': 'Row type',
                   'Levels': {'block': 'One row per block; the rows used in the GLM',
                              'stimulus': 'One row per stimulus slot within the block'}},
    'block': {'Description': 'Block number within the run'},
    'stim_image': {'Description': 'Image file shown (stimulus rows; n/a for blank slots)'},
    'is_target': {'Description': '1-back task: 1 = image repeats the previous one (target), 0 = not',
                  'Levels': {'0': 'not a target', '1': 'target'}},
    'response': {'Description': 'Key press recorded during this stimulus slot (n/a = no responses logged for the run)',
                 'Levels': {'0': 'no key', '1': 'key pressed'}},
    'response_key': {'Description': 'Key code as logged by the stimulus program'},
    'outcome': {'Description': '1-back scoring. Hit = key press in the target slot or the next slot '
                               '(same rule as the stimulus program)',
                'Levels': {'hit': 'target with a response', 'miss': 'target without a response',
                           'false_alarm': 'key press outside any target window'}},
}


def events_json(bids: Path, task: str, levels: set[str]) -> None:
    f = bids / f'task-{task}_events.json'
    js = json.loads(f.read_text()) if f.exists() else {}
    cols = json.loads(json.dumps(COLUMNS))
    old_levels = js.get('trial_type', {}).get('Levels', {})
    cols['trial_type']['Levels'] = {**old_levels, **{k: level_desc(k) for k in sorted(levels)}}
    js.update(cols)
    js.pop('stim_file', None)
    js.setdefault('TaskName', task)
    f.write_text(json.dumps(js, indent=2) + '\n')
    print(f'  {f.name}: {len(cols["trial_type"]["Levels"])} trial_type levels')


def bidsignore(bids: Path) -> None:
    f = bids / '.bidsignore'
    # no trailing '/': bids-validator 2.x does not match directory patterns with it
    want = ['*_gfactor.nii.gz', '*_gfactor.json', 'log_presurfer', 'log_nordic_fmri', '/log_*']
    have = f.read_text().split() if f.exists() else []
    add = [w for w in want if w not in have]
    if add:
        f.write_text('\n'.join(have + add) + '\n')
    print(f'  .bidsignore: {", ".join(have + add)}')


def participants(bids: Path, sub: str) -> None:
    f = bids / 'participants.tsv'
    df = pd.read_csv(f, sep='\t', dtype=str) if f.exists() else pd.DataFrame(columns=['participant_id'])
    if f'sub-{sub}' in set(df['participant_id']):
        print(f'  participants.tsv: sub-{sub} present')
        return
    row = {c: 'n/a' for c in df.columns}
    row['participant_id'] = f'sub-{sub}'
    df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    df.to_csv(f, sep='\t', index=False, na_rep='n/a')
    print(f'  participants.tsv: added sub-{sub} (fill age/sex by hand)')


def performance(ev: Path) -> dict:
    e = pd.read_csv(ev, sep='\t', dtype=str)
    if 'event_type' not in e:
        return {}
    s = e[e['event_type'] == 'stimulus']
    out = {'task_targets': str((s['is_target'] == '1').sum())}
    if (s['response'] == 'n/a').all():
        out.update(task_hits='n/a', task_false_alarms='n/a')
    else:
        out.update(task_hits=str((s['outcome'] == 'hit').sum()),
                   task_false_alarms=str((s['outcome'] == 'false_alarm').sum()))
    return out


def fix_time(v):
    """'2026-11-06T12:06:6.857500' -> '2026-11-06T12:06:06.857500' (BIDS datetime)."""
    if not isinstance(v, str) or 'T' not in v:
        return v
    d, t = v.split('T', 1)
    h, m, s = t.split(':')
    sec, _, frac = s.partition('.')
    return f'{d}T{int(h):02d}:{int(m):02d}:{int(sec):02d}' + (f'.{frac}' if frac else '')


def scans(bids: Path, sub: str, ses: str) -> None:
    sesdir = bids / f'sub-{sub}' / f'ses-{ses}'
    f = sesdir / f'sub-{sub}_ses-{ses}_scans.tsv'
    df = pd.read_csv(f, sep='\t', dtype=str) if f.exists() else pd.DataFrame(columns=['filename', 'acq_time'])
    if f.exists():
        bak = bids / 'sourcedata' / f'sub-{sub}' / f'ses-{ses}' / f'scans_{dt.date.today():%Y%m%d}.tsv'
        bak.parent.mkdir(parents=True, exist_ok=True)
        if not bak.exists():
            shutil.copyfile(f, bak)
    exists = df['filename'].map(lambda x: (sesdir / x).exists())
    dropped = list(df.loc[~exists, 'filename'])
    df = df[exists]
    files = sorted(str(p.relative_to(sesdir)) for p in sesdir.glob('*/*.nii.gz') if not p.name.endswith('_gfactor.nii.gz'))
    date = None
    if len(df) and isinstance(df['acq_time'].iloc[0], str) and 'T' in df['acq_time'].iloc[0]:
        date = df['acq_time'].iloc[0].split('T')[0]
    new = []
    for rel in files:
        if rel in set(df['filename']):
            continue
        js = sesdir / rel.replace('.nii.gz', '.json')
        t = json.loads(js.read_text()).get('AcquisitionTime') if js.exists() else None
        new.append({'filename': rel, 'acq_time': f'{date}T{t}' if (t and date) else 'n/a'})
    if new:
        df = pd.concat([df, pd.DataFrame(new)], ignore_index=True)
    for i, rel in df['filename'].items():
        if rel.endswith('_bold.nii.gz'):
            ev = sesdir / rel.replace('_bold.nii.gz', '_events.tsv')
            if ev.exists():
                for k, v in performance(ev).items():
                    df.loc[i, k] = v
    df['acq_time'] = df['acq_time'].map(fix_time)
    df = df.sort_values('filename').fillna('n/a')
    df.to_csv(f, sep='\t', index=False)
    print(f'  {f.name}: {len(df)} rows, dropped {len(dropped)} missing {dropped}, added {len(new)}')
    sj = bids / 'scans.json'
    if not sj.exists() or 'randstr' not in sj.read_text():
        js = json.loads(sj.read_text()) if sj.exists() else {}
        js.update({
            'acq_time': {'Description': 'Acquisition start time (scanner clock)'},
            'operator': {'Description': 'Name of the person who ran the conversion (heudiconv)'},
            'randstr': {'Description': 'Random string added by heudiconv (no meaning)'},
            'task_targets': {'Description': 'Number of 1-back targets in the run'},
            'task_hits': {'Description': 'Targets with a key press in the target slot or the next slot (n/a = no responses logged)'},
            'task_false_alarms': {'Description': 'Key presses outside any target window (n/a = no responses logged)'},
        })
        sj.write_text(json.dumps(js, indent=2) + '\n')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--bids', required=True, type=Path)
    ap.add_argument('--sub', required=True)
    ap.add_argument('--ses', required=True)
    a = ap.parse_args()

    func = a.bids / f'sub-{a.sub}' / f'ses-{a.ses}' / 'func'
    tasks: dict[str, set[str]] = {}
    for ev in func.glob('*_events.tsv'):
        task = ev.name.split('_task-')[1].split('_')[0]
        tasks.setdefault(task, set()).update(pd.read_csv(ev, sep='\t', dtype=str)['trial_type'].dropna())
    for task, lv in sorted(tasks.items()):
        events_json(a.bids, task, lv)
    bidsignore(a.bids)
    participants(a.bids, a.sub)
    scans(a.bids, a.sub, a.ses)


if __name__ == '__main__':
    main()
