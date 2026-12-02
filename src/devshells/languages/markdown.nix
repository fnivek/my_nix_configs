# Markdown: marksman and markdown-oxide (links, references), rumdl (lint).
{ pkgs, ... }:
{
  packages = with pkgs; [
    marksman
    markdown-oxide
    rumdl
  ];
  vscodeExtensions = [ "DavidAnson.vscode-markdownlint" ];
}
