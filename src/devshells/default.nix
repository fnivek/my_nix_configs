# Project dev shells. Every dev shell in this repo is built here, by one mechanism:
#
#   mkKevShell           a project shell: base tools + language modules + generated .helix/
#   mkDevcontainerShell  the same, with the toolchain in a team dev container
#   mkRos2Shell          a devcontainer shell for a ROS 2 workspace
#   mkMoveItProShell     a devcontainer shell for a MoveIt Pro workspace
#
# Extend without editing the mechanism: a new language is a new file in languages/ (found on its
# own), a new kind of shell is a new file in lib/ built on mkKevShell or mkDevcontainerShell, and a
# new shell is one entry in shells.nix (or in flake.nix, for a shell around a package or tool).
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
  shells = import ./shells.nix {
    inherit
      pkgs
      mkKevShell
      mkDevcontainerShell
      languageModules
      ;
  };
in
{
  inherit
    pkgs
    mkKevShell
    mkDevcontainerShell
    mkRos2Shell
    mkMoveItProShell
    languageModules
    ;
  inherit shells;
  checks = import ./tests.nix {
    inherit
      pkgs
      mkKevShell
      mkDevcontainerShell
      mkMoveItProShell
      ;
    inherit (shells) kev-dev;
  };
}
