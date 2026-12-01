# Dockerfiles: docker-language-server, hadolint (lint), dockerfmt.
{ pkgs, pkgs-stable, ... }:
{
  packages = [
    pkgs.docker-language-server
    # Unstable's hadolint fails to build: language-docker wants a newer `time` than its GHC has.
    # Move it back to unstable once that builds: issue #38.
    pkgs-stable.hadolint
    pkgs.dockerfmt
  ];
  vscodeExtensions = [ "ms-azuretools.vscode-docker" ];
}
