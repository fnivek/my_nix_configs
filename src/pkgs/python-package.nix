# The Python package standard. Every Python package in this repo is built by this one function, so
# the build, the checks and the dev shell come from one place (see CONTRIBUTING.md).
#
# A package folder holds pyproject.toml, README.md, src/<import_name>/ and tests/. Its package.nix
# passes only what is specific to it (dependencies, wrapper arguments). Everything else is here:
# - build: hatchling, from pyproject.toml (name, version and description are read from it)
# - checks, all part of the build: ruff check, ruff format --check, mypy, pytest with branch coverage,
#   and ROS 2 compliance: ROS's own flake8 config (ros-style/), ament_pep257's pydocstyle rules and
#   ament_copyright (every file carries the copyright line and the Apache-2.0 header).
#   The standard follows ROS 2's Python style and may be stricter, never in conflict
# - the floor: the build refuses a pyproject.toml weaker than ruff `ALL`, mypy `strict`, 90% branch
#   coverage, ROS 2 line length and quotes, so a package can tighten the standard, never loosen it
# - passthru.devShell: the pinned Python with the package installed editable, and the same tools
#
# The tool configuration lives in each package's pyproject.toml, so a package stays self-contained:
# editors, the dev shell and the Nix build all read the same file.
{
  lib,
  python3Packages,
  mkShell,
  writeShellScriptBin,
}:
{
  # The package folder.
  src,
  # Runtime Python dependencies (python3Packages.<name>).
  dependencies ? [ ],
  # Extra Python packages the tests need beyond pytest and pytest-cov.
  checkDependencies ? [ ],
  # Non-Python programs for the dev shell only (the build gets runtime programs via makeWrapperArgs).
  shellPackages ? [ ],
  # Anything else goes to buildPythonApplication unchanged (makeWrapperArgs, meta, ...).
  ...
}@args:
let
  pyproject = lib.importTOML (src + "/pyproject.toml");
  inherit (pyproject) project tool;
  importName = builtins.replaceStrings [ "-" ] [ "_" ] project.name;

  # The floor every package meets. A failed assertion names the setting to fix.
  floor = [
    {
      ok = (tool.ruff.lint.select or [ ]) == [ "ALL" ];
      msg = ''[tool.ruff.lint] select = ["ALL"]'';
    }
    {
      ok = tool.mypy.strict or false;
      msg = "[tool.mypy] strict = true";
    }
    {
      ok = (tool.coverage.run.branch or false) && (tool.coverage.report.fail_under or 0) >= 90;
      msg = "[tool.coverage.run] branch = true and [tool.coverage.report] fail_under >= 90";
    }
    {
      ok =
        (tool.ruff.line-length or 88) <= 99
        && (tool.ruff.format.quote-style or "") == "single"
        && (tool.ruff.lint.flake8-quotes.inline-quotes or "") == "single";
      msg = ''[tool.ruff] line-length <= 99, [tool.ruff.format] quote-style = "single", [tool.ruff.lint.flake8-quotes] inline-quotes = "single" (ROS 2 style)'';
    }
    {
      ok = (pyproject.build-system.build-backend or "") == "hatchling.build";
      msg = ''[build-system] build-backend = "hatchling.build"'';
    }
  ];
  failed = builtins.filter (rule: !rule.ok) floor;

  # ROS 2 compliance, with ROS's own configuration. ament_flake8's plugins that nixpkgs lacks
  # (flake8-builtins, flake8-comprehensions) are covered by ruff's A and C4 rules.
  rosLintTools = with python3Packages; [
    flake8
    flake8-blind-except
    flake8-class-newline
    flake8-deprecated
    flake8-import-order
    flake8-quotes
    pydocstyle
    (python3Packages.callPackage ./ros-style/ament-copyright.nix { })
  ];
  # ament_pep257's ignore list: every other pydocstyle rule applies.
  amentPep257Ignore = "D100,D101,D102,D103,D104,D105,D106,D107,D203,D212,D404";
  rosLint = ''
    flake8 --config ${./ros-style/ament_flake8.ini} src tests
    pydocstyle --ignore=${amentPep257Ignore} src tests
    ament_copyright src tests
  '';

  testTools = [
    python3Packages.pytest
    python3Packages.pytest-cov
  ]
  ++ checkDependencies;

  package = python3Packages.buildPythonApplication (
    removeAttrs args [
      "src"
      "checkDependencies"
      "shellPackages"
    ]
    // {
      pname = project.name;
      inherit (project) version;
      pyproject = true;

      # Only what the build needs, so editing docs or caches does not rebuild the package.
      src = lib.fileset.toSource {
        root = src;
        fileset = lib.fileset.unions [
          (src + "/pyproject.toml")
          (src + "/README.md")
          (src + "/src")
          (src + "/tests")
        ];
      };

      build-system = [ python3Packages.hatchling ];
      inherit dependencies;

      nativeCheckInputs = [
        python3Packages.pytestCheckHook
        python3Packages.mypy
        python3Packages.ruff
      ]
      ++ rosLintTools
      ++ testTools;

      # Lint and types are part of the build: a finding fails the build like a failing test.
      preCheck = ''
        ruff check --no-cache .
        ruff format --check --no-cache .
        mypy --cache-dir=/dev/null
        ${rosLint}
      '';

      pythonImportsCheck = [ importName ];

      meta = {
        inherit (project) description;
      }
      // (args.meta or { });

      passthru = {
        inherit devShell;
        # The ROS compliance commands, for the dev shell's `ros-lint`.
        inherit rosLint;
      };
    }
  );

  # The dev shell: the same Python and tools as the build, with the package installed editable from
  # src/, so `pytest`, `mypy` and `ruff` give the results the build gives.
  python = python3Packages.python.withPackages (
    _:
    dependencies
    ++ testTools
    ++ rosLintTools
    ++ [
      python3Packages.hatchling
      python3Packages.mypy
    ]
  );
  # `ros-lint` in the dev shell runs the same ROS compliance check as the build.
  ros-lint = writeShellScriptBin "ros-lint" ("set -e\n" + rosLint);
  devShell = mkShell {
    name = "${project.name}-dev";
    packages = [
      python
      python3Packages.ruff
      ros-lint
    ]
    ++ shellPackages;

    # Rebuild the venv whenever the pinned Python changes. Runs from the package folder.
    shellHook = ''
      if [ -f pyproject.toml ]; then
        if [ "$(cat .venv/.nix-python 2>/dev/null)" != "${python}" ]; then
          rm -rf .venv
          ${python}/bin/python -m venv --system-site-packages .venv
          PIP_DISABLE_PIP_VERSION_CHECK=1 .venv/bin/pip install --quiet --no-deps \
            --no-build-isolation --editable .
          echo "${python}" > .venv/.nix-python
        fi
        source .venv/bin/activate
      fi
    '';
  };
in
if failed == [ ] then
  package
else
  throw "${project.name}/pyproject.toml is below the Python standard (CONTRIBUTING.md). Set: ${
    lib.concatMapStringsSep "; " (rule: rule.msg) failed
  }"
