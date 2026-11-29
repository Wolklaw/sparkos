#!/usr/bin/env bash
# Copies the shared Spark modules into one app's package, so the app stays self-contained.
#
#   vendor.sh <app folder>           copy, then check
#   vendor.sh --check <app folder>   only check
#
# The app lists what it uses in <app folder>/common.txt, one file name per line (lang.py,
# widgets_base.py). Each is copied from files/spark-common/ into the app's package folder (the
# one folder named spark*/ with an __init__.py). The copies are generated and git-ignored; the
# only source is files/spark-common/. A listed file that is missing, or empty, is an error:
# a missing module only shows up when the app starts, so it is better to stop here.
set -euo pipefail
common=$(cd "$(dirname "$0")" && pwd)
check_only=0
if [ "${1:-}" = "--check" ]; then check_only=1; shift; fi
app=${1:?usage: vendor.sh [--check] <app folder>}
list="$app/common.txt"
[ -f "$list" ] || exit 0
pkg=
for d in "$app"/spark*/; do
  if [ -f "$d/__init__.py" ]; then pkg=${d%/}; break; fi
done
[ -n "$pkg" ] || { echo "vendor: no package folder in $app" >&2; exit 1; }
rc=0
while IFS= read -r name || [ -n "$name" ]; do
  name=${name%%#*}; name=${name// /}
  [ -n "$name" ] || continue
  if [ "$check_only" = 0 ]; then
    [ -f "$common/$name" ] || { echo "vendor: files/spark-common/$name does not exist" >&2; exit 1; }
    # already identical (vendored before a read-only mount, or a second run): nothing to write
    cmp -s "$common/$name" "$pkg/$name" || cp "$common/$name" "$pkg/$name"
  fi
  if [ ! -s "$pkg/$name" ]; then echo "vendor: $pkg/$name is missing or empty" >&2; rc=1; fi
done < "$list"
exit $rc
