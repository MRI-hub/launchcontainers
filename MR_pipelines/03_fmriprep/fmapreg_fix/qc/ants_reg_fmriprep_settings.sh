#!/bin/bash
# usage: reg.sh FIXED MOVING FIXMASK MOVMASK OUTPREFIX INIT(com|id)
F=$1; M=$2; FM=$3; MM=$4; O=$5; INIT=$6
if [ "$INIT" = com ]; then I="[$F,$M,1]"; else printf '#Insight Transform File V1.0\n#Transform 0\nTransform: MatrixOffsetTransformBase_double_3_3\nParameters: 1 0 0 0 1 0 0 0 1 0 0 0\nFixedParameters: 0 0 0\n' > ${O}_id.txt; I=${O}_id.txt; fi
MASKS=""; [ "$FM" != none ] && MASKS="--masks [$FM,$MM]"
antsRegistration --dimensionality 3 --float 0 --collapse-output-transforms 1 --output $O --interpolation LanczosWindowedSinc \
 --winsorize-image-intensities [0.001,0.999] --use-histogram-matching 1 --initial-moving-transform $I \
 --transform Rigid[0.1] --metric Mattes[$F,$M,1,32,Random,0.25] --convergence [50,1e-07,5] --smoothing-sigmas 8.0mm --shrink-factors 2 $MASKS \
 --transform Rigid[0.1] --metric Mattes[$F,$M,1,32,Random,0.5] --convergence [20,1e-08,3] --smoothing-sigmas 2.0mm --shrink-factors 1 $MASKS >/dev/null 2>&1
cat ${O}0GenericAffine.mat >/dev/null 2>&1 && ConvertTransformFile 3 ${O}0GenericAffine.mat ${O}.txt >/dev/null 2>&1
grep Parameters: ${O}.txt | head -1
