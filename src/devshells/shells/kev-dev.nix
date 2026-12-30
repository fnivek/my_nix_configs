# Kevin's base dev environment, for any project: every language.
{
  pkgs,
  mkKevShell,
  languageModules,
  ...
}:
mkKevShell {
  name = "kev-dev";
  languages = builtins.attrNames languageModules;
  packages = [
    (import ../lib/python-tools.nix pkgs)
    # A Rust toolchain for work outside a project (a project brings its own).
    pkgs.cargo
    pkgs.rustc
  ];
  # rust-analyzer finds the standard library's source here.
  RUST_SRC_PATH = "${pkgs.rustPlatform.rustLibSrc}";
}
