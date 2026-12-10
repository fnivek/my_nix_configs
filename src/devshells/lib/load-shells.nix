# Loads a folder of shells, one or two files per shell (src/devshells/README.md, "Adding a shell"):
#
#   <name>.toml          data: kind, languages, packages, env, scripts. `kev-dev` edits these.
#                        For a container kind (devcontainer, ros2, moveit-pro), packages are
#                        tools inside the container (nixTools) and env its containerEnv; scripts
#                        are for the kev kind only.
#   <name>.toml + .nix   the data, plus the .nix's extra arguments for the kind's builder
#                        (`{ pkgs, ... }: { helix.config.editor.rulers = [ 120 ]; }`). The .nix wins.
#   <name>.nix           a shell written by hand: `{ pkgs, mkKevShell, ... }: mkKevShell { ... }`.
#
# Exported in the flake's lib.devshells, so a repo of shells kept elsewhere loads its own folder.
{
  pkgs,
  lib,
  # Builders by kind, the value of a TOML file's `kind`.
  kinds,
  # What a .nix file is called with.
  scope,
}:
dir:
let
  files = builtins.readDir dir;
  names = lib.unique (
    map (file: lib.removeSuffix ".toml" (lib.removeSuffix ".nix" file)) (
      lib.filter (file: files.${file} == "regular" && builtins.match ".*\\.(toml|nix)" file != null) (
        builtins.attrNames files
      )
    )
  );
  has = file: files ? ${file};

  # The keys every kind takes. Any other key goes to the kind's builder as an argument.
  common = [
    "kind"
    "languages"
    "packages"
    "env"
    "description"
    "scripts"
  ];

  # A nixpkgs attribute path ("cmake", "python3Packages.numpy") to its package.
  package =
    name: path:
    lib.attrByPath (lib.splitString "." path) (throw "shell ${name}: no package ${path} in nixpkgs")
      pkgs;

  fromToml =
    name:
    let
      data = builtins.fromTOML (builtins.readFile (dir + "/${name}.toml"));
      kind = data.kind or "kev";
      builder =
        kinds.${kind}
          or (throw "shell ${name}: unknown kind ${kind} (${toString (builtins.attrNames kinds)})");
      # The kev kind is mkKevShell, which passes unknown arguments to mkShell as environment
      # variables, so a typo there would be silent. Refuse any key it does not know.
      unknown = lib.subtractLists common (builtins.attrNames data);
      checked =
        if kind == "kev" && unknown != [ ] then
          throw "shell ${name}: unknown key ${toString unknown} in ${name}.toml (known: ${toString common})"
        else
          data;
      extra = if has "${name}.nix" then import (dir + "/${name}.nix") scope else { };
      packages = map (package name) (checked.packages or [ ]);
      env = checked.env or { };
      rest = removeAttrs checked [
        "kind"
        "packages"
        "env"
        "description"
      ];
      args =
        if kind == "kev" then
          rest // env // { inherit name packages; }
        else if checked ? scripts then
          throw "shell ${name}: scripts are for the kev kind only, not ${kind}"
        else
          lib.recursiveUpdate rest {
            inherit name;
            nixTools = packages;
            devcontainer.containerEnv = env;
          };
    in
    builder (lib.recursiveUpdate args extra);
in
lib.genAttrs names (
  name: if has "${name}.toml" then fromToml name else import (dir + "/${name}.nix") scope
)
