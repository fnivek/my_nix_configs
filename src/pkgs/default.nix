# Packages built from this repo. The flake's `packages` output and the home-manager modules both
# import this file, so every host gets the exact same build pinned by flake.lock.
{ pkgs, pkgs-unstable }:
{
  # nixpkgs-unstable carries todoist-api-python 4.x (Todoist API v1). 25.11 only has 2.x.
  gh-todoist-sync = pkgs-unstable.python3Packages.callPackage ./gh-todoist-sync/package.nix {
    # Same gh as programs.gh, so the CLI the tool calls is the one you log in with.
    inherit (pkgs) gh;
  };
}
