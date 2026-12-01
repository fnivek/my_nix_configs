_: {
  imports = [
    ../host-settings.nix
    ../../modules/gh-todoist-sync.nix
  ];
  config = {
    hostSettings = {
      hasBattery = false;
      isPersonal = false;
    };
  };
}
