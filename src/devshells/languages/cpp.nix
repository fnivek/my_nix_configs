# C and C++: clangd (LSP, clang-tidy diagnostics) and clang-format. Both read the project's own
# .clangd, .clang-tidy and .clang-format, and its compile_commands.json.
{ pkgs, ... }:
{
  packages = with pkgs; [
    clang
    clang-tools
  ];
  vscodeExtensions = [ "llvm-vs-code-extensions.vscode-clangd" ];
}
