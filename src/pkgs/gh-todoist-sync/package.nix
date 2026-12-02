# Built by the repo's Python standard (../python-package.nix). Only what is specific to this package
# is here.
{
  lib,
  buildStandardPythonPackage,
  python3Packages,
  gh,
}:
buildStandardPythonPackage {
  src = ./.;

  dependencies = with python3Packages; [
    click
    httpx
    todoist-api-python
    tomli-w
  ];

  # The tool shells out to gh, so pin it on PATH rather than trusting the user's PATH.
  makeWrapperArgs = [
    "--prefix"
    "PATH"
    ":"
    (lib.makeBinPath [ gh ])
  ];
  shellPackages = [ gh ];

  meta.mainProgram = "gh-todoist-sync";
}
