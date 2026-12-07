# NixOS: the i3 system keys work on the lock screen and the login screen. Super+Z, then r reboots,
# s suspends and Shift+s powers off (src/pkgs/lockscreen-power-keys/README.md).
#
# The daemon reads every keyboard, so it is kept small: its own user in the input group (not
# root), a polkit rule that lets only that user ask logind to suspend, reboot or power off, and a
# sandbox with no network, no writable file system and no capabilities.
{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:
let
  name = "lockscreen-power-keys";
  package = inputs.self.packages.${pkgs.stdenv.hostPlatform.system}.${name};
  # logind's actions, with the -multiple-sessions forms: the daemon has no session, so the
  # desktop's session always counts as another user's.
  actions =
    lib.concatMap
      (action: [
        "org.freedesktop.login1.${action}"
        "org.freedesktop.login1.${action}-multiple-sessions"
      ])
      [
        "suspend"
        "reboot"
        "power-off"
      ];
in
{
  users.users.${name} = {
    isSystemUser = true;
    group = name;
    description = "Lock screen power keys";
  };
  users.groups.${name} = { };

  security.polkit = {
    enable = true;
    extraConfig = ''
      // ${name}: suspend, reboot and power off, nothing else (src/modules/${name}.nix).
      polkit.addRule(function (action, subject) {
        if (subject.user == "${name}" && ${builtins.toJSON actions}.indexOf(action.id) >= 0) {
          return polkit.Result.YES;
        }
      });
    '';
  };

  systemd.services.${name} = {
    description = "Super+Z then r, s or Shift+s on the lock screen";
    wantedBy = [ "multi-user.target" ];
    # loginctl and systemctl from the running systemd.
    path = [ config.systemd.package ];
    serviceConfig = {
      ExecStart = "${lib.getExe package} --locker i3lock";
      User = name;
      Group = name;
      SupplementaryGroups = [ "input" ];
      Restart = "always";
      RestartSec = 2;

      # Only input devices, read only.
      DevicePolicy = "closed";
      DeviceAllow = [ "char-input r" ];
      # No network: D-Bus to logind is a Unix socket.
      PrivateNetwork = true;
      IPAddressDeny = "any";
      RestrictAddressFamilies = [ "AF_UNIX" ];
      # No privileges and nothing writable. /proc stays visible: the lock check looks for i3lock.
      CapabilityBoundingSet = "";
      AmbientCapabilities = "";
      NoNewPrivileges = true;
      ProtectSystem = "strict";
      ProtectHome = true;
      PrivateTmp = true;
      ProtectKernelTunables = true;
      ProtectKernelModules = true;
      ProtectKernelLogs = true;
      ProtectControlGroups = true;
      ProtectClock = true;
      ProtectHostname = true;
      RestrictNamespaces = true;
      RestrictRealtime = true;
      RestrictSUIDSGID = true;
      LockPersonality = true;
      MemoryDenyWriteExecute = true;
      SystemCallArchitectures = "native";
      SystemCallFilter = [
        "@system-service"
        "~@privileged"
        "~@resources"
      ];
      UMask = "0077";
    };
  };
}
