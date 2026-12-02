# Python: ruff (lint, format, LSP) and pylsp (completion, goto). Both read the project's own
# pyproject.toml. The interpreter, mypy and pytest come from the project's environment (a Python
# package's devShell), so they see its dependencies. pylsp follows the activated venv.
{ pkgs, ... }:
{
  packages = [
    pkgs.ruff
    pkgs.python3Packages.python-lsp-server
  ];
  helix.languages = {
    language = [
      {
        name = "python";
        language-servers = [
          "pylsp"
          "ruff"
        ];
        auto-format = true;
      }
    ];
    language-server = {
      ruff = {
        command = "ruff";
        args = [ "server" ];
      };
      # ruff does linting, so pylsp's own linters stay off.
      pylsp.config.pylsp.plugins = {
        pycodestyle.enabled = false;
        pyflakes.enabled = false;
        mccabe.enabled = false;
        autopep8.enabled = false;
        yapf.enabled = false;
      };
    };
  };
  vscodeExtensions = [
    "ms-python.python"
    "charliermarsh.ruff"
  ];
}
