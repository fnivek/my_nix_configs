# TOML: taplo and tombi.
{ pkgs, ... }:
{
  packages = with pkgs; [
    taplo
    tombi
  ];
  vscodeExtensions = [ "tamasfe.even-better-toml" ];
}
