#!/usr/bin/env python
"""Convert the reading-battery Presentation log of one session to BIDS.

Input  sourcedata/sub-<sub>/ses-<ses>/beh/task-readingbattery/*.log  (Presentation log)
       <scenario>/scenario/sessions/ses-<K>.txt   run list (K = battery session typed at the start)
       <scenario>/answer_key.tsv                  correct answers of the comprehension questions
Output sub-<sub>/ses-<ses>/beh/sub-<sub>_ses-<ses>_task-<subtest>_beh.tsv   one per subtest:
           lexicaldecision, semanticdecision, sentencereading, selfpacedreading, paragraphreading
       task-<subtest>_beh.json                    column descriptions (BIDS root)
       phenotype/readingbattery.tsv/.json         one row per participant and session: accuracy + RT

Why not Presentation's own hit/incorrect: the yes/no questions all have target_button = 1
(inherited from the original scripts) and the paragraph questions accept any answer, so only
lexical and semantic decision are scored correctly by Presentation. Here every response is
scored against the condition (lexical, semantic) or the answer key (questions).

Timing: Presentation logs time in 1/10 ms. onset = stimulus onset from the start of the
battery (s). response_time = from stimulus onset to the key press (s); for reading screens
it is the reading time. Each screen follows a 200 ms fixation cross.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

KEY_LABEL = {1: '1', 2: '9', 3: 'space', 4: '2', 5: '3', 6: '4'}   # button -> key (battery.sce)
SUBTEST = {'Lexical': 'lexicaldecision', 'Semantic': 'semanticdecision', 'Sentence': 'sentencereading',
           'Paced': 'selfpacedreading', 'Paragraph': 'paragraphreading'}
MEANING = {
    'Lexical': {1: 'word', 2: 'nonword', 3: 'next'},
    'Semantic': {1: 'natural', 2: 'manmade', 3: 'next'},
    'Sentence': {1: 'si', 2: 'no', 3: 'next'},
    'Paced': {1: 'si', 2: 'no', 3: 'next'},
    'Paragraph': {1: 'A', 4: 'B', 5: 'C', 6: 'D', 3: 'next'},
}
CORRECT_COND = {('Lexical', 'word'): 1, ('Lexical', 'pseudo'): 2, ('Lexical', 'cstring'): 2,
                ('Semantic', 'natural'): 1, ('Semantic', 'manmade'): 2}
# Corrected item conditions for battery versions that had a wrong coding.
# sello (stamp) was coded natural up to reading-assessment c0b13ca; it is man-made
# (replaced by "abeja" in 7ca0fa9). Old sessions are scored with the correct condition.
CONDITION_FIX = {('Semantic', 'sello'): 'manmade'}


def read_log(f: Path) -> tuple[pd.DataFrame, list[str]]:
    """Per-screen summary table at the end of the log, and the typed text inputs."""
    lines = f.read_text(errors='replace').splitlines()
    head = next(i for i, l in enumerate(lines) if l.startswith('Event Type\tCode\tType\tResponse'))
    cols = lines[head].split('\t')
    rows = [l.split('\t') for l in lines[head + 1:] if l.startswith('Picture\t')]
    df = pd.DataFrame([r + [''] * (len(cols) - len(r)) for r in rows], columns=cols)
    inputs = [l.split('\t')[3] for l in lines[:head] if '\tText Input\t' in l]
    return df, inputs


def read_runlist(f: Path) -> list[dict]:
    lines = [l.rstrip('\r') for l in f.read_text().splitlines()]
    out = []
    for l in lines[1:int(lines[0]) + 1]:
        pos, task, kind, fname, code, tgt = l.split('\t')
        out.append(dict(task_pos=int(pos), task=task, kind=kind, file=fname, code=code))
    return out


def describe(task: str, kind: str, code: str) -> dict:
    """trial_type / item / sentence fields from the run-list code."""
    d = dict(trial_type='n/a', item='n/a', sentence_id='n/a', sentence_length='n/a', word_position='n/a')
    if kind == 'P':
        d['trial_type'] = 'pause'
    elif code.endswith('_instructions'):
        d['trial_type'] = 'instructions'
    elif code.endswith('_break'):
        d['trial_type'] = 'break'
    elif task in ('Lexical', 'Semantic'):
        _, cond, item = code.split('_', 2)
        d.update(trial_type=CONDITION_FIX.get((task, item), cond), item=item)
    elif task in ('Sentence', 'Paced'):
        parts = code.split('_')               # sentence_len8_sentence8w12 | paced_len8_8-S3_W1 | *_question_8Q15
        d['sentence_length'] = parts[1].replace('len', '')
        if parts[2] == 'question':
            d.update(trial_type='question', item=parts[3])
        elif task == 'Sentence':
            d.update(trial_type='sentence', item=parts[2],
                     sentence_id=re.sub(r'^sentence(\d+)w(\d+)$', r'\1-S\2', parts[2]))
        else:
            sid, w = parts[2], parts[3].lstrip('W')
            d.update(trial_type='word', item=f'{sid}_W{w}', sentence_id=sid, word_position=w)
    elif task == 'Paragraph':
        m = re.match(r'paragraph_(text|q1|q2)_(.+)$', code)
        d.update(trial_type='text' if m.group(1) == 'text' else 'question', item=m.group(2))
    return d


def convert(log: Path, scen: Path) -> tuple[pd.DataFrame, dict]:
    df, inputs = read_log(log)
    if len(inputs) < 3:
        sys.exit(f'ERROR: expected 3 text inputs (subject, session, start task) in {log}, found {inputs}')
    bat_ses, start = int(inputs[1]), int(inputs[2])
    runf = scen / 'scenario' / 'sessions' / ('test_short.txt' if bat_ses == 0 else f'ses-{bat_ses}.txt')
    run = read_runlist(runf)
    key = pd.read_csv(scen / 'answer_key.tsv', sep='\t', dtype=str).set_index(['task', 'item'])
    logged = {}
    for _, r in df.iterrows():
        if r['Code'] == 'end':
            continue
        i, _, rest = r['Code'].partition('_')
        if run[int(i) - 1]['code'] != rest:
            sys.exit(f'ERROR: log code {r["Code"]} does not match {runf.name} row {i} ({run[int(i) - 1]["code"]})')
        logged[int(i)] = r
    out = []
    for i, row in enumerate(run, start=1):
        task = row['task']
        if row['kind'] == 'E' or row['task_pos'] < start:
            continue
        if i not in logged:
            # e.g. a key press during the 200 ms fixation ends a first_response trial before the
            # picture appears: the screen was never shown
            d = describe(task, row['kind'], row['code'])
            print(f'  WARNING row {i} ({row["code"]}) not in the log: not shown (key press during the fixation?)')
            out.append(dict(subtest=SUBTEST[task], onset=np.nan, duration=np.nan, trial=i, **d,
                            response_key='n/a', response='n/a', response_time=np.nan, correct_response='n/a',
                            correct=np.nan, presentation_result='not_shown'))
            continue
        r = logged[i]
        rest = row['code']
        d = describe(task, row['kind'], rest)
        btn = int(r['Response']) if r['Response'].strip() else None
        rt = int(r['RT']) / 1e4 if btn else None
        correct_btn = None
        if d['trial_type'] in ('word', 'pseudo', 'cstring', 'natural', 'manmade') and task in ('Lexical', 'Semantic'):
            correct_btn = CORRECT_COND[(task, d['trial_type'])]
        elif d['trial_type'] == 'question':
            correct_btn = int(key.loc[(task.lower(), d['item']), 'correct_button'])
        out.append(dict(
            subtest=SUBTEST[task], onset=int(r['Time']) / 1e4, duration=int(r['Duration']) / 1e4,
            trial=i, **d,
            response_key=KEY_LABEL.get(btn, 'n/a') if btn else 'n/a',
            response=MEANING[task].get(btn, f'button{btn}') if btn else 'n/a',
            response_time=rt if rt is not None else np.nan,
            correct_response=MEANING[task][correct_btn] if correct_btn else 'n/a',
            correct=(int(btn == correct_btn) if btn else 0) if correct_btn else np.nan,
            presentation_result=r['Type'],
        ))
    ev = pd.DataFrame(out)
    ev['correct'] = ev['correct'].astype('Int64')
    t0 = ev['onset'].min()
    return ev, dict(battery_session=bat_ses, start_task=start, runlist=runf.name, first_onset=t0)


def summary(ev: pd.DataFrame) -> dict:
    s = {}
    def acc_rt(sel, name):
        sel = sel.dropna(subset=['correct'])
        s[f'{name}_n'] = len(sel)
        s[f'{name}_acc'] = round(sel['correct'].mean(), 3) if len(sel) else np.nan
        s[f'{name}_rt_median'] = round(sel.loc[sel['correct'] == 1, 'response_time'].median(), 3) if len(sel) else np.nan
    for st, conds in (('lexicaldecision', ['word', 'pseudo', 'cstring']), ('semanticdecision', ['natural', 'manmade'])):
        e = ev[ev['subtest'] == st]
        acc_rt(e[e['trial_type'].isin(conds)], st.replace('decision', ''))
        for c in conds:
            acc_rt(e[e['trial_type'] == c], f"{st.replace('decision', '')}_{c}")
    for st, short in (('sentencereading', 'sentence'), ('selfpacedreading', 'paced'), ('paragraphreading', 'paragraph')):
        e = ev[ev['subtest'] == st]
        acc_rt(e[e['trial_type'] == 'question'], f'{short}_question')
    e = ev[(ev['subtest'] == 'sentencereading') & (ev['trial_type'] == 'sentence')]
    for L in ('8', '12'):
        t = e.loc[e['sentence_length'] == L, 'response_time']
        s[f'sentence_len{L}_readtime_median'] = round(t.median(), 3)
        s[f'sentence_len{L}_wpm'] = round(60 * int(L) / t.median(), 1)
    e = ev[(ev['subtest'] == 'selfpacedreading') & (ev['trial_type'] == 'word')]
    s['paced_word_rt_median'] = round(e['response_time'].median(), 3)
    for L in ('8', '12'):
        s[f'paced_len{L}_word_rt_median'] = round(e.loc[e['sentence_length'] == L, 'response_time'].median(), 3)
    s['paced_wpm'] = round(60 / e['response_time'].median(), 1)
    e = ev[(ev['subtest'] == 'paragraphreading') & (ev['trial_type'] == 'text')]
    s['paragraph_readtime_median'] = round(e['response_time'].median(), 1)
    return s


COLS = {
    'onset': {'Description': 'Onset of the screen from the start of the battery (after the 200 ms fixation)', 'Units': 's'},
    'duration': {'Description': 'Time the screen was shown (until the key press)', 'Units': 's'},
    'trial': {'Description': 'Row number in the run list sessions/ses-<battery_session>.txt'},
    'trial_type': {'Description': 'Screen type / condition',
                   'Levels': {'word': 'Lexical: real word; Paced: one word of a sentence', 'pseudo': 'Pseudoword',
                              'cstring': 'Consonant string', 'natural': 'Natural object', 'manmade': 'Man-made object',
                              'sentence': 'Whole sentence (reading time)', 'question': 'Comprehension question',
                              'text': 'Paragraph (reading time)', 'break': 'Continue screen after a sentence',
                              'instructions': 'Instructions', 'pause': 'Pause before the subtest'}},
    'item': {'Description': 'Stimulus file name without extension (word, sentence, question or paragraph ID)'},
    'sentence_id': {'Description': 'Sentence ID (<length>-S<number>) for sentence and word screens'},
    'sentence_length': {'Description': 'Number of words of the sentence (8 or 12)'},
    'word_position': {'Description': 'Self-paced reading: position of the word in the sentence'},
    'response_key': {'Description': 'Key pressed (keyboard label)'},
    'response': {'Description': 'Meaning of the key in this subtest: word/nonword, natural/manmade, si/no, A-D, next'},
    'response_time': {'Description': 'From screen onset to key press (reading time for reading screens)', 'Units': 's'},
    'correct_response': {'Description': 'Correct answer (decision trials and questions; answer key in code/readingbattery)'},
    'correct': {'Description': '1 = correct, 0 = wrong (decision trials and questions only)'},
    'presentation_result': {'Description': 'Presentation hit/incorrect. NOT valid for the yes/no and paragraph questions '
                                           '(target_button fixed to 1 / any answer accepted) in battery versions before reading-assessment c0b13ca; use "correct". '
                                           'not_shown = screen skipped because a key was pressed during the fixation '
                                           'before it (not scored)'},
    'battery_session': {'Description': 'Battery version (1-5): task order and trial order (sessions/ses-<K>.txt)'},
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--bids', required=True, type=Path)
    ap.add_argument('--sub', required=True)
    ap.add_argument('--ses', required=True)
    ap.add_argument('--scenario', type=Path, default=Path('/bcbl/home/public/tempread/pilot/code/readingbattery'),
                    help='folder with answer_key.tsv and scenario/ (copy of the Presentation experiment)')
    a = ap.parse_args()

    src = a.bids / 'sourcedata' / f'sub-{a.sub}' / f'ses-{a.ses}' / 'beh' / 'task-readingbattery'
    logs = sorted(src.glob('*.log'))
    if len(logs) != 1:
        sys.exit(f'ERROR: expected one .log in {src}, found {[l.name for l in logs]}')
    ev, info = convert(logs[0], a.scenario)
    ev.insert(len(ev.columns), 'battery_session', info['battery_session'])
    print(f"{logs[0].name}: battery session {info['battery_session']} ({info['runlist']}), start task {info['start_task']}, "
          f"{len(ev)} screens")

    beh = a.bids / f'sub-{a.sub}' / f'ses-{a.ses}' / 'beh'
    beh.mkdir(parents=True, exist_ok=True)
    for st, e in ev.groupby('subtest', sort=False):
        f = beh / f'sub-{a.sub}_ses-{a.ses}_task-{st}_beh.tsv'
        e.drop(columns='subtest').to_csv(f, sep='\t', index=False, na_rep='n/a', float_format='%.4f')
        q = e.dropna(subset=['correct'])
        tc = e['trial_type'].value_counts()
        print(f'  {f.name}: {len(e)} rows  ' + ' '.join(f'{k}={v}' for k, v in tc.items())
              + (f'  | scored {len(q)}, accuracy {q["correct"].mean():.2f}' if len(q) else ''))
        jf = a.bids / f'task-{st}_beh.json'
        cols = {c: COLS[c] for c in e.columns if c in COLS}
        jf.write_text(json.dumps({'TaskName': st, **cols}, indent=2, ensure_ascii=False) + '\n')

    # phenotype: one row per participant and session (replaced if it exists)
    ph = a.bids / 'phenotype'
    ph.mkdir(exist_ok=True)
    pf = ph / 'readingbattery.tsv'
    row = {'participant_id': f'sub-{a.sub}', 'session_id': f'ses-{a.ses}',
           'battery_session': info['battery_session'], **summary(ev)}
    old = pd.read_csv(pf, sep='\t', dtype=str) if pf.exists() else pd.DataFrame()
    if len(old):
        old = old[~((old['participant_id'] == row['participant_id']) & (old['session_id'] == row['session_id']))]
    new = pd.concat([old, pd.DataFrame([row]).astype(str)], ignore_index=True).sort_values(['participant_id', 'session_id'])
    new.to_csv(pf, sep='\t', index=False, na_rep='n/a')
    pj = {k: {'Description': d} for k, d in {
        'participant_id': 'Participant', 'session_id': 'BIDS session of the battery',
        'battery_session': 'Battery version (1-5)'}.items()}
    for k in row:
        if k in pj:
            continue
        unit = {'_acc': ('Proportion correct', None), '_rt_median': ('Median response time of correct trials', 's'),
                '_n': ('Number of scored trials', None), '_readtime_median': ('Median reading time', 's'),
                '_wpm': ('Reading speed (words per minute, from the median time)', 'words/min'),
                '_word_rt_median': ('Median time per word', 's')}
        for suf, (desc, u) in unit.items():
            if k.endswith(suf):
                pj[k] = {'Description': f'{desc}: {k[: -len(suf)]}', **({'Units': u} if u else {})}
                break
    (ph / 'readingbattery.json').write_text(json.dumps(pj, indent=2) + '\n')
    print(f'  {pf}: ' + ', '.join(f'{k}={v}' for k, v in row.items()
                                    if k.endswith(('_acc', 'rt_median', '_wpm')) and '_' in k and k.count('_') <= 2))
    subprocess.run(['chmod', '-R', 'g+rwX', str(beh), str(ph)], check=False)


if __name__ == '__main__':
    main()
