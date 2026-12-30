# mkMoveItProShell: the devcontainer shell for a MoveIt Pro workspace (repo root = colcon
# workspace), from the work repo's shells. Uses the workspace's moveit_pro overlay-dev image and
# MoveIt Pro's own layout: the repo mounts at /home/<username>/user_ws, the path moveit_pro's
# compose uses. That match matters: colcon --symlink-install bakes absolute paths, so builds made
# here and by `moveit_pro build` are interchangeable. The image already has the user (moveit_pro
# builds it with the host username and uid), sudo and colcon defaults, so common-utils only adopts
# it.
#
# MoveIt's C++ style is its .clang-format, not ament's: Helix formats C++ through clangd, which
# reads the workspace's .clang-format. So the `cpp` language module, which pins ament's uncrustify,
# is not in the default languages, and the clangd VS Code extension is added here instead.
{
  pkgs,
  lib,
  merge,
  mkDevcontainerShell,
  vscodeExtensionsFor,
}:

{
  name,
  image, # the moveit-studio-overlay-dev image for this workspace
  username, # USERNAME the overlay image was built with (moveit_pro uses the host user)
  languages ? [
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
  userWs = "/home/${username}/user_ws";

  # The moveit_pro CLI (.deb) must run on the system python: the dev shell shadows python3 on PATH
  # and exports PYTHONPATH, which /usr/bin/python3 honors. So pin the interpreter and drop the
  # leaks.
  moveit-pro-cli = pkgs.writeShellScriptBin "moveit_pro" ''
    exec env -u PYTHONPATH -u PYTHONHOME -u PYTHONSTARTUP \
      /usr/bin/python3 /usr/bin/moveit_pro "$@"
  '';

  # MoveIt Pro's overlay first, then the user workspace overlay once built (docker exec bypasses the
  # image entrypoint).
  sourceMoveIt = ''
    . /opt/overlay_ws/install/setup.bash
    if [ -f ${userWs}/install/setup.bash ]; then
      . ${userWs}/install/setup.bash
    fi
  '';

  # colcon build with the compile database clangd needs, and --symlink-install passed explicitly
  # rather than left to the image's ~/.colcon/defaults.yaml, so the paths always match `moveit_pro
  # build`. Calls mpdock by name: only ever run from inside the dev shell.
  mp-build = pkgs.writeShellScriptBin "mp-build" ''
    exec mpdock bash -c '
      . /opt/overlay_ws/install/setup.bash
      exec colcon build --symlink-install --cmake-args -DCMAKE_EXPORT_COMPILE_COMMANDS=ON "$@"
    ' -- "$@"
  '';

  # pylsp launcher used by hx inside the container: MoveIt Pro's environment first, so moveit and
  # rclpy imports resolve, then the container's pylsp.
  mp-pylsp = pkgs.writeShellScriptBin "mp-pylsp" ''
    ${sourceMoveIt}
    exec pylsp "$@"
  '';

  clangdArgs = [
    "--background-index"
    "--compile-commands-dir=${userWs}/build"
    "--clang-tidy"
  ];

  mpHelix = {
    languages = {
      language = [
        {
          # No external formatter: Helix formats through clangd, which reads .clang-format.
          name = "cpp";
          auto-format = true;
        }
      ];
      language-server = {
        clangd.args = clangdArgs;
        pylsp.command = "${mp-pylsp}/bin/mp-pylsp";
        # The container has no ruff, so use the Nix store one.
        ruff.command = "${pkgs.ruff}/bin/ruff";
      };
    };
  };
in
mkDevcontainerShell {
  inherit
    name
    image
    languages
    scripts
    files
    gitExcludes
    nixTools
    ;
  remoteUser = username;
  prefix = "mp";
  hxName = "rhx"; # the same editor command as ROS 2 shells
  containerWorkspace = userWs;
  workspaceFolder = userWs;
  shellInit = sourceMoveIt;
  extraPackages = [
    mp-build
    moveit-pro-cli
  ]
  ++ extraPackages;
  helix = merge.mergeHelix mpHelix helix;
  shellHook = "printf '  %-16s %s\\n' mp-build 'colcon build in it'\n" + shellHook;
  devcontainer = lib.recursiveUpdate {
    # GPU when the host has one, resolved by the devcontainer CLI at `up` time. If the CLI ignores
    # it, the manual equivalent is runArgs = [ "--gpus" "all" ].
    hostRequirements.gpu = "optional";
    customizations.vscode = {
      extensions = [ "llvm-vs-code-extensions.vscode-clangd" ] ++ vscodeExtensionsFor languages;
      settings."clangd.arguments" = clangdArgs;
    };
  } devcontainer;
}
