#!/bin/bash
# Organize the non-imaging data of one TEMPREAD session into BIDS.
#
#   bash organize_bids.sh -s <sub>,<ses> -t <steps> [-z zip | -d dir] [-b BIDS] [-x]
#
#   -s  sub,ses without prefixes, e.g. pilot03,01
#   -t  comma-separated steps, in this order (or "all"):
#         logs      stimulus-PC log folders -> sourcedata/sub/ses/beh/task-<task>[_acq-<acq>]/
#         raw       stprf / physiology / battery sources (rawmap) -> sourcedata/sub/ses/{beh,physio}/
#         battery   reading-battery Presentation log -> beh/*_task-<subtest>_beh.tsv + phenotype/readingbattery.tsv
#         events    logs -> func/*_events.tsv (blocks + stimuli + 1-back responses)   [MATLAB]
#         eyetrack  EyeLink .edf -> func/*_recording-eye1_physio*.tsv.gz/.json        [edf2asc]
#         sidecars  task-*_events.json, .bidsignore, participants.tsv, scans.tsv (+ task performance)
#         validate  bids-validator on the whole dataset
#   -z  zip exported from the stimulus PC (logs step)
#   -d  folder that contains the log folders (logs step)
#   -b  BIDS root (default /bcbl/home/public/tempread/pilot/BIDS)
#   -x  execute the logs / raw steps (without -x they only show what they would do)
#
# Needs the session logmap  <BIDS>/../code/logmaps/sub-<sub>_ses-<ses>_logmap.tsv
# (tab-separated: log_folder task acq onset_offset; one row per fLoc log folder)
# and, for the raw step, the rawmap  <BIDS>/../code/logmaps/sub-<sub>_ses-<ses>_rawmap.tsv
# (tab-separated: kind source; kind = stprf | physio | battery).
# Eye-tracking metadata: <BIDS>/../code/eyetracking_metadata.yml
# Python env: micromamba activate tempread
#
# Examples
#   bash organize_bids.sh -s pilot04,01 -t logs -z ~/Downloads/Bfloc_votcloc.zip      # dry run
#   bash organize_bids.sh -s pilot04,01 -t logs -z ~/Downloads/Bfloc_votcloc.zip -x
#   bash organize_bids.sh -s pilot04,01 -t raw -x
#   bash organize_bids.sh -s pilot04,01 -t events,eyetrack,sidecars,validate

set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
bids=/bcbl/home/public/tempread/pilot/BIDS
subses=""; steps=""; zip=""; srcdir=""; execute=false

usage() { sed -n '2,31p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
while getopts ":s:t:z:d:b:xh" opt; do
    case $opt in
        s) subses=$OPTARG ;;
        t) steps=$OPTARG ;;
        z) zip=$OPTARG ;;
        d) srcdir=$OPTARG ;;
        b) bids=$OPTARG ;;
        x) execute=true ;;
        *) usage ;;
    esac
done
[[ -z "$subses" || -z "$steps" ]] && usage
sub=${subses%,*}; ses=${subses#*,}
[[ "$steps" == all ]] && steps=logs,raw,battery,events,eyetrack,sidecars,validate
code=$(dirname "$bids")/code
logmap=$code/logmaps/sub-${sub}_ses-${ses}_logmap.tsv
rawmap=$code/logmaps/sub-${sub}_ses-${ses}_rawmap.tsv
need() { [[ -f "$1" ]] || { echo "ERROR: missing $1"; exit 1; }; }
py=$(command -v python)
echo "sub-$sub ses-$ses | BIDS $bids | logmap $logmap | python $py"

for step in ${steps//,/ }; do
    echo; echo "########## $step"
    case $step in
    logs)
        need "$logmap"
        args=(--bids "$bids" --sub "$sub" --ses "$ses" --logmap "$logmap")
        [[ -n "$zip" ]] && args+=(--zip "$zip")
        [[ -n "$srcdir" ]] && args+=(--src "$srcdir")
        $execute && args+=(--execute)
        python "$here/bids_logs_to_sourcedata.py" "${args[@]}"
        ;;
    raw)
        need "$rawmap"
        args=(--bids "$bids" --sub "$sub" --ses "$ses" --rawmap "$rawmap")
        $execute && args+=(--execute)
        python "$here/bids_raw_to_sourcedata.py" "${args[@]}"
        ;;
    battery)
        python "$here/bids_battery.py" --bids "$bids" --sub "$sub" --ses "$ses" --scenario "$code/readingbattery"
        python "$here/plot_battery_rt.py" --bids "$bids" --sub "$sub" --ses "$ses"
        python "$here/table_battery_rt.py" --bids "$bids" --sub "$sub" --ses "$ses"
        python -c "import sys; sys.path.insert(0, '$here'); import bids_sidecars as b; from pathlib import Path; b.participants(Path('$bids'), '$sub')"
        ;;
    events)
        need "$logmap"
        command -v matlab > /dev/null || module load matlab/R2021B
        src=$bids/sourcedata/sub-$sub/ses-$ses
        func=$bids/sub-$sub/ses-$ses/func
        matlab -batch "addpath('$repo/MR_pipelines/04_fMRI_first-level/prepare_glm'); tempread_logs_to_events_tsv('$src', '$func', '$sub', '$ses', '$logmap')"
        chmod g+rw "$func"/*_events.tsv
        ;;
    eyetrack)
        need "$logmap"
        python "$here/bids_eyetrack.py" --bids "$bids" --sub "$sub" --ses "$ses" --logmap "$logmap" \
            --metadata "$code/eyetracking_metadata.yml" ${EYE_SYNC_MSG:+--sync_msg "$EYE_SYNC_MSG"}
        ;;
    sidecars)
        python "$here/bids_sidecars.py" --bids "$bids" --sub "$sub" --ses "$ses"
        ;;
    validate)
        out=$code/validator/bids-validator_$(date +%Y%m%d_%H%M).txt
        mkdir -p "$(dirname "$out")"
        apptainer run --cleanenv --pwd /src -B "$bids":/data:ro \
            /bcbl/home/public/Gari/containers/bids-validator-2.4.1.sif /data --ignoreNiftiHeaders \
            > "$out" 2>&1 || true
        tail -n 40 "$out"; echo "full report: $out"
        ;;
    *) echo "unknown step $step"; usage ;;
    esac
done
