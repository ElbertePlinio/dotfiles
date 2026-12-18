#!/usr/bin/env bash
set -euo pipefail
base=$(cd "$(dirname "$0")/../dot_local/bin" && pwd)
export HOME
HOME=$(mktemp -d)
trap 'rm -rf -- "$HOME"' EXIT
cd "$HOME"
export DEVLOOP_CACHE="$HOME/cache" DEVLOOP_STATE="$HOME/state"
export DEVLOOP_SHA=0123456789abcdef0123456789abcdef01234567
mkdir -p cache state .local/lib/brontes brontes/bin tools
touch .local/lib/brontes/.devloop-package
printf '#!/bin/sh\necho 1.0.0-nightly.01234567\n' > brontes/bin/brontes-lab
cp brontes/bin/brontes-lab brontes/bin/brontes
printf '#!/bin/sh\necho brontes-viewer 1.0.0-nightly.01234567\n' > brontes/bin/brontes-viewer
chmod +x brontes/bin/*
tar -czf cache/brontes-bundle-linux-x86_64.tar.gz brontes
for _ in 1 2 3; do
  "$base/executable_devloop-desktop" pickforge
  [[ -L .local/lib/brontes && -d $(cat state/previous) ]]
  "$base/executable_devloop-prune" pickforge ""
  [[ -x .local/lib/brontes/bin/brontes && -d $(cat state/previous) ]]
done
last=$(readlink .local/lib/brontes)
if DEVLOOP_SHA=ffff456789abcdef0123456789abcdef01234567 "$base/executable_devloop-desktop" pickforge; then exit 1; fi
[[ $(readlink .local/lib/brontes) == "$last" ]]

# Fake only the application and process inventory, using the actual launch lock.
printf '#!/bin/sh\nexit 1\n' > tools/pgrep
chmod +x tools/pgrep
export PATH="$HOME/tools:$PATH"
bundle=app/build/linux/x64/release/bundle
mkdir -p "$bundle/lib"
touch "$bundle/lib/libapp.so"
cat > "$bundle/pickdeck" <<'APP'
#!/bin/bash
set -eu
if flock -n "$HOME/.local/share/devloop/panteao-linux/profile.lock" true; then exit 9; fi
# The launcher holds the profile lock, not the app or its external tools.
[[ ! -e /proc/$$/fd/9 ]] || exit 10
echo "$PANTEAO_NIGHTLY_RUN $XDG_DATA_HOME $#" >> "$HOME/log"
if [[ ${PANTEAO_NIGHTLY_FAILED:-} ]]; then exit 0; fi
"$installer" panteao-linux
exit 75
APP
chmod +x "$bundle/pickdeck"
export installer="$base/executable_devloop-desktop"
for result in 0 1; do
  : > log
  cp "$bundle/pickdeck" source
  "$installer" panteao-linux
  # shellcheck disable=SC2016  # Variables belong to the new app process.
  printf '#!/bin/bash\necho "$PANTEAO_NIGHTLY_RUN $XDG_DATA_HOME $#" >> "$HOME/log"\nexit %s\n' "$result" > "$bundle/pickdeck"
  "$base/executable_panteao-nightly" once
  [[ $(wc -l <log) == $((2 + result)) ]]
  [[ $(cut -d' ' -f1-2 log | sort -u | wc -l) == 1 ]]
  [[ $(head -1 log) == *" 1" && $(tail -1 log) == *" 0" ]]
  cp source "$bundle/pickdeck"
done
