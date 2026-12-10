# mk-kev-dev on every host, with the host's profile: personal hosts add new shells to this repo,
# work hosts to kev_dev_project_specific. See src/pkgs/mk-kev-dev/README.md.
{
  config,
  pkgs,
  pkgs-unstable,
  ...
}:
let
  inherit ((import ../pkgs { inherit pkgs pkgs-unstable; })) mk-kev-dev;
in
{
  home.packages = [ mk-kev-dev ];

  xdg.configFile."mk-kev-dev/config.toml".text = ''
    # Written by home-manager (src/modules/mk-kev-dev.nix), from hostSettings.isPersonal.
    profile = "${if config.hostSettings.isPersonal then "personal" else "work"}"
  '';
}
