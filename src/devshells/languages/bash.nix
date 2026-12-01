# Bash and sh: bash-language-server, which runs shellcheck on what it opens.
{ pkgs, ... }:
{
  packages = with pkgs; [
    bash-language-server
    shellcheck
  ];
  vscodeExtensions = [ "timonwong.shellcheck" ];
}
