# Rust: rust-analyzer (LSP), rustfmt and clippy. Helix has the grammar and uses rust-analyzer for
# Rust already. cargo and rustc come from the project's environment (its own toolchain), or from
# kev-dev's for work outside a project.
{ pkgs, ... }:
{
  packages = [
    pkgs.rust-analyzer
    pkgs.rustfmt
    pkgs.clippy
  ];
  vscodeExtensions = [ "rust-lang.rust-analyzer" ];
}
