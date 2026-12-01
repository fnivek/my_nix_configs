# shellcheck shell=bash
# Shared helpers for the i3 scripts' tests, sourced by each tests/*.sh.
# Tests wait on state (a socket, a window in the history) instead of fixed sleeps, so a slow machine is slower,
# not flaky.

# wait_for <seconds> <command...>: reruns the command every 0.1 s until it succeeds. Fails after <seconds>.
wait_for() {
  local deadline=$((SECONDS + $1))
  shift
  until "$@" >/dev/null 2>&1; do
    [ "$SECONDS" -lt "$deadline" ] || return 1
    sleep 0.1
  done
}

# start_i3 <dir>: starts i3 with an empty config on its own IPC socket and returns once it answers. I3SOCK points
# at that socket, so i3-msg and the scripts under test use this i3, never the i3 of a session the tests run from
# (i3 exports I3SOCK to every program it starts, and both i3-msg and i3ipc prefer it to the X display).
start_i3() {
  export I3SOCK="$1/i3.sock"
  echo "ipc-socket $I3SOCK" >"$1/i3.conf"
  i3 -c "$1/i3.conf" >/dev/null 2>&1 &
  test_i3=$!
  wait_for 10 i3-msg -t get_version || {
    echo "FAIL: i3 did not start"
    exit 1
  }
}

# stop_i3: stops the i3 that start_i3 started, by its PID, so it can never reach another i3.
stop_i3() {
  if [ -n "${test_i3:-}" ]; then
    kill "$test_i3" 2>/dev/null || true
    wait "$test_i3" 2>/dev/null || true
  fi
}
