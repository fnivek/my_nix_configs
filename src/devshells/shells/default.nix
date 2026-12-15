# This repo's own environment (`nix develop` at the root): kev-dev plus what the repo's tasks use.
# The shell is named default because `nix develop` picks it. This folder is never imported as a
# whole (lib/load-shells.nix reads it file by file), so the file name is only the shell's name.
{
  pkgs,
  mkKevShell,
  languageModules,
  ...
}:
mkKevShell {
  name = "my-nix-configs";
  languages = builtins.attrNames languageModules;
  packages = [
    (import ../lib/python-tools.nix pkgs)
    pkgs.nixos-rebuild
  ];
}
