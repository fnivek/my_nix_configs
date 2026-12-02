# JSON, HTML and CSS: the language servers extracted from VS Code.
{ pkgs, ... }:
{
  packages = with pkgs; [
    vscode-langservers-extracted
    vscode-json-languageserver
  ];
}
