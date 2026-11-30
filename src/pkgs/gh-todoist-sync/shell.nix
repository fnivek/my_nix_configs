# Development shell for gh-todoist-sync. Python and every tool come from the same nixpkgs as the
# package build, so `task gh-todoist-sync:test` and `nix build` use identical versions.
{ pkgs, gh-todoist-sync }:
let
  python = pkgs.python3.withPackages (
    ps:
    gh-todoist-sync.dependencies
    ++ gh-todoist-sync.build-system
    ++ [
      ps.pytest
      ps.pytest-cov
    ]
  );
in
pkgs.mkShell {
  packages = [
    python
    pkgs.python3Packages.ruff
    pkgs.gh
  ];

  # An editable install into a local venv makes the package importable from src/. The venv is
  # rebuilt whenever the pinned Python changes.
  shellHook = ''
    if [ "$(cat .venv/.nix-python 2>/dev/null)" != "${python}" ]; then
      rm -rf .venv
      ${python}/bin/python -m venv --system-site-packages .venv
      PIP_DISABLE_PIP_VERSION_CHECK=1 .venv/bin/pip install --quiet --no-deps --no-build-isolation --editable .
      echo "${python}" > .venv/.nix-python
    fi
    source .venv/bin/activate
  '';
}
