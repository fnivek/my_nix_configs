# Nix: nil and nixd language servers, nixfmt formatting, statix for anti-patterns.
{ pkgs, ... }:
{
  packages = with pkgs; [
    nil
    nixd
    nixfmt
    statix
  ];
  helix.languages.language = [
    {
      name = "nix";
      language-servers = [
        "nil"
        "nixd"
      ];
      formatter.command = "nixfmt";
      auto-format = true;
    }
  ];
  vscodeExtensions = [ "jnoortheen.nix-ide" ];
}
