# Kevin's I3 Scripts
I use these scripts along with I3 to make i3 behave the way I want it to.
For example the `workspace` script navigates through numbered and grouped workspaces.
Where grouped workspaces can represent a project.

## Build
Built by the repo's Python standard (`src/pkgs/python-package.nix`, see the root CONTRIBUTING.md)
from `pyproject.toml`. The build runs ruff, mypy and the unit tests with the coverage floor.
`nix flake check` also runs the checks in `tests.nix`. From the repo root:

```
$ nix build .#i3-scripts
$ ./result/bin/workspace --help
```

Commands: `workspace`, `focus_history_server` (started by `focus_history_server_launch`),
`focus_next`, `focus_last`, `focus_window`, `focus_app`, `focus_current_app_window`.

## Develop
`task i3-scripts:check` runs lint, types and tests with coverage. `task i3-scripts:shell` opens the
dev shell. `task --list` shows the rest.

## Test
`task test-i3` runs every test script in `tests/` against a real i3 in a virtual X display. Each test reproduces a fixed bug: it fails on the code before the fix and passes after. `tests/lib.sh` holds the shared helpers. The tests only touch the i3 they start, so they are safe to run from inside an i3 session.
Unit tests (`tests/test_*.py`, pytest) run during the package build, so every build and CI run them.
