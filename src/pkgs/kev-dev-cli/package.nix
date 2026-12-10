# Built by the repo's Python standard (../python-package.nix). Only what is specific to this package
# is here.
{
  lib,
  buildStandardPythonPackage,
  python3Packages,
  git,
}:
buildStandardPythonPackage {
  src = ./.;

  dependencies = with python3Packages; [
    click
    tomlkit
  ];

  # git is pinned. nix and direnv are not: they must be the machine's own, so a shell is built by
  # the nix that runs the daemon and loaded by the direnv in your shell.
  makeWrapperArgs = [
    "--prefix"
    "PATH"
    ":"
    (lib.makeBinPath [ git ])
  ];
  # The tests run real git on temporary repos.
  checkDependencies = [ git ];
  shellPackages = [ git ];

  meta.mainProgram = "kev-dev";
}
