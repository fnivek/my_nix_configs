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
  # Project commands, by name: a shell command, or { exec; description; }. Each becomes a command
  # on PATH that runs from the project root (where the shell was entered) with `set -euo pipefail`,
  # and the shell lists them on entry: e.g. refresh = "task clean && task build".
  scripts ? { },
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
  scriptOf = script: if builtins.isString script then { exec = script; } else script;
  scriptPackages = lib.mapAttrsToList (
    command: script:
    pkgs.writeShellScriptBin command ''
      set -euo pipefail
      cd "''${KEV_DEV_ROOT:?enter the ${name} shell first}"
      ${(scriptOf script).exec}
    ''
  ) scripts;
  # Set only when there are scripts, so a shell without any is unchanged.
  scriptsHook = lib.optionalString (scripts != { }) ''
    export KEV_DEV_ROOT="$PWD"
    printf 'Commands:\n'
    ${lib.concatStrings (
      lib.mapAttrsToList (command: script: ''
        printf '  %-16s %s\n' ${lib.escapeShellArg command} ${
          lib.escapeShellArg ((scriptOf script).description or (scriptOf script).exec)
        }
      '') scripts
    )}
  '';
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
    "scripts"
  ]
  // {
    inherit name inputsFrom;
    packages = [
      helixPackage
    ]
    ++ base.packages
    ++ lib.concatMap (module: module.packages or [ ]) modules
    ++ packages
    ++ scriptPackages;
    shellHook = base.shellHook + hook + scriptsHook + shellHook;
    passthru = {
      inherit
        helixConfig
        helixPackage
        scripts
        scriptPackages
        ;
      # For devcontainer.json: the VS Code extensions of the chosen languages.
      vscodeExtensions = vscodeExtensionsFor languages;
    }
    // (args.passthru or { });
  }
)
