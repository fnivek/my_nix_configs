# Project dev shells. Every dev shell in this repo is built here, by one mechanism:
#
#   mkKevShell           a project shell: base tools + language modules + generated .helix/
#   mkDevcontainerShell  the same, with the toolchain in a team dev container
#   mkRos2Shell          a devcontainer shell for a ROS 2 workspace
#   mkMoveItProShell     a devcontainer shell for a MoveIt Pro workspace
#
# Extend without editing the mechanism: a new language is a new file in languages/ (found on its
# own), a new kind of shell is a new file in lib/ built on mkKevShell or mkDevcontainerShell, and a
# new shell is a file in shells/ (or an entry in flake.nix, for a shell around a package or tool).
#
# pkgs is nixpkgs-unstable. pkgs-stable is the release nixpkgs, for tools unstable fails to build.
{ pkgs, pkgs-stable }:
let
  inherit (pkgs) lib;

  # Every languages/<name>.nix, by name.
  languageModules =
    lib.mapAttrs'
      (file: _: {
        name = lib.removeSuffix ".nix" file;
        value = import ./languages/${file} { inherit pkgs pkgs-stable; };
      })
      (
        lib.filterAttrs (file: type: type == "regular" && lib.hasSuffix ".nix" file) (
          builtins.readDir ./languages
        )
      );

  vscodeExtensionsFor =
    languages:
    lib.unique (
      lib.concatMap (language: languageModules.${language}.vscodeExtensions or [ ]) languages
    );

  # The Helix for a list of languages: nixpkgs' Helix plus the modules' extra grammars (lib/helix.nix).
  helixFor =
    languages:
    import ./lib/helix.nix { inherit pkgs; } (
      lib.concatMap (
        language:
        lib.optional (languageModules.${language} ? helixRuntime) languageModules.${language}.helixRuntime
      ) languages
    );

  merge = import ./lib/merge.nix { inherit lib; };
  kevdev-refresh = pkgs.callPackage ./pkgs/kevdev-refresh { };

  mkKevShell = import ./lib/mk-kev-shell.nix {
    inherit
      pkgs
      lib
      languageModules
      merge
      vscodeExtensionsFor
      helixFor
      ;
    base = import ./base.nix { inherit pkgs kevdev-refresh; };
    helixDefaults = import ./helix.nix;
    generatedFiles = import ./lib/generated-files.nix { inherit pkgs lib; };
  };
  mkDevcontainerShell = import ./lib/devcontainer.nix {
    inherit
      pkgs
      lib
      merge
      mkKevShell
      vscodeExtensionsFor
      helixFor
      ;
  };
  mkRos2Shell = import ./lib/ros2.nix {
    inherit
      pkgs
      lib
      merge
      mkDevcontainerShell
      ;
  };
  mkMoveItProShell = import ./lib/moveit-pro.nix {
    inherit
      pkgs
      lib
      merge
      mkDevcontainerShell
      vscodeExtensionsFor
      ;
  };
  # Builders by kind: the `kind` of a shell's TOML file.
  kinds = {
    kev = mkKevShell;
    devcontainer = mkDevcontainerShell;
    ros2 = mkRos2Shell;
    moveit-pro = mkMoveItProShell;
  };
  # Loads a folder of shells, one file or two per shell (lib/load-shells.nix).
  loadShells = import ./lib/load-shells.nix {
    inherit pkgs lib kinds;
    scope = {
      inherit
        pkgs
        lib
        mkKevShell
        mkDevcontainerShell
        mkRos2Shell
        mkMoveItProShell
        languageModules
        ;
    };
  };
  # The general shells. Shells around one package or tool (a Python package, the VM) are made in
  # flake.nix, from the same mkKevShell.
  shells = loadShells ./shells;
in
{
  inherit
    pkgs
    mkKevShell
    mkDevcontainerShell
    mkRos2Shell
    mkMoveItProShell
    languageModules
    loadShells
    ;
  inherit shells;
  checks = import ./tests.nix {
    inherit
      pkgs
      mkKevShell
      mkDevcontainerShell
      mkMoveItProShell
      loadShells
      ;
    inherit (shells) kev-dev;
  };
}
