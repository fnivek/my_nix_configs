# SystemRDL (register maps): systemrdl-lsp and tree-sitter highlighting. systemrdl-lsp is the only
# SystemRDL language server (diagnostics, hover, go to definition, completion, outline). Neither it
# nor a SystemRDL grammar is in nixpkgs or Helix, so both are built here, and `helixRuntime` adds the
# grammar and its highlight queries to Helix (see ../lib/helix.nix).
{ pkgs, ... }:
let
  inherit (pkgs) lib python3Packages;

  lsp = python3Packages.buildPythonApplication rec {
    pname = "systemrdl-lsp";
    version = "0.23.1";
    pyproject = true;
    src = pkgs.fetchPypi {
      pname = "systemrdl_lsp"; # the sdist uses the underscore name
      inherit version;
      hash = "sha256-klT9UOInmU9V/I0YIh5euykgfroI8qQqD851fRE3lMI=";
    };
    build-system = [ python3Packages.hatchling ];
    dependencies = with python3Packages; [
      lsprotocol
      pygls
      systemrdl-compiler
    ];
    nativeCheckInputs = with python3Packages; [
      pytestCheckHook
      pytest-asyncio
    ];
    # The thread-pool and process-pool tests hang in the Nix build (no progress, idle CPU).
    disabledTestPaths = [
      "tests/test_perf_t2.py"
      "tests/test_perf_t3.py"
    ];
    # Reads a schema from the upstream monorepo, which the sdist does not ship.
    disabledTests = [ "test_generated_types_match_schema" ];
    pythonImportsCheck = [ "systemrdl_lsp" ];
    meta.mainProgram = "systemrdl-lsp";
  };

  grammar =
    (pkgs.tree-sitter.buildGrammar {
      language = "systemrdl";
      version = "2024-05-12";
      src = pkgs.fetchFromGitHub {
        owner = "SystemRDL";
        repo = "tree-sitter-systemrdl";
        rev = "2c27e329f7724e39f40439e68e22133e285a3e3b";
        hash = "sha256-zxK+GDsiTtso9/UINinQqTBa1og1K17cTodYbDzAeLg=";
      };
      generate = true; # the repo has no generated parser.c
    }).overrideAttrs
      {
        # Helix 25.07 loads grammars up to ABI 14. nixpkgs' tree-sitter generates ABI 15 by default,
        # which Helix skips without an error.
        preBuild = "tree-sitter generate --abi 14";
      };
in
{
  packages = [ lsp ];

  # The upstream grammar has no queries, so the highlights are this repo's (Helix capture names).
  helixRuntime = pkgs.runCommand "helix-runtime-systemrdl" { } ''
    mkdir -p $out/grammars $out/queries/systemrdl
    ln -s ${grammar}/parser $out/grammars/systemrdl.so
    cp ${./systemrdl-highlights.scm} $out/queries/systemrdl/highlights.scm
  '';

  helix.languages = {
    language = [
      {
        name = "systemrdl";
        scope = "source.systemrdl";
        file-types = [ "rdl" ];
        comment-token = "//";
        block-comment-tokens = {
          start = "/*";
          end = "*/";
        };
        indent = {
          tab-width = 4;
          unit = "    ";
        };
        language-servers = [ "systemrdl-lsp" ];
      }
    ];
    # A store path, so Helix inside a dev container finds it too (through the /nix mount).
    language-server.systemrdl-lsp.command = lib.getExe lsp;
  };
  vscodeExtensions = [ "seimei-d.systemrdl-pro" ];
}
