#!/usr/bin/env bash
# Run the real installer with a private HOME, systemd stub and simulated daemon.
set -euo pipefail
installer="$(dirname "$0")/../dot_local/bin/executable_devloop-binary"
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
mkdir "$root/tools"
cat > "$root/tools/systemctl" <<'UNIT'
#!/usr/bin/env bash
echo "$2" >> "$HOME/actions"
case $2 in
  is-active) [[ $scenario != stopped ]] ;;
  show) echo 54321 ;;
  is-failed) [[ $scenario == crash ]] ;;
  try-restart|start) touch "$HOME/switched" ;;
  reset-failed) ;;
  *) exit 1 ;;
esac
UNIT
cat > "$root/tools/timeout" <<'TIMEOUT'
#!/usr/bin/env bash
if [[ $1 == 10 ]]; then "$2" watch; exit 124; fi
if [[ $1 == 600 ]]; then
  [[ $2 == tail && $3 == --pid=54321 && -e $HOME/queued && $scenario != busy ]] || exit 124
  touch "$HOME/switched"
  exit 0
fi
exec /usr/bin/timeout "$@"
TIMEOUT
printf '#!/bin/sh\nexit 0\n' > "$root/tools/sleep"
chmod +x "$root/tools/"*
export CARGO_TARGET_DIR="$root/target" DEVLOOP_SHA=0123456789abcdef
mkdir -p "$CARGO_TARGET_DIR/release"
cat > "$CARGO_TARGET_DIR/release/lalia" <<'APP'
#!/usr/bin/env bash
case $1 in
  --version) exit 0 ;;
  status)
    if [[ -e $HOME/switched ]]; then
      [[ $scenario != crash && $scenario != hung ]] || exit 1
      if [[ $scenario == mismatch ]]; then
        echo '{"state":"listening","commit":"old","restart_if_replaced":true}'
      else
        echo '{"state":"idle","commit":"0123456789"}'
      fi
    elif [[ $scenario == legacy-busy ]]; then
      echo '{"state":"thinking"}'
    elif [[ $scenario == legacy-* ]]; then
      echo '{"state":"idle"}'
    else
      echo '{"state":"listening","restart_if_replaced":true}'
    fi ;;
  watch)
    echo '{"state":"idle"}'
    if [[ $scenario == legacy-race ]]; then echo '{"state":"listening"}'; fi ;;
  restart-if-replaced)
    [[ $scenario != reject ]] || exit 1
    if [[ -e $HOME/switched ]]; then touch "$HOME/rollback-request"; fi
    touch "$HOME/queued" ;;
  *) exit 1 ;;
esac
APP
chmod +x "$CARGO_TARGET_DIR/release/lalia"
for scenario in active busy reject crash hung mismatch stopped legacy-busy legacy-race legacy-idle; do
  export scenario HOME="$root/$scenario"
  export DEVLOOP_STATE="$HOME/state"
  mkdir -p "$HOME/.local/bin"
  app=$HOME/.local/bin/lalia
  printf '#!/bin/sh\nexit 0\n' > "$app"
  chmod +x "$app"
  rc=0
  PATH="$root/tools:$HOME/.local/bin:/usr/bin" bash "$installer" lalia || rc=$?
  case $scenario in
    active) [[ $rc == 0 && -e $HOME/queued && -e $HOME/switched ]] ;;
    stopped) [[ $rc == 0 && ! -e $HOME/queued && ! -e $HOME/switched ]] ;;
    legacy-idle) [[ $rc == 0 && -e $HOME/switched ]] ;;
    mismatch) [[ $rc == 1 && -e $HOME/rollback-request ]] ;;
    hung) [[ $rc == 1 ]] && grep -qx try-restart "$HOME/actions" || exit 1 ;;
    crash) [[ $rc == 1 ]] && grep -qx start "$HOME/actions" || exit 1 ;;
    *) [[ $rc == 75 && ! -e $HOME/switched ]] ;;
  esac
  if [[ $scenario != legacy-idle && $scenario != hung ]] && grep -q restart "$HOME/actions"; then exit 1; fi
  if [[ $rc == 0 ]]; then
    cmp "$app" "$CARGO_TARGET_DIR/release/lalia"
  else
    cmp "$app" "$DEVLOOP_STATE/backup/lalia"
  fi
  echo "ok $scenario"
done
