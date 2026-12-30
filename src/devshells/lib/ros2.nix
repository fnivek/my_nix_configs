# mkRos2Shell: the devcontainer shell for a plain ROS 2 workspace (repo root = src), from the work
# repo's shells. /ws layout with persistent build/ install/ log/, colcon build with the compile
# database, ament-style C++ formatting, clang-tidy diagnostics, ROS-sourced pylsp.
{
  pkgs,
  lib,
  merge,
  mkDevcontainerShell,
}:

{
  name,
  image,
  remoteUser ? "user",
  languages ? [
    "cpp"
    "python"
    "xml"
  ],
  extraPackages ? [ ],
  helix ? { },
  devcontainer ? { },
  gitExcludes ? [ ],
  files ? [ ],
  shellHook ? "",
  nixTools ? [ ],
  scripts ? { },
}:
let
  # source the workspace overlay if built, else the distro env
  # (docker/devcontainer exec bypasses the image entrypoint)
  sourceRos = ''
    if [ -f /ws/install/setup.bash ]; then
      . /ws/install/setup.bash
    else
      for s in /opt/ros/*/setup.bash; do . "$s"; break; done
    fi
  '';

  # colcon build with the compile DB clangd needs. Calls rosdock by
  # name: this command is only ever run from inside the dev shell.
  ros-build = pkgs.writeShellScriptBin "ros-build" ''
    exec rosdock bash -c '
      ${sourceRos}
      exec colcon build --symlink-install --cmake-args -DCMAKE_EXPORT_COMPILE_COMMANDS=ON "$@"
    ' -- "$@"
  '';

  # pylsp launcher used by hx INSIDE the container: ROS env first so
  # rclpy & friends resolve, then the container's pylsp.
  ros-pylsp = pkgs.writeShellScriptBin "ros-pylsp" ''
    ${sourceRos}
    exec pylsp "$@"
  '';

  # stdin -> stdout C++ formatter, run INSIDE the container by hx.
  # Replicates ament_uncrustify's config selection (ament_lint
  # main.py): uncrustify >= 0.78.1 uses the 0_78 config, older 0_72;
  # wildcard fallback if the naming changes again.
  ros-format-cpp = pkgs.writeShellScriptBin "ros-format-cpp" ''
    ver=$(uncrustify --version | sed -n "s/^Uncrustify[^0-9]*\([0-9]*\.[0-9]*\.[0-9]*\).*/\1/p")
    if [ "$(printf "%s\n" 0.78.1 "$ver" | sort -V | head -1)" = "0.78.1" ]; then
      name=ament_code_style_0_78.cfg
    else
      name=ament_code_style_0_72.cfg
    fi
    cfg=$(find /opt/ros -name "$name" -print -quit)
    [ -n "$cfg" ] || cfg=$(find /opt/ros -name "ament_code_style*.cfg" | sort -V | tail -n 1)
    [ -n "$cfg" ] || { echo "no ament_code_style*.cfg found under /opt/ros" >&2; exit 1; }
    exec uncrustify -c "$cfg" -l CPP -q
  '';

  rosHelix = {
    languages = {
      language = [
        {
          # built-in cpp defaults (grammar, clangd) + our formatter;
          # store paths are reachable in-container via the /nix mount.
          name = "cpp";
          formatter.command = "${ros-format-cpp}/bin/ros-format-cpp";
          auto-format = true;
        }
      ];
      language-server = {
        clangd.args = [
          "--background-index"
          "--compile-commands-dir=/ws/build"
          "--clang-tidy"
        ];
        pylsp.command = "${ros-pylsp}/bin/ros-pylsp";
        # the container has no ruff; use the nix store one
        ruff.command = "${pkgs.ruff}/bin/ruff";
      };
    };
  };
in
mkDevcontainerShell {
  inherit
    name
    image
    remoteUser
    languages
    scripts
    files
    gitExcludes
    nixTools
    ;
  prefix = "ros";
  hxName = "rhx";
  containerWorkspace = "/ws/src";
  workspaceFolder = "/ws";
  shellInit = sourceRos;
  extraPackages = [ ros-build ] ++ extraPackages;
  helix = merge.mergeHelix rosHelix helix;
  shellHook = "printf '  %-16s %s\\n' ros-build 'colcon build in it'\n" + shellHook;
  devcontainer = lib.recursiveUpdate {
    # host-side, runs before container create:
    initializeCommand = "mkdir -p \${localWorkspaceFolder}/build \${localWorkspaceFolder}/install \${localWorkspaceFolder}/log";
    mounts = [
      "source=\${localWorkspaceFolder}/build,target=/ws/build,type=bind"
      "source=\${localWorkspaceFolder}/install,target=/ws/install,type=bind"
      "source=\${localWorkspaceFolder}/log,target=/ws/log,type=bind"
    ];
    customizations.vscode = {
      settings."clangd.arguments" = [
        "--compile-commands-dir=/ws/build"
        "--background-index"
        "--clang-tidy"
      ];
    };
  } devcontainer;
}
