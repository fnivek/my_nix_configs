# Python's standard toolset (CONTRIBUTING.md), for work outside a package. Used by kev-dev and the
# repo's own shell.
pkgs:
pkgs.python3.withPackages (ps: [
  ps.pytest
  ps.pytest-cov
  ps.mypy
])
