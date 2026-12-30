# Built by the repo's Python standard (../python-package.nix). Only what is specific to this package
# is here.
{
  lib,
  buildStandardPythonPackage,
  python3Packages,
  installShellFiles,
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

  # Completions for bash, zsh and fish, from the command itself once it is wrapped. home-manager
  # picks them up from the profile.
  nativeBuildInputs = [ installShellFiles ];
  postFixup = ''
    installShellCompletion --cmd kev-dev \
      --bash <($out/bin/kev-dev completion bash) \
      --zsh <($out/bin/kev-dev completion zsh) \
      --fish <($out/bin/kev-dev completion fish)
  '';

  meta.mainProgram = "kev-dev";
}
