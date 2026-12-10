# The devcontainer template: a container from a public image with Helix inside it. Copy it for a
# project whose toolchain lives in a team image. Commands: ex-up, exhx, exdock, ex-shell, ex-stop.
{ pkgs, mkDevcontainerShell, ... }:
mkDevcontainerShell {
  name = "example-devcontainer";
  image = "mcr.microsoft.com/devcontainers/base:debian";
  prefix = "ex";
  remoteUser = "vscode";
  languages = [
    "bash"
    "markdown"
  ];
  nixTools = [ pkgs.ripgrep ];
}
