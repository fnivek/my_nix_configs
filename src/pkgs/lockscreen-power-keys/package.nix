# Built by the repo's Python standard (../python-package.nix). Only what is specific to this package
# is here.
{
  buildStandardPythonPackage,
  python3Packages,
}:
buildStandardPythonPackage {
  src = ./.;

  dependencies = with python3Packages; [ evdev ];

  # loginctl and systemctl are not pinned: they must be the running systemd's own, so the NixOS
  # module (src/modules/lockscreen-power-keys.nix) puts the host's systemd on the service's PATH.
  meta.mainProgram = "lockscreen-power-keys";
}
