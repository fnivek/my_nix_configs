# Kevin's i3 helper scripts, built from pyproject.toml with nixpkgs' python
# packages (no poetry2nix).
{ pkgs }:
let
  i3-scripts = pkgs.python3Packages.buildPythonApplication {
    pname = "i3_scripts";
    version = "0.1.0";
    pyproject = true;
    src = ./.;
    build-system = [ pkgs.python3Packages.poetry-core ];
    dependencies = with pkgs.python3Packages; [
      i3ipc
      click
    ];
    # Unit tests in tests/test_*.py run during the build. tests/*.sh need a display: `task test-i3`.
    nativeCheckInputs = [ pkgs.python3Packages.unittestCheckHook ];
    unittestFlags = [
      "-s"
      "tests"
      "-v"
    ];
    pythonImportsCheck = [
      "i3_scripts"
      "i3_focus"
    ];
  };
in
{
  inherit i3-scripts;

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
