# Built by the repo's Python standard (../python-package.nix). Only what is specific to this package
# is here.
{ buildStandardPythonPackage, python3Packages }:
buildStandardPythonPackage {
  src = ./.;
  dependencies = with python3Packages; [
    click
    i3ipc
  ];
}
