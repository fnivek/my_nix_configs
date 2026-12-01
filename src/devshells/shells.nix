# The general shells. Shells around one package or tool (a Python package, the VM) are made where
# that package is wired up, in flake.nix, from the same mkKevShell.
{
  pkgs,
  mkKevShell,
  mkDevcontainerShell,
  languageModules,
}:
let
  everyLanguage = builtins.attrNames languageModules;
  # Python's standard toolset (CONTRIBUTING.md), for work outside a package.
  python = pkgs.python3.withPackages (ps: [
    ps.pytest
    ps.pytest-cov
    ps.mypy
  ]);
in
{
  # Kevin's base dev environment, for any project: every language.
  kev-dev = mkKevShell {
    name = "kev-dev";
    languages = everyLanguage;
    packages = [ python ];
  };

  # This repo's own environment (`nix develop` at the root): kev-dev plus what the repo's tasks use.
  default = mkKevShell {
    name = "my-nix-configs";
    languages = everyLanguage;
    packages = [
      python
      pkgs.nixos-rebuild
    ];
  };

  # The devcontainer template: a container from a public image with Helix inside it. Copy it for a
  # project whose toolchain lives in a team image. Commands: ex-up, exhx, exdock, ex-shell, ex-stop.
  example-devcontainer = mkDevcontainerShell {
    name = "example-devcontainer";
    image = "mcr.microsoft.com/devcontainers/base:debian";
    prefix = "ex";
    remoteUser = "vscode";
    languages = [
      "bash"
      "markdown"
    ];
    nixTools = [ pkgs.ripgrep ];
  };
}
