function tempread_logs_to_events_tsv(srcdir, funcdir, sub, ses, logmap, onset_offset)
% Convert votcloc/fLoc stimulus logs (votclocSession.mat) into BIDS events.tsv
%
%   tempread_logs_to_events_tsv(srcdir, funcdir, sub, ses, logmap)
%
%   srcdir  : BIDS/sourcedata/sub-XX/ses-XX
%   funcdir : BIDS/sub-XX/ses-XX/func (events.tsv are written here)
%   sub,ses : BIDS labels without prefix, e.g. 'pilot02', '01'
%   logmap  : path to the session logmap TSV (columns log_folder, task, acq,
%             onset_offset; see MR_pipelines/00_organize_bids), or a cell
%             n x 2 {log folder, BIDS task} / n x 4 {log folder, task, acq,
%             onset offset (s)}. Use '' or 'n/a' for no acq and [] / n/a to
%             fall back to onset_offset. The log folder is looked up as
%             srcdir/beh/task-<task>[_acq-<acq>] (organized layout) and then
%             as srcdir/<log folder> (original stimulus-PC name).
%             Log run N is written as BIDS run-0N.
%   onset_offset : seconds added to every logged onset (default 10). The
%             stimulus clock starts ~10 s after the first saved BOLD volume,
%             for TR 2 s AND TR 1 s (a fixed time, not 5 TRs). Shift scans:
%             pilot02 (TR2) best at 9-10 s; pilot03 TR2 and TR1 best at 10 s.
%
% Output columns (one file per run):
%   onset, duration, trial_type  - as always
%   event_type   block | stimulus
%                block rows: one per block (baseline included), duration =
%                block length -> these are the rows the GLM uses
%                (run_glm.py keeps event_type == block only).
%                stimulus rows: one per 0.5 s stimulus slot (2 Hz), including
%                blank baseline slots.
%   block        block number within the run (1..n)
%   stim_image    image file shown (n/a for baseline and block rows)
%   is_target    1 = 1-back repeat (target), 0 = not (stimulus rows)
%   response     1 = key pressed during this slot, 0 = no key
%                (n/a when the log has no responses for this run)
%   response_key key code as logged, e.g. 3#
%   outcome      targets: hit / miss; non-targets with a key press outside
%                the 2-slot target window: false_alarm; otherwise n/a.
%                Hit = key in the target slot or the next slot. This rule
%                reproduces the hit_cnt / fa_cnt stored by the stimulus code.
%
% Needs votclocSession/votclocSequence class definitions on the path; the
% stand-ins in ./votcloc_class_stubs are enough.

here = fileparts(mfilename('fullpath'));
addpath(fullfile(here, 'votcloc_class_stubs'));

if nargin < 6, onset_offset = 10; end
if ischar(logmap) || isstring(logmap)
    logmap = read_logmap(char(logmap));
end

