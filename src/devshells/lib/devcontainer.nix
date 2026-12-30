# mkDevcontainerShell: a shell whose toolchain lives in a team's dev container image. From the work
# repo's shells.
#
# The host shell (mkKevShell) gets commands that run things inside the container, and Helix runs
# inside it too (through a /nix mount), so language servers can be the container's own or Nix store
# paths. The generated .devcontainer/devcontainer.json stays team-shaped and Nix-free, so it can be
# committed for teammates who use VS Code or the devcontainer CLI. The personal mounts (/nix, the
# Helix config, the X11 socket) are added by <prefix>-up, never written into the json.
{
  pkgs,
  lib,
  merge,
  mkKevShell,
  vscodeExtensionsFor,
  helixFor,
}:
{
  name, # devcontainer and shell name
  image, # the team's dev image
  prefix, # command prefix: <prefix>-up, <prefix>dock, ...
  hxName ? "${prefix}hx", # name of the hx-inside command
  remoteUser ? "user", # created by common-utils if the image lacks it
  containerWorkspace ? "/workspaces/${name}", # where the repo root lands
  workspaceFolder ? containerWorkspace, # container cwd for exec'd commands
  shellInit ? "", # sourced in <prefix>-shell before bash
  languages ? [ ], # language modules: Helix settings and the json's VS Code extensions
  extraPackages ? [ ], # host-side commands
  nixTools ? [ ], # personal tools on PATH inside the container (via /nix)
  helix ? { },
  devcontainer ? { }, # recursiveUpdated onto the generated json (lists like `mounts` replace)
  gitExcludes ? [ ],
  files ? [ ],
  shellHook ? "",
  scripts ? { }, # project commands, run on the host (mk-kev-shell.nix)
}:
let
  home = "/home/${remoteUser}";
  # The same Helix as the host shell, with the languages' extra grammars.
  helixPackage = helixFor languages;

  devcontainerJson = lib.recursiveUpdate {
    inherit
      name
      image
      remoteUser
      workspaceFolder
      ;
    workspaceMount = "source=\${localWorkspaceFolder},target=${containerWorkspace},type=bind";
    # docker creates missing mount-target parents as root, so hand .config back.
    postCreateCommand = "sudo chown -R ${remoteUser}: ${home}/.config";
    # Configures (or creates) the user: sudo, prompt. The UID is remapped to the local user on Linux.
    features."ghcr.io/devcontainers/features/common-utils:2" = {
      username = remoteUser;
      installZsh = false;
    };
    updateRemoteUserUID = true;
    customizations.vscode.extensions = vscodeExtensionsFor languages;
  } devcontainer;

  findWs = ''ws="$(${pkgs.git}/bin/git rev-parse --show-toplevel 2>/dev/null || pwd)"'';

  # Personal mounts, added when the container is created.
  personalMounts = ''
    mounts=(--mount "type=bind,source=/nix,target=/nix"
      --mount "type=bind,source=$HOME/.config/helix,target=${home}/.config/helix")
    [ -d /tmp/.X11-unix ] \
      && mounts+=(--mount "type=bind,source=/tmp/.X11-unix,target=/tmp/.X11-unix")
    mkdir -p "$HOME/.config/helix"
  '';

  # Let container X clients (xclip) reach the host X server.
  xhostAllow = ''[ -n "''${DISPLAY:-}" ] && ${pkgs.xhost}/bin/xhost +local: >/dev/null 2>&1'';

  execPath = "${
    lib.makeBinPath (
      [
        helixPackage
        pkgs.xclip
      ]
      ++ nixTools
    )
  }:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin";

  # Interactive exec as the host UID, with the cwd mapped so the repo root is containerWorkspace
  # (keeps .helix/ discovery and LSP paths aligned).
  dockerExec = cmd: ''
    cid=$(docker ps -q --filter "label=devcontainer.local_folder=$ws" | head -n 1)
    rel="''${PWD#"$ws"}"
    exec docker exec -it \
      -u "$(id -u):$(id -g)" \
      --detach-keys "ctrl-@" \
      -e HOME=${home} \
      -e USER=${remoteUser} \
      -e TERM="''${TERM:-xterm-256color}" \
      -e COLORTERM="''${COLORTERM:-truecolor}" \
      -e DISPLAY="''${DISPLAY:-}" \
      -e PATH="${execPath}" \
      -w "${containerWorkspace}$rel" \
      "$cid" ${cmd}
  '';

  up = pkgs.writeShellScriptBin "${prefix}-up" ''
    ${findWs}
    ${personalMounts}
    if ! docker ps --filter "label=devcontainer.local_folder=$ws" --format "{{.ID}}" | grep -q .; then
      ${pkgs.devcontainer}/bin/devcontainer up --workspace-folder "$ws" "''${mounts[@]}" >&2
    fi
  '';

  # Recreate the container: after a new image, a json change, a permissions fix.
  refresh = pkgs.writeShellScriptBin "${prefix}-refresh" ''
    ${findWs}
    ${personalMounts}
    exec ${pkgs.devcontainer}/bin/devcontainer up --workspace-folder "$ws" \
      --remove-existing-container "''${mounts[@]}"
  '';

  stop = pkgs.writeShellScriptBin "${prefix}-stop" ''
    ${findWs}
    exec docker stop $(docker ps -q --filter "label=devcontainer.local_folder=$ws")
  '';

  # Run any command in the container. Nothing extra on stdout, so it is safe for an LSP.
  dock = pkgs.writeShellScriptBin "${prefix}dock" ''
    ${findWs}
    ${up}/bin/${prefix}-up || exit 1
    exec ${pkgs.devcontainer}/bin/devcontainer exec --workspace-folder "$ws" "$@"
  '';

  hx = pkgs.writeShellScriptBin hxName ''
    ${findWs}
    ${up}/bin/${prefix}-up || exit 1
    ${xhostAllow}
    ${dockerExec ''${helixPackage}/bin/hx "$@"''}
  '';

  shell = pkgs.writeShellScriptBin "${prefix}-shell" ''
    ${findWs}
    ${up}/bin/${prefix}-up || exit 1
    ${xhostAllow}
    ${dockerExec ''
      bash -c '
            ${shellInit}
            exec bash
          ' ''}
  '';

  # Editing inside the container.
  containerHelix = {
    config.editor = {
      true-color = true; # docker exec passes no COLORTERM to hx's checks
      clipboard-provider = "x-clip"; # yank and paste through the mounted X socket
    };
  };

  menu = ''
    printf 'Container commands:\n'
    printf '  %-16s %s\n' \
      ${prefix}-up 'Start the container' \
      ${prefix}-stop 'Stop it' \
      ${prefix}-refresh 'Recreate it, after a new image or a json change' \
      ${prefix}-shell 'A shell in it' \
      ${prefix}dock 'Run a command in it' \
      ${hxName} 'Helix in it'
  '';
in
mkKevShell {
  inherit name languages scripts;
  shellHook = menu + shellHook;
  packages = [
    pkgs.devcontainer
    up
    refresh
    stop
    dock
    hx
    shell
  ]
  ++ extraPackages;
  gitExcludes = [
    "/.cache/"
    ".devcontainer/"
  ]
  ++ gitExcludes;
  files = [
    {
      path = ".devcontainer/devcontainer.json";
      format = "json";
      data = devcontainerJson;
    }
  ]
  ++ files;
  helix = merge.mergeHelix containerHelix helix;
  passthru = { inherit devcontainerJson; };
}
