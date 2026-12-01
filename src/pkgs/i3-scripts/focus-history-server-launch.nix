# Starts the focus history server, first stopping the one this launcher started before, so
# only one ever runs (i3 runs it on every start and restart).
# `server` provides the `focus_history_server` command (a stub in tests.nix).
{ pkgs, server }:
pkgs.writeShellApplication {
  name = "focus_history_server_launch";
  runtimeInputs = [ server ];
  text = ''
    pidfile="''${XDG_RUNTIME_DIR:-/tmp}/focus_history_server.pid"

    # Stop the previous server. The command line check skips a PID the kernel has since
    # given to another process.
    if [ -r "$pidfile" ]; then
      pid="$(cat "$pidfile")"
      if grep -qs focus_history_server "/proc/$pid/cmdline"; then
        kill -15 "$pid" || true
      fi
    fi

    # exec keeps this PID, so the pidfile names the server itself.
    echo "$$" >"$pidfile"
    exec focus_history_server
  '';
}
