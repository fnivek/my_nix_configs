# Packages built from this repo. The flake's `packages` output and the home-manager modules both
# import this file, so every host gets the exact same build pinned by flake.lock.
#
# A package takes one of two shapes here (CONTRIBUTING.md, "Two shapes in src/pkgs/default.nix"):
# - Just a Python package (gh-todoist-sync): one inline entry, `<name> = callPythonPackage ...`.
# - A Python package plus outputs built around it (i3-scripts): the Python package is bound in `let`
#   because it is used twice, once exported and once passed to the folder's default.nix, which
#   builds the extras (launchers, shell scripts) and is merged in with `//` at the end.
{ pkgs, pkgs-unstable }:
let
  # Builds a package.nix with the Python standard (python-package.nix). Every Python package comes
  # from one Python package set: nixpkgs-unstable, which carries todoist-api-python 4.x (Todoist API
  # v1), where 25.11 only has 2.x. `extra` passes inputs that should come from the system nixpkgs
  # instead (see gh below).
  callPythonPackage =
    path: extra:
    pkgs-unstable.callPackage path (
      {
        buildStandardPythonPackage = pkgs-unstable.callPackage ./python-package.nix { };
      }
      // extra
    );

  # Bound here, not inline, because the i3 extras below need the built package: the focus history
  # launcher starts this package's server.
  i3-scripts = callPythonPackage ./i3-scripts/package.nix { };
in
{
  # The Python package itself: workspace, focus_next, focus_history_server, ... (src/modules/i3.nix
  # binds keys to these).
  inherit i3-scripts;

  # Shape 1: only a Python package, so it is built inline and nothing else refers to it.
  gh-todoist-sync = callPythonPackage ./gh-todoist-sync/package.nix {
    # Same gh as programs.gh, so the CLI the tool calls is the one you log in with.
    inherit (pkgs) gh;
  };

  # The kev-dev command: creates and edits per-project dev shells (src/devshells). Same git as the
  # hosts. Not named kev-dev, which is the general dev shell's name: this package's own dev shell
  # would take it (flake.nix refuses that).
  kev-dev-cli = callPythonPackage ./kev-dev-cli/package.nix {
    inherit (pkgs) git;
  };
}
# Shape 2: the outputs built around i3-scripts that are not the Python package
# (focus-history-server-launch, toggle-touchpad, toggle-displays).
// import ./i3-scripts { inherit pkgs i3-scripts; }
