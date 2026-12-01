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

Also, by convention: per-file ignores only in `tests/` and each with a reason. Start a new package by
copying `src/pkgs/i3-scripts/pyproject.toml` and changing the name, scripts and dependencies.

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
3. Add its entry to `includes:` in the root `Taskfile.yml` (copy an existing one).
4. `git add` the new files (flakes only see tracked files), then `task <name>:check` and
   `nix build .#<name>`.

The flake exposes the dev shell (`devShells.<system>.<name>`) on its own, and `task lint` picks
the package up on its own.

### Working on a package

From the package folder, `task <name>:<task>`:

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
- CI must pass: lint, check, test-i3 and every host build.
