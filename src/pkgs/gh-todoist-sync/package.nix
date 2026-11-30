{
  lib,
  buildPythonApplication,
  hatchling,
  click,
  httpx,
  todoist-api-python,
  tomli-w,
  pytestCheckHook,
  pytest-cov,
  ruff,
  gh,
}:
let
  # pyproject.toml is the single source of the version.
  pyproject = lib.importTOML ./pyproject.toml;
in
buildPythonApplication {
  pname = pyproject.project.name;
  inherit (pyproject.project) version;
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      ./pyproject.toml
      ./README.md
      ./src
      ./tests
    ];
  };

  build-system = [ hatchling ];

  dependencies = [
    click
    httpx
    todoist-api-python
    tomli-w
  ];

  nativeCheckInputs = [
    pytestCheckHook
    pytest-cov
    ruff
  ];

  # Lint is part of the build: a ruff failure fails the build like a test failure.
  preCheck = ''
    ruff check --no-cache .
    ruff format --check --no-cache .
  '';

  pythonImportsCheck = [ "gh_todoist_sync" ];

  # The tool shells out to gh, so pin it on PATH rather than trusting the user's PATH.
  makeWrapperArgs = [
    "--prefix"
    "PATH"
    ":"
    (lib.makeBinPath [ gh ])
  ];

  meta = {
    description = pyproject.project.description;
    mainProgram = "gh-todoist-sync";
  };
}
