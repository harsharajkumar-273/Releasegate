#!/bin/sh
set -eu
: "BASELINE_SHA:?Trusted full baseline SHA required}"
: "CANDIDATE_SHA:?Full repair SHA required}"
case "$BASELINE_SHA:$CANDIDATE_SHA" in *[!0-9a-f:]*) exit 1;; esac
[ "${#BASELINE_SHA}" -eq 40 ] && [ "${#CANDIDATE_SHA}" -eq 40 ]
validation_temp=$(mktemp -d)
trap 'rm -rf "$validation_temp"' EXIT
mkdir "$validation_temp/baseline" "$validation_temp/candidate"
git archive "$BASELINE_SHA" | tar -x -C "$validation_temp/baseline"
git archive "$CANDIDATE_SHA" | tar -x -C "$validation_temp/candidate"
python3 scripts/validate_repair.py --backend docker --baseline "$validation_temp/baseline" --candidate "$validation_temp/candidate"
