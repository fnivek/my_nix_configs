# Packages built from this repo. The flake's `packages` output and the home-manager modules both
# import this file, so every host gets the exact same build pinned by flake.lock.
{ pkgs, pkgs-unstable }:
let
  # Every Python package is built from one Python package set and one standard (python-package.nix).
  # nixpkgs-unstable carries todoist-api-python 4.x (Todoist API v1). 25.11 only has 2.x.
  callPythonPackage =
    path: extra:
    pkgs-unstable.callPackage path (
      {
        buildStandardPythonPackage = pkgs-unstable.callPackage ./python-package.nix { };
      }
      // extra
    );
  i3-scripts = callPythonPackage ./i3-scripts/package.nix { };
in
{
  inherit i3-scripts;
  gh-todoist-sync = callPythonPackage ./gh-todoist-sync/package.nix {
    # Same gh as programs.gh, so the CLI the tool calls is the one you log in with.
    inherit (pkgs) gh;
  };
}
// import ./i3-scripts { inherit pkgs i3-scripts; }
