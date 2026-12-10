# Checks for the dev shell mechanism, run by `nix flake check` and CI.
{
  pkgs,
  mkKevShell,
  mkDevcontainerShell,
  mkMoveItProShell,
  loadShells,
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

  # The shells folder loader, on fixtures (test-shells/).
  loaded = loadShells ./test-shells/good;
  containers = loadShells ./test-shells/containers;
  inputs = s: map (p: p.pname or p.name) (s.nativeBuildInputs ++ s.buildInputs);
  # tryEval sees that loading failed, not why: the messages are in lib/load-shells.nix.
  refused =
    dir:
    let
      result = builtins.tryEval (builtins.deepSeq (lib.mapAttrs (_: s: s.drvPath) (loadShells dir)) true);
    in
    !result.success;
  inherit (pkgs) lib;
in
{
  # A shells folder: a TOML shell, a TOML shell with a .nix whose values win, a hand-written shell,
  # and a typo'd key, unknown kind or unknown package refused.
  devshell-load-shells =
    assert
      builtins.attrNames loaded == [
        "data"
        "hand"
        "hooked"
        "mixed"
        "scripted"
      ];
    assert loaded.data.GREETING == "hi";
    assert builtins.elem "jq" (inputs loaded.data);
    assert builtins.elem "pyyaml" (inputs loaded.data);
    assert loaded.mixed.MIXED == "from-nix";
    assert builtins.elem "ripgrep" (inputs loaded.mixed);
    assert !(builtins.elem "jq" (inputs loaded.mixed));
    assert loaded.hand.HAND == "yes";
    assert refused ./test-shells/bad-key;
    assert refused ./test-shells/bad-kind;
    assert refused ./test-shells/bad-package;
    pkgs.runCommand "devshell-load-shells" { } "touch $out";

  # Container kinds from TOML: packages become tools inside the container and env its
  # containerEnv, each kind builds, and scripts run on the host.
  devshell-load-container-kinds =
    assert
      builtins.attrNames containers == [
        "arm"
        "box"
        "robot"
      ];
    pkgs.runCommand "devshell-load-container-kinds"
      {
        nativeBuildInputs = [
          pkgs.git
          pkgs.jq
        ];
        drvs = map (s: s.drvPath) (builtins.attrValues containers);
      }
      ''
        fail() { echo "FAIL: $1"; exit 1; }
        git init -q repo && cd repo
        menu=$(. ${hookFile containers.box})
        echo "$menu" | grep -q 'box-up  *Start' || fail "container commands not listed"
        echo "$menu" | grep -q 'refresh  *box-refresh' || fail "project command not listed"
        . ${hookFile containers.box} > /dev/null
        json=.devcontainer/devcontainer.json
        jq -e '.image == "debian:bookworm-slim"' $json >/dev/null || fail "image"
        jq -e '.containerEnv.IN_CONTAINER == "yes"' $json >/dev/null || fail "env not in containerEnv"
        grep -rq '${pkgs.jq}' ${
          lib.concatMapStringsSep " " toString (
            lib.filter (p: lib.hasPrefix "box" (p.name or "")) containers.box.nativeBuildInputs
          )
        } || fail "jq not a tool in the container"
        touch $out
      '';

  # A shell's hooks run in order each time it loads, in the shell itself (an export stays), and
  # are refused when not a list of commands or on a container kind.
  devshell-hooks =
    assert refused ./test-shells/bad-hooks-kind;
    assert refused ./test-shells/bad-hooks-type;
    pkgs.runCommand "devshell-hooks" { nativeBuildInputs = [ pkgs.git ]; } ''
      fail() { echo "FAIL: $1"; exit 1; }
      git init -q repo && cd repo
      . ${hookFile loaded.hooked} > /dev/null
      [ "$(cat hooks.txt)" = "$(printf 'one\ntwo')" ] || fail "hooks did not run in order: $(cat hooks.txt)"
      [ "''${HOOKED:-}" = yes ] || fail "a hook's export did not stay in the shell"
      touch $out
    '';

  # A shell's scripts run from the project root wherever they are called, stop at the first failing
  # step, and are listed on entry with their descriptions.
  devshell-scripts =
    pkgs.runCommand "devshell-scripts"
      { nativeBuildInputs = [ pkgs.git ] ++ loaded.scripted.scriptPackages; }
      ''
        fail() { echo "FAIL: $1"; exit 1; }
        git init -q repo && cd repo
        menu=$(. ${hookFile loaded.scripted})
        echo "$menu" | grep -q 'where  *Write the project root' || fail "description not listed"
        echo "$menu" | grep -q 'hello  *echo hi > hello.txt' || fail "command not listed"
        . ${hookFile loaded.scripted} > /dev/null
        mkdir -p deep/sub && cd deep/sub
        hello && where
        [ -f ../../hello.txt ] || fail "hello did not run from the root"
        [ "$(cat ../../where.txt)" = "$(cd ../.. && pwd)" ] || fail "where ran in $(cat ../../where.txt)"
        if broken; then fail "a failing step did not fail the command"; fi
        [ ! -e ../../never-made ] || fail "steps after a failure ran"
        touch $out
      '';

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
