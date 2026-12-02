# The i3 helpers: the Python package (package.nix, built by src/pkgs/default.nix) plus the launcher
# and shell scripts around it.
{ pkgs, i3-scripts }:
{
  focus-history-server-launch = import ./focus-history-server-launch.nix {
    inherit pkgs;
    server = i3-scripts;
  };

  toggle-touchpad = pkgs.writeShellApplication {
    name = "toggle-touchpad";
    text = builtins.readFile ./toggle-touchpad;
  };

  toggle-displays = pkgs.writeShellApplication {
    name = "toggle-displays";
    text = builtins.readFile ./toggle-displays;
  };
}
