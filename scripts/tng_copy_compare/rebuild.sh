#!/bin/sh
# Rebuild the TNG copy and coverage report from the live results/ folder.
# Run from the repo folder: sh scripts/tng_copy_compare/rebuild.sh
# Writes to results/tng-copy-compare/out/build-<date>/report.html.
# Set TNG_MASK_NAMES to a regex of the test customer's names to replace them with [name].
set -e
REPO=$(cd "$(dirname "$0")/../.." && pwd)
WORK="$REPO/results/tng-copy-compare/out/build-$(date +%Y-%m-%d)"
mkdir -p "$WORK"
cp "$REPO"/scripts/tng_copy_compare/*.py "$REPO"/scripts/tng_copy_compare/t.html "$WORK"/
cd "$WORK"
export TNG_RESULTS="$REPO/results" TNG_OUT="$WORK/report.html"
for s in m cov mk; do
  "$REPO/.venv/bin/python" -I -c "import sys;sys.path.insert(0,'.');exec(open('$s.py').read())" > "$s.log"
  echo "$s done, log in $WORK/$s.log"
done
echo "Report: $TNG_OUT"
