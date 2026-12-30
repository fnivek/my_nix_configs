# The extra arguments for mixed.toml's shell. Values here win.
{ pkgs, ... }:
{
  MIXED = "from-nix";
  packages = [ pkgs.ripgrep ];
}
