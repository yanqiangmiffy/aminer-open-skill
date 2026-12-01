#!/bin/bash
# Run the skill's rule stage (extract_references.py) on every corpus paper and score it against the .bbl ground truth.
# Usage: run_rule_stage.sh <skill_dir> <tag>
S=${EVAL_DIR:?set EVAL_DIR to the evaluation working directory}
SKILL=$1
TAG=$2
OUT=$S/runs/rule_$TAG
mkdir -p "$OUT"
for d in "$S"/corpus/*/; do
  id=$(basename "$d")
  start=$(python3 -c 'import time; print(time.time())')
  python3 -I "$SKILL/scripts/extract_references.py" "$d/paper.pdf" -o "$OUT/$id.raw.json" > "$OUT/$id.log" 2>&1
  end=$(python3 -c 'import time; print(time.time())')
  echo "$id $(python3 -c "print(round($end-$start,1))")" >> "$OUT/times.txt"
  if [ -f "$S/gt/$id.gt.json" ]; then
    python3 -I "$S/eval_scripts/score_refs.py" raw "$S/gt/$id.gt.json" "$OUT/$id.raw.json" --json "$OUT/$id.score.json" > /dev/null
  fi
done
echo done
