# kev-dev on every host, with the host's profile: personal hosts add new shells to this repo,
# work hosts to kev_dev_project_specific. See src/pkgs/kev-dev-cli/README.md.
{
  config,
  pkgs,
  pkgs-unstable,
  ...
}:
let
  inherit ((import ../pkgs { inherit pkgs pkgs-unstable; })) kev-dev-cli;
in
{
  home.packages = [ kev-dev-cli ];

  xdg.configFile."kev-dev/config.toml".text = ''
    # Written by home-manager (src/modules/kev-dev.nix), from hostSettings.isPersonal.
    profile = "${if config.hostSettings.isPersonal then "personal" else "work"}"
  '';
}
