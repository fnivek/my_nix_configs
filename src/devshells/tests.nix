# Checks for the dev shell mechanism, run by `nix flake check` and CI.
{
  pkgs,
  mkKevShell,
  mkDevcontainerShell,
  mkMoveItProShell,
  kev-dev,
}:
let
  shell = mkKevShell {
    name = "generation-test";
    languages = [
      "python"
      "nix"
    ];
    helix.config.editor.rulers = [ 80 ];
  };
  devcontainerShell = mkDevcontainerShell {
    name = "devcontainer-test";
    image = "debian:bookworm-slim";
    prefix = "dct";
    languages = [ "bash" ];
  };
  moveItProShell = mkMoveItProShell {
    name = "moveit-pro-test";
    image = "moveit-pro-overlay-dev:test";
    username = "tester";
  };
  hookFile = s: pkgs.writeText "${s.name}-hook" s.shellHook;
in
{
  # Entering a shell in a repo subfolder writes the merged .helix/ files and the devcontainer.json
  # there, and excludes exactly those paths locally, once.
  devshell-generates-files =
    pkgs.runCommand "devshell-generates-files"
      {
        nativeBuildInputs = [
          pkgs.git
          pkgs.jq
        ];
      }
      ''
        fail() { echo "FAIL: $1"; exit 1; }
        git init -q repo
        mkdir -p repo/sub && cd repo/sub

        . ${hookFile shell}
        . ${hookFile shell}
        grep -qx 'rulers = \[80\]' .helix/config.toml || fail "shell override not merged"
        grep -q 'theme = "catppuccin_mocha"' .helix/config.toml || fail "defaults missing"
        grep -q 'language-servers = \["pylsp", "ruff"\]' .helix/languages.toml || fail "python module missing"
        grep -q 'formatter' .helix/languages.toml || fail "nix module missing"
        [ "$(grep -cx '/sub/.helix/config.toml' ../.git/info/exclude)" = 1 ] || fail "exclude not added once"
        grep -qx '/sub/.envrc' ../.git/info/exclude || fail ".envrc not excluded"
        [ -z "$(git status --porcelain)" ] || fail "generated files show in git status"
        [ ! -e ../.gitignore ] || fail "the shared .gitignore was touched"

        . ${hookFile devcontainerShell}
        jq -e '.image == "debian:bookworm-slim"' .devcontainer/devcontainer.json >/dev/null || fail "image"
        jq -e '.customizations.vscode.extensions == ["timonwong.shellcheck"]' \
          .devcontainer/devcontainer.json >/dev/null || fail "language extensions"
        ! grep -q /nix/store .devcontainer/devcontainer.json || fail "json has store paths"
        [ -z "$(git status --porcelain)" ] || fail "devcontainer files show in git status"
        touch $out
      '';

  # A MoveIt Pro shell mounts the workspace where moveit_pro does, formats C++ through clangd (the
  # workspace's .clang-format) rather than ament's uncrustify, and keeps both the clangd extension
  # and its languages' extensions in a store-path-free json. mp-build passes --symlink-install
  # itself.
  moveit-pro-shell =
    let
      json = moveItProShell.devcontainerJson;
      inherit (json.customizations.vscode) extensions;
      cpp = pkgs.lib.findFirst (
        language: language.name == "cpp"
      ) { } moveItProShell.helixConfig.languages.language;
    in
    assert json.workspaceFolder == "/home/tester/user_ws";
    assert json.remoteUser == "tester";
    assert builtins.elem "llvm-vs-code-extensions.vscode-clangd" extensions;
    assert builtins.elem "ms-python.python" extensions;
    assert cpp.auto-format && !(cpp ? formatter);
    pkgs.runCommand "moveit-pro-shell"
      {
        json = builtins.toJSON json;
        inherit (moveItProShell) nativeBuildInputs;
      }
      ''
        ! grep -q /nix/store <<< "$json" || { echo "FAIL: json has store paths"; exit 1; }
        # Same paths as `moveit_pro build`, whatever the image's colcon defaults say.
        grep -q -- '--symlink-install' "$(command -v mp-build)" \
          || { echo "FAIL: mp-build does not pass --symlink-install"; exit 1; }
        touch $out
      '';

  # An unknown language is an evaluation error, not a shell without it.
  devshell-rejects-unknown-language =
    let
      result =
        builtins.tryEval
          (mkKevShell {
            name = "bad";
            languages = [ "cobol" ];
          }).drvPath;
    in
    assert !result.success;
    pkgs.runCommand "devshell-rejects-unknown-language" { } "touch $out";

  # The cpp module formats to ROS 2 style: open braces on functions, cuddled on if, `char * c`,
  # 2-space indent, braces added to a bare if.
  cpp-formats-ros-style =
    pkgs.runCommand "cpp-formats-ros-style" { inherit (kev-dev) nativeBuildInputs buildInputs; }
      ''
        printf '%s\n' \
          'int main(int argc, char* argv[]) {' \
          '    if (argc > 1) return 1;' \
          '    return 0;' \
          '}' | ros-format-cpp > formatted.cpp
        printf '%s\n' \
          'int main(int argc, char * argv[])' \
          '{' \
          '  if (argc > 1) {return 1;}' \
          '  return 0;' \
          '}' > expected.cpp
        diff -u expected.cpp formatted.cpp
        cpplint --version >/dev/null
        cppcheck --version >/dev/null
        touch $out
      '';

  # The base shell's main tools start. A build alone would not catch a broken wrapper.
  kev-dev-tools =
    pkgs.runCommand "kev-dev-tools" { inherit (kev-dev) nativeBuildInputs buildInputs; }
      ''
        hx --version
        task --version
        ruff --version
        pylsp --version
        nixfmt --version
        python -c "import pytest, mypy"
        command -v kevdev-refresh
        touch $out
      '';

  # The work languages' tools start, and kev-dev's hx carries the SystemRDL grammar Helix lacks: in
  # its runtime, at tree-sitter ABI 14 (Helix 25.07 silently skips ABI 15), with highlights.
  work-languages =
    pkgs.runCommand "work-languages"
      {
        inherit (kev-dev) nativeBuildInputs buildInputs;
        inherit (kev-dev.helixPackage) runtime;
      }
      ''
        fail() { echo "FAIL: $1"; exit 1; }
        command -v systemrdl-lsp >/dev/null || fail "systemrdl-lsp missing"
        command -v tclsp >/dev/null || fail "tclsp missing"
        tclint --version >/dev/null
        rust-analyzer --version
        cargo --version
        grep -q "$runtime" "$(command -v hx)" || fail "hx does not use the extended runtime"
        [ -e "$runtime/grammars/systemrdl.so" ] || fail "no systemrdl grammar"
        [ -e "$runtime/grammars/rust.so" ] || fail "Helix's own grammars missing"
        [ -s "$runtime/queries/systemrdl/highlights.scm" ] || fail "no systemrdl highlights"
        abi=$(python3 -c '
        import ctypes, sys
        lib = ctypes.CDLL(sys.argv[1])
        lib.tree_sitter_systemrdl.restype = ctypes.c_void_p
        print(ctypes.c_uint32.from_address(lib.tree_sitter_systemrdl()).value)
        ' "$runtime/grammars/systemrdl.so")
        [ "$abi" = 14 ] || fail "systemrdl grammar is ABI $abi, Helix 25.07 loads up to 14"
        touch $out
      '';
}
