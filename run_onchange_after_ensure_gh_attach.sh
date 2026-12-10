#!/bin/sh
# Agents attach PR and issue evidence with `gh --attach`, which needs gh 2.99.0 or newer.
# Homebrew upgrades gh here. Other installs get a warning with the fix.
set -eu

min=2.99.0
current="$(gh --version 2>/dev/null | sed -n 's/^gh version \([0-9.]*\).*/\1/p')"
if [ -n "$current" ] && awk -v a="$current" -v b="$min" 'BEGIN { split(a, x, "."); split(b, y, "."); for (i = 1; i <= 3; i++) { if (x[i] + 0 != y[i] + 0) exit !(x[i] + 0 > y[i] + 0) } exit 0 }'; then
  exit 0
fi

if command -v brew >/dev/null 2>&1; then
  if brew list gh >/dev/null 2>&1; then brew upgrade gh; else brew install gh; fi
  exit 0
fi

printf 'warning: gh %s is older than %s, so `gh --attach` is unavailable. Update gh with your package manager.\n' "${current:-(missing)}" "$min" >&2
