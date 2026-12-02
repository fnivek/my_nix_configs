# YAML (and GitHub workflows): yaml-language-server, actionlint.
{ pkgs, ... }:
{
  packages = with pkgs; [
    yaml-language-server
    actionlint
  ];
  vscodeExtensions = [ "redhat.vscode-yaml" ];
}
