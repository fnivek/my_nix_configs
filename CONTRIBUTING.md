# Standards for adding work

How new work is added to this repo. CI enforces what it can (`task lint`, `task check`,
`task test-i3`), and the rest is checked in review.

## ROS 2 is the reference style

Code here follows ROS 2's standards, for consistency with ROS work
([Code style and language versions](https://docs.ros.org/en/rolling/The-ROS2-Project/Contributing/Contributing-to-code/Code-Style-Language-Versions.html)
and the [ament_lint](https://github.com/ament/ament_lint) linters). A rule here may be stricter
than ROS, never in conflict with it: code that passes this repo's checks passes ROS's.

## Everything is a package

Code lives in a package folder under `src/pkgs/<name>/`, never as a loose file. A package is built
by the flake, exposed as `packages.<system>.<name>`, and its checks run in its build. `task lint`
fails on a Python file outside a package.

## Python packages

Every Python package is built by one function, `src/pkgs/python-package.nix`. It holds the
standard, so a package folder only says what is specific to it.

### Layout

```
src/pkgs/<name>/
  pyproject.toml        # metadata and every tool setting (PEP 621)
  package.nix           # dependencies and anything else specific, nothing more
  README.md             # what it does, setup, usage
  .gitignore            # copy from an existing package
  src/<import_name>/    # one import package, named after the package (dashes become underscores)
    __init__.py
    py.typed
  tests/
    __init__.py
    conftest.py
    test_*.py
```

### The toolset

One tool per job, all pinned by `flake.lock` through nixpkgs-unstable's Python:

| Job | Tool |
|---|---|
| Build backend | hatchling |
| Lint and format | ruff |
| Types | mypy |
| Tests and coverage | pytest, pytest-cov |
| Tasks | go-task (`task`) |
| Environment | Nix (the package's dev shell) |

Not used for development: poetry, setuptools, unittest, black, pylint and the like. ruff replaces
the linters and formatters, pytest replaces unittest. ROS's own flake8 configuration and
pydocstyle run only in the build, as the ROS compliance check (below).

Packaging stays PEP 621 with hatchling: ROS's `ament_python` (setup.py and package.xml) is for
ROS packages, and these are not ROS packages.

### The floor

The build refuses a `pyproject.toml` weaker than this. A package may be stricter, never looser.

| Setting | Value |
|---|---|
| `[build-system] build-backend` | `"hatchling.build"` |
| `[tool.ruff.lint] select` | `["ALL"]` (ignore only what conflicts with the formatter, with a reason) |
| `[tool.mypy] strict` | `true` |
| `[tool.coverage.run] branch` | `true` |
| `[tool.coverage.report] fail_under` | at least `90` |
| `[tool.ruff] line-length` | at most `99` (ROS: ament_flake8) |
| `[tool.ruff.format] quote-style`, `[tool.ruff.lint.flake8-quotes] inline-quotes` | `"single"` (ROS) |

### ROS 2 style

What ROS's Python linters require, and how the ruff settings in `pyproject.toml` match them:

| ROS rule | Source | Here |
|---|---|---|
| PEP 8, at most 99 columns | ament_flake8 | ruff `ALL`, `line-length = 99` |
| Single quotes unless escaping is needed, `"""` docstrings | flake8-quotes | `quote-style = "single"` |
| Imports in google order: stdlib, then everything else sorted by module, `import x` and `from x import y` together, names case-insensitive | flake8-import-order | `[tool.ruff.lint.isort]` settings, `src = []` |
| Docstrings: summary on the second line of a multi-line docstring, imperative mood | ament_pep257 | ignore D203 and D212, so D211 and D213 apply |
| Docstring fields in reST: `:param name:`, `:return:`, `:raises Error:`, `:ivar name:` (not Google `Args:` sections) | ament_pep257 (section rules) | review, and the compliance check |
| Builtins not shadowed, comprehensions, no bare `except` | flake8-builtins, -comprehensions, -blind-except | ruff A, C4, BLE |

Stricter than ROS: docstrings are required (ROS ignores D100 to D107), mypy is strict, coverage
has a floor.

**Compliance check:** the build also runs ROS's own configuration: flake8 with
`src/pkgs/ros-style/ament_flake8.ini` (copied from ament_lint, with every plugin nixpkgs has),
pydocstyle with ament_pep257's ignore list, and ament_copyright (built from the same ament_lint
commit, `src/pkgs/ros-style/ament-copyright.nix`). `ros-lint` runs it in the dev shell. If ruff and
ROS ever disagree, the build fails.

**License:** the repo is Apache-2.0 (`LICENSE`), the ROS default. Every source file starts with
`# Copyright <year> Kevin French` and the Apache-2.0 header, which ament_copyright checks.
`ament_copyright --add-missing "Kevin French" apache2 <path>` adds both to a new file in the dev
shell. Each `pyproject.toml` sets `license = "Apache-2.0"`.

Also, by convention: per-file ignores only in `tests/` and each with a reason. Start a new
package by copying `src/pkgs/i3-scripts/pyproject.toml` and changing the name, scripts and
dependencies.

### The build is the check

`nix build .#<name>` runs ruff check, ruff format --check, mypy, the ROS compliance check (with
the license headers) and pytest with the coverage floor.
A finding fails the build like a failing test. `nix flake check` builds every package, so CI runs
all of it.

### Adding a package

1. Create the folder as above. `package.nix`:

   ```nix
   { buildStandardPythonPackage, python3Packages }:
   buildStandardPythonPackage {
     src = ./.;
     dependencies = with python3Packages; [ click ];
   }
   ```

2. Add one line to `src/pkgs/default.nix`:
   `<name> = callPythonPackage ./<name>/package.nix { };`
3. Add its entry to `includes:` in the root `Taskfile.yml`:

   ```yaml
   includes:
     <name>:                                   # the namespace: tasks run as `task <name>:check`
       taskfile: src/pkgs/python.Taskfile.yml  # the shared tasks, the same for every package
       dir: src/pkgs/<name>                    # every task runs from the package folder
       vars: {PACKAGE: <name>}                 # which package the shared tasks act on
   ```

   - `dir` sets the working directory of every task from this include. The shared tasks run
     `pytest`, `ruff` and `mypy` from the package folder, so they read its `pyproject.toml`.
   - `PACKAGE` is the package's name in the flake. The shared tasks build
     `nix build .#{{.PACKAGE}}`, `nix run .#{{.PACKAGE}}` and the dev shell
     `nix develop .#{{.PACKAGE}}` from it, so it must match the name in `src/pkgs/default.nix`.
     The namespace key and `PACKAGE` are the same by convention.
4. `git add` the new files (flakes only see tracked files), then `task <name>:check` and
   `nix build .#<name>`.

The flake exposes the dev shell (`devShells.<system>.<name>`) on its own, and `task lint` picks
the package up on its own.

### Two shapes in `src/pkgs/default.nix`

The entries in `src/pkgs/default.nix` do not all look alike, on purpose:

- **Just a Python package** (gh-todoist-sync): one inline line,
  `<name> = callPythonPackage ./<name>/package.nix { };`. This is the normal case.
- **A Python package plus outputs built around it** (i3-scripts): the folder also has a
  `default.nix` that builds non-Python outputs (`focus-history-server-launch`, `toggle-touchpad`,
  `toggle-displays`). The launcher needs the built Python package, so the package is bound once in
  `let`, exported with `inherit`, passed to the folder's `default.nix`, and that file's outputs are
  merged in with `//`. That is why `i3-scripts` appears three times.

A package moves to the second shape only when it gains outputs that are not the Python package.

### Customizing a package

The standard leaves these points open. Each one is used by a package today, named in brackets.

| To | Do | Example |
|---|---|---|
| Add tasks only this package has | A package `Taskfile.yml`, below | |
| Pin a program the package calls | `makeWrapperArgs` in `package.nix` puts it on the wrapper's `PATH`, `shellPackages` puts it in the dev shell | `gh` [gh-todoist-sync] |
| Use a non-Python input from the system nixpkgs | Pass it in the second argument of `callPythonPackage` in `src/pkgs/default.nix`. The Python set comes from nixpkgs-unstable, so this keeps it the same as the hosts' copy | `gh`, the same as `programs.gh` [gh-todoist-sync] |
| Choose what `task <name>:run` runs | `meta.mainProgram` in `package.nix`. Without it, the program named after the package | [gh-todoist-sync] |
| Add test-only Python packages | `checkDependencies` in `package.nix`, beside the built-in pytest and pytest-cov | |
| Pass anything else to the build | Any other `package.nix` attribute goes to `buildPythonApplication` unchanged | `meta` |
| Ship data files | Put them under `src/<import_name>/`. The build sees only `pyproject.toml`, `README.md`, `src/` and `tests/`, so files elsewhere in the folder are left out | |
| Tighten the standard | Stricter settings in `pyproject.toml` (a higher `fail_under`, more mypy flags). The floor rejects only weaker ones | |
| Build more than the Python package (launchers, shell scripts) | A `default.nix` in the folder that takes the built package, merged into `src/pkgs/default.nix`'s output | `focus-history-server-launch` [i3-scripts] |
| Check something only Nix can (a launcher, a wrapper) | A `tests.nix` of `runCommand` checks, merged into the flake's `checks` | [i3-scripts] |

**A package's own tasks.** Give the package a `Taskfile.yml` that sets `PACKAGE` itself and
includes the shared tasks with `flatten: true`, so they keep their plain names beside the new ones.
Then point the root include at it:

```yaml
# src/pkgs/<name>/Taskfile.yml
version: '3'
vars:
  PACKAGE: <name>
includes:
  standard: {taskfile: ../python.Taskfile.yml, flatten: true}
tasks:
  mappings:
    desc: Print the section and project mappings.
    summary: |
      Runs the CLI's sections and projects commands.

      Usage:
        task <name>:mappings
    cmds:
      - nix run {{.FLAKE}}#{{.PACKAGE}} -- sections
      - nix run {{.FLAKE}}#{{.PACKAGE}} -- projects
```

```yaml
# root Taskfile.yml: the taskfile line changes, and PACKAGE now comes from the package's file
  <name>:
    taskfile: src/pkgs/<name>/Taskfile.yml
    dir: src/pkgs/<name>
```

- From the repo root, `task --list` shows `<name>:mappings` beside `<name>:check` and the other
  shared tasks.
- Inside the package folder, Task finds the package's own `Taskfile.yml` first, so the tasks run
  without the namespace: `task mappings`, `task check`. Setting `PACKAGE` in that file is what
  makes this work, and the root include needs no `vars`.
- Use `{{.FLAKE}}` (the repo root, from the shared Taskfile) for the flake path, not
  `{{.ROOT_DIR}}`, which is the package folder when Task starts there.
- A package task with the same name as a shared one is an error ("Found multiple tasks"), so pick a
  new name rather than overriding `check` or `build`.
- New tasks follow the [Tasks](#tasks) rule.

### Working on a package

From anywhere in the repo, `task <name>:<task>`. Inside a package folder with its own
`Taskfile.yml`, just `task <task>`:

| Task | Does |
|---|---|
| `shell` | Dev shell: the pinned Python with the package installed editable, ruff, mypy |
| `test` | pytest without coverage (`-- -k name` to filter) |
| `check` | Lint, types and tests with coverage, as the build runs them |
| `format` | ruff format and the safe fixes |
| `build` | `nix build`, which runs every check |

Or `nix develop .#<name>` from the package folder and run `pytest`, `mypy`, `ruff` directly.

## C++

C++ follows ROS 2 (Jazzy): C++17, the Google style guide with ROS's changes (100 columns, `.hpp`
and `.cpp`, open braces on functions and classes, `char * c`), formatted with uncrustify and
ament's `ament_code_style.cfg`, checked with cpplint and cppcheck, built with `-Wall -Wextra
-Wpedantic`. The `cpp` dev shell language provides these. Stricter is fine: clang-tidy through
clangd, with the project's `.clang-tidy`. A project's own configuration files live in the project.

## Dev shells

Every dev shell is a `mkKevShell` (`src/devshells/README.md`). A new language is a file in
`src/devshells/languages/`, a new kind of shell a file in `src/devshells/lib/`, and neither edits
the mechanism. Shells generate only personal files (editor config, devcontainer.json). A project's
standards (`pyproject.toml`, `.clang-format`) live in the project and the shell's tools read them.

## Tests

- A bug fix starts with a test that reproduces the bug. It must fail on the code before the fix and
  pass after (red, then green). Write both results in the PR.
- Test behavior, not implementation.
- Tests that need a real environment (a display, i3) are shell scripts in the package's `tests/`,
  run by a task (`task test-i3`) and a CI job. They must not touch the session that runs them.
- Nix-level checks (a launcher, a shell) go in the flake's `checks`.
- Tests that boot a NixOS VM go in the flake's `legacyPackages.<system>.vmTests`, not `checks`, so
  `task check` stays quick. `task test-vm` and the test-vm CI job run them. They need KVM.

## Tasks

Every task in a Taskfile has a `desc:` and a `summary:` with a `Usage:` block. `task --summary
<task>` shows it.

## Lint

`task lint` runs nixfmt, statix, shellcheck, actionlint (with actions pinned by commit hash), and
every Python package's ruff and mypy. `task format` fixes formatting.

## Docs

Docs live beside the code: each package and dev shell has a README. A new top-level path goes in
the Layout table of the root README.

## Branches, commits and pull requests

- Branches: `feature/<name>` for new work, `bugfix/<name>` for fixes.
- Commit subjects: `AREA: Summary in the imperative`, for example `PYTHON: Build every Python
  package from one standard`. The body says what changed and why.
- Merge `main` into a PR branch before review, so it is tested against what it will land on.
- PRs merge with a merge commit, never a squash, so imported history and stacked PRs stay intact.
- CI must pass: lint, check, test-i3, test-vm and every host build.