for i = 1:size(logmap, 1)
    task = logmap{i, 2};
    acq = ''; off = onset_offset;
    if size(logmap, 2) >= 3 && ~isempty(logmap{i, 3}) && ~strcmp(logmap{i, 3}, 'n/a'), acq = logmap{i, 3}; end
    if size(logmap, 2) >= 4 && ~isempty(logmap{i, 4}) && ~any(isnan(logmap{i, 4})), off = logmap{i, 4}; end
    acq_ent = ''; if ~isempty(acq), acq_ent = ['_acq-' acq]; end

    logdir = fullfile(srcdir, 'beh', ['task-' task acq_ent]);
    if ~isfolder(logdir), logdir = fullfile(srcdir, logmap{i, 1}); end
    f = dir(fullfile(logdir, '*_votclocSession.mat'));
    assert(numel(f) == 1, 'expected one votclocSession.mat in %s', logdir);
    x = load(fullfile(f.folder, f.name));
    s = x.session; q = s.sequence;
    spb = q.stim_per_block; bdur = s.block_dur;
    [nblk, nrun] = size(q.block_onsets);
    soa = median(diff(q.stim_onsets(:, 1)));
    fprintf('%s -> task-%s%s: %d runs, %d blocks of %gs, SOA %gs, onset offset %gs\n', ...
        logdir, task, acq_ent, nrun, nblk, bdur, soa, off);

    for r = 1:nrun
        bold = fullfile(funcdir, sprintf('sub-%s_ses-%s_task-%s%s_run-%02d_bold.nii.gz', sub, ses, task, acq_ent, r));
        if ~isfile(bold)
            warning('no BOLD for task-%s%s run-%02d, skipping', task, acq_ent, r);
            continue
        end
        names = q.stim_names(:, r);
        nst = numel(names);
        probe = q.task_probes(:, r) == 1;

        % responses: keys{slot} not empty = key pressed in that slot
        has_resp = r <= numel(s.responses) && iscell(s.responses(r).keys) && ~isempty(s.responses(r).keys);
        if has_resp
            keys = s.responses(r).keys(:);
            resp = ~cellfun(@isempty, keys);
        else
            keys = repmat({''}, nst, 1); resp = false(nst, 1);
        end
        win = probe | [false; probe(1:end-1)];      % target slot + next slot
        outcome = repmat({'n/a'}, nst, 1);
        nhit = 0;
        for p = find(probe)'
            if has_resp && any(resp(p:min(p + 1, nst))), outcome{p} = 'hit'; nhit = nhit + 1;
            elseif has_resp, outcome{p} = 'miss'; end
        end
        fa = has_resp & resp & ~win;
        outcome(fa) = {'false_alarm'};
        if has_resp && isprop_safe(s, 'hit_cnt') && numel(s.hit_cnt) >= r && ...
                (nhit ~= s.hit_cnt(r) || sum(fa) ~= s.fa_cnt(r))
            warning('run %d: scored %d hits / %d FA, log says %d / %d', r, nhit, sum(fa), s.hit_cnt(r), s.fa_cnt(r));
        end

        out = strrep(bold, '_bold.nii.gz', '_events.tsv');
        fid = fopen(out, 'w');
        fprintf(fid, 'onset\tduration\ttrial_type\tevent_type\tblock\tstim_image\tis_target\tresponse\tresponse_key\toutcome\n');
        for b = 1:nblk
            idx = (b-1)*spb + (1:spb);
            cats = unique(cellfun(@category, names(idx), 'UniformOutput', false));
            assert(numel(cats) == 1, 'run %d block %d mixes categories: %s', r, b, strjoin(cats, ','));
            fprintf(fid, '%.2f\t%g\t%s\tblock\t%d\tn/a\tn/a\tn/a\tn/a\tn/a\n', q.block_onsets(b, r) + off, bdur, cats{1}, b);
            for k = idx
                stim = names{k};
                if strcmp(stim, 'baseline'), sf = 'n/a'; else, sf = stim; end
                if has_resp
                    rv = sprintf('%d', resp(k));
                    if resp(k), rk = keys{k}; else, rk = 'n/a'; end
                else
                    rv = 'n/a'; rk = 'n/a';
                end
                fprintf(fid, '%.2f\t%g\t%s\tstimulus\t%d\t%s\t%d\t%s\t%s\t%s\n', ...
                    q.stim_onsets(k, r) + off, soa, cats{1}, b, sf, probe(k), rv, rk, outcome{k});
            end
        end
        fclose(fid);
        if has_resp
            fprintf('  wrote %s  (targets %d, hits %d, FA %d)\n', out, sum(probe), nhit, sum(fa));
        else
            fprintf('  wrote %s  (targets %d, NO RESPONSES LOGGED)\n', out, sum(probe));
        end
    end
end
end

function lm = read_logmap(f)
% logmap TSV -> n x 4 cell {log_folder, task, acq, onset_offset}
t = readtable(f, 'FileType', 'text', 'Delimiter', '\t', 'TextType', 'char', ...
    'Format', '%s%s%s%s', 'ReadVariableNames', true);
lm = cell(height(t), 4);
for i = 1:height(t)
    lm{i, 1} = t.log_folder{i};
    lm{i, 2} = t.task{i};
    lm{i, 3} = t.acq{i};
    lm{i, 4} = str2double(t.onset_offset{i});
end
end

function tf = isprop_safe(o, p)
tf = isprop(o, p) || (isstruct(o) && isfield(o, p));
end

function c = category(stimname)
% 'CN_RW1-37.jpg' -> 'CN_RW', 'face1-33.jpg' -> 'face', 'baseline' -> 'baseline'
c = regexprep(stimname, '-\d+\.\w+$', '');
c = regexprep(c, '\d+$', '');
end
