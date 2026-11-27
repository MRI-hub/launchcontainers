classdef votclocSequence < handle
  % Minimal stand-in so MATLAB can load saved votclocSequence objects without the
  % original stimulus code. Property names were read from the .mat files.
  properties
    name
    date
    lang
    trigger
    num_runs
    sequence
    stim_onsets
    stim_names
    task_probes
    stim_set
    task_num
    block_onsets
    block_conds
    stim_per_block
    responses
    parfiles
    event
    use_eyelink
    block_dur
    input
    keyboard
    hit_cnt
    fa_cnt
    el
    edfFile
    dummymode
  end
end
