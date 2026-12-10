# Built by the repo's Python standard (../python-package.nix). Only what is specific to this package
# is here.
{
  lib,
  buildStandardPythonPackage,
  python3Packages,
  git,
  nixfmt,
}:
buildStandardPythonPackage {
  src = ./.;

  dependencies = with python3Packages; [ click ];

  # git and nixfmt are pinned. nix and direnv are not: they must be the machine's own, so the shell
  # is built by the nix that runs the daemon and loaded by the direnv in your shell.
  makeWrapperArgs = [
    "--prefix"
    "PATH"
    ":"
    (lib.makeBinPath [
      git
      nixfmt
    ])
  ];
  # The tests run real git and nixfmt on temporary repos.
  checkDependencies = [
    git
    nixfmt
  ];
  shellPackages = [
    git
    nixfmt
  ];

  meta.mainProgram = "mk-kev-dev";
}
