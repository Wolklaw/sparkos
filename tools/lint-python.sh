#!/usr/bin/env bash
# Finds Python mistakes that only show up when that line runs: undefined names, a dictionary key
# written twice (the second silently wins) and syntax errors. Needs ruff on PATH.
set -euo pipefail
cd "$(dirname "$0")/.."

# *.py, plus the programs with no extension that start with a python shebang
list() {
  git ls-files -z | while IFS= read -r -d '' f; do
    [ -f "$f" ] || continue
    case "$f" in
      *.py) printf '%s\0' "$f" ;;
      *) if head -n 1 -- "$f" 2>/dev/null | tr -d '\0' | grep -qE '^#!.*python'; then printf '%s\0' "$f"; fi ;;
    esac
  done
}

list | xargs -0 ruff check --no-cache --isolated --select E9,F601,F602,F821,F822,F823
