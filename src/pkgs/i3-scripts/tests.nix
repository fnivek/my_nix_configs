# Checks for the i3 scripts, run by `nix flake check` and CI.
{ pkgs }:
let
  # Stands in for the real server, which needs a running i3. Records its PID on start and
  # stops its sleep when stopped.
  stub-server = pkgs.writeShellScriptBin "focus_history_server" ''
    echo "$$" >>"$XDG_RUNTIME_DIR/started"
    trap 'kill $!; exit' TERM
    sleep 300 &
    wait
  '';
  launch = import ./focus-history-server-launch.nix {
    inherit pkgs;
    server = stub-server;
  };
in
{
  # A second launch stops the first server and leaves only the new one running.
  focus-history-server-launch-replaces-running =
    pkgs.runCommand "focus-history-server-launch-replaces-running" { }
      ''
        export XDG_RUNTIME_DIR="$PWD"
        started="$XDG_RUNTIME_DIR/started"
        touch "$started"

        # True while the process exists and is not a zombie waiting to be reaped.
        running() { [ -e "/proc/$1" ] && ! grep -q '^[0-9]* (.*) Z' "/proc/$1/stat"; }
        wait_for_starts() {
          for _ in $(seq 50); do
            [ "$(wc -l <"$started")" -ge "$1" ] && return 0
            sleep 0.1
          done
          echo "FAIL: $1 server(s) never started"
          exit 1
        }
        fail() {
          echo "FAIL: $1"
          kill -15 "$first" "$second" 2>/dev/null || true
          exit 1
        }

        ${launch}/bin/focus_history_server_launch &
        wait_for_starts 1
        ${launch}/bin/focus_history_server_launch &
        wait_for_starts 2
        first="$(sed -n 1p "$started")"
        second="$(sed -n 2p "$started")"

        for _ in $(seq 50); do
          running "$first" || break
          sleep 0.1
        done
        running "$first" && fail "first server still running"
        running "$second" || fail "second server not running"

        kill -15 "$second"
        touch "$out"
      '';
}
