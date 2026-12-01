# What every shell has, whatever its languages: Helix, version control, task, direnv.
{ pkgs, kevdev-refresh }:
{
  packages = with pkgs; [
    git
    curl
    wget
    helix
    go-task
    bat
    direnv
    nix-direnv
    kevdev-refresh
  ];

  # So I know I'm in a KevDev shell.
  shellHook = ''
    export HELIX_RUNTIME=${pkgs.helix}/lib/runtime
    export HELIX_DISABLE_AUTO_GRAMMAR_BUILD=1
    printf "\e[38;2;0;255;000m▗▖ ▗▖▗▞▀▚▖▄   ▄ ▗▄▄▄  ▗▞▀▚▖▄   ▄\e[0m\n"
    printf "\e[38;2;0;170;085m▐▌▗▞▘▐▛▀▀▘█   █ ▐▌  █ ▐▛▀▀▘█   █\e[0m\n"
    printf "\e[38;2;0;085;170m▐▛▚▖ ▝▚▄▄▖ ▀▄▀  ▐▌  █ ▝▚▄▄▖ ▀▄▀ \e[0m\n"
    printf "\e[38;2;0;000;255m▐▌ ▐▌           ▐▙▄▄▀            \e[0m\n"
  '';
}
