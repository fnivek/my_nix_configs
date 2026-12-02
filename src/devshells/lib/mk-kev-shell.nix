# mkKevShell: a project dev shell. Every shell in this repo is one, so they share one definition.
#
# A shell is: the base tools (../base.nix), the chosen language modules (../languages/), the
# project's own environment (inputsFrom, e.g. a Python package's devShell), and generated, locally
# git-excluded .helix/ files (../helix.nix defaults, then each language's settings, then the
# shell's own `helix` overrides).
{
  pkgs,
  lib,
  base,
  languageModules,
  helixDefaults,
  merge,
  generatedFiles,
  vscodeExtensionsFor,
  helixFor,
}:
args@{
  name,
  # Language module names, the file names in ../languages/ (e.g. [ "python" "nix" ]).
  languages ? [ ],
  # Overrides merged over the defaults and the languages' settings. Same shape as ../helix.nix.
  helix ? { },
  # More generated files, [ { path; format; data; } ] (see generated-files.nix).
  files ? [ ],
  gitExcludes ? [ ],
  packages ? [ ],
  inputsFrom ? [ ],
  shellHook ? "",
  # Anything else goes to mkShell (env vars, ...).
  ...
}:
let
  modules = map (
    language:
    languageModules.${language}
      or (throw "mkKevShell ${name}: no language module ${language}. Known: ${lib.concatStringsSep ", " (builtins.attrNames languageModules)}")
  ) languages;
  # Helix with the languages' extra grammars, if any (helix.nix).
  helixPackage = helixFor languages;
  helixConfig = merge.mergeAllHelix (
    [ helixDefaults ] ++ map (module: module.helix or { }) modules ++ [ helix ]
  );
  hook = generatedFiles {
    files = [
      {
        path = ".helix/config.toml";
        format = "toml";
        data = helixConfig.config;
      }
      {
        path = ".helix/languages.toml";
        format = "toml";
        data = helixConfig.languages;
      }
    ]
    ++ files;
    gitExcludes = [
      ".envrc"
      ".direnv"
    ]
    ++ gitExcludes;
  };
in
pkgs.mkShell (
  removeAttrs args [
    "languages"
    "helix"
    "files"
    "gitExcludes"
    "passthru"
  ]
  // {
    inherit name inputsFrom;
    packages = [
      helixPackage
    ]
    ++ base.packages
    ++ lib.concatMap (module: module.packages or [ ]) modules
    ++ packages;
    shellHook = base.shellHook + hook + shellHook;
    passthru = {
      inherit helixConfig helixPackage;
      # For devcontainer.json: the VS Code extensions of the chosen languages.
      vscodeExtensions = vscodeExtensionsFor languages;
    }
    // (args.passthru or { });
  }
)
