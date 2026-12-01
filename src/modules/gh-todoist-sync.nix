# Syncs GitHub Enterprise issues and pull requests into Todoist every 10 minutes.
# Secrets and mappings stay out of this repo: run `gh-todoist-sync setup` once on each machine.
# See src/pkgs/gh-todoist-sync/README.md.
{
  config,
  lib,
  pkgs,
  pkgs-unstable,
  ...
}:
let
  inherit ((import ../pkgs { inherit pkgs pkgs-unstable; })) gh-todoist-sync;
  configDir = "${config.xdg.configHome}/gh-todoist-sync";
in
{
  home.packages = [ gh-todoist-sync ];

  systemd.user = {
    services.gh-todoist-sync = {
      Unit = {
        Description = "Sync GitHub Enterprise issues and pull requests into Todoist";
        # Stay idle until `gh-todoist-sync setup` has run on this machine.
        ConditionPathExists = "${configDir}/config.toml";
        # A failed run (bad credentials, GitHub down, the mass-close brake) shows on the desktop.
        OnFailure = [ "gh-todoist-sync-failed.service" ];
      };
      Service = {
        Type = "oneshot";
        Environment = [ "GH_TODOIST_SYNC_CONFIG_DIR=${configDir}" ];
        ExecStart = "${lib.getExe gh-todoist-sync} sync";
      };
    };
    services.gh-todoist-sync-failed = {
      Unit.Description = "Notify that a gh-todoist-sync run failed";
      Service = {
        Type = "oneshot";
        ExecStart = lib.escapeShellArgs [
          (lib.getExe' pkgs.libnotify "notify-send")
          "--urgency=critical"
          "--app-name=gh-todoist-sync"
          "gh-todoist-sync failed"
          "See journalctl --user -u gh-todoist-sync"
        ];
      };
    };
    timers.gh-todoist-sync = {
      Unit.Description = "Run gh-todoist-sync every 10 minutes";
      Timer = {
        OnCalendar = "*:0/10";
        # Spread machines apart so they rarely sync at the same moment.
        RandomizedDelaySec = "2m";
        # Catch up once after suspend instead of waiting for the next slot.
        Persistent = true;
      };
      Install.WantedBy = [ "timers.target" ];
    };
  };
}
