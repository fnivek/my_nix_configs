# Dev shells

Every dev shell in this repo is built by one mechanism, `mkKevShell`, so they all work the same
way. Adapted from the work repo's project-specific shells.

| Shell | For |
|---|---|
| `kev-dev` | Any project: every language below, plus Python's standard toolset and a Rust toolchain |
| `default` | This repo (`nix develop` at the root): every language and the repo's tools |
| `<python package>` | One Python package (`i3-scripts`, `gh-todoist-sync`): its pinned Python with the package installed editable, plus the editor layer |
| `vm` | The assistant VM commands (see `src/vm/README.md`) |
| `example-devcontainer` | Template for a project whose toolchain lives in a team dev container |

## Using a shell

`kev-dev create` in the project does all of this: it adds the project's shell to `shells/`
(languages detected from its files) and writes `.envrc`. See `src/pkgs/kev-dev-cli/README.md`.

By hand: `.envrc` in the project, pointing at your local checkout, so the shell matches the system you
switched to:

```bash
use flake "$HOME/src/my_nix_configs#kev-dev"
```

Then `direnv allow`. Without a local checkout, `use flake github:fnivek/my_nix_configs#kev-dev`,
and `kevdev-refresh --github` to pick up new pushes. Run `kevdev-refresh` after editing a shell or
switching branches: nix-direnv only notices changes to `flake.nix` and `flake.lock` on its own. Or
enter a shell once with `nix develop ~/src/my_nix_configs#<shell>`.

## What entering a shell does

- Puts Helix (with the languages' extra grammars, see below), the base tools (`base.nix`: git,
  task, direnv, ...) and the tools of the shell's languages on PATH, with the project's own
  environment when the shell has one (`inputsFrom`).
- Writes `.helix/config.toml` and `.helix/languages.toml` in the directory you entered from:
  `helix.nix` defaults, then each language's settings, then the shell's own overrides.
- Adds those files, `.envrc` and `.direnv` to `.git/info/exclude`, anchored at that directory.
  Never the shared `.gitignore`, and nothing shows in `git status`.

Do not edit generated files: they are rewritten on the next entry. Change the Nix files instead.

## A project's standards stay in the project

Shells generate only personal files: the Helix config and a devcontainer's `devcontainer.json`.
A project's standards, such as `pyproject.toml` (ruff, mypy, pytest), `.clang-format`,
`.clang-tidy`, `.clangd`, live in the project's repo and are versioned with it. The one exception
is ROS 2's own style, which ROS packages take from ament_lint rather than their repo: the `cpp`
language pins ament's configuration for that reason. The tools a shell
provides read them there: ruff's server reads the nearest `pyproject.toml`, clangd reads
`.clang-format` and `.clang-tidy`. So the editor, the command line and CI apply the same rules.

## Adding a shell

Each general shell is a file in `shells/`, named after the shell. `lib/load-shells.nix` loads the
folder, so adding a shell edits nothing else. Three shapes:

| Files | For |
|---|---|
| `<name>.toml` | Most shells: data only. `kev-dev` writes and edits these |
| `<name>.toml` and `<name>.nix` | The data, plus arguments TOML cannot say. The `.nix` values win |
| `<name>.nix` alone | A shell written by hand (`kev-dev`, `default`, `example-devcontainer`) |

```toml
# shells/robot.toml
kind = "kev"                      # kev (default), devcontainer, ros2 or moveit-pro
languages = ["cpp", "python"]     # files in languages/
packages = ["cmake", "python3Packages.numpy"]   # nixpkgs attribute paths
description = "The robot arm"     # optional, for people
hooks = ["make setup"]            # run in order each time the shell loads, in the root

[env]                             # environment variables in the shell
ROS_DOMAIN_ID = "7"

[scripts]                         # project commands, run from the project root
refresh = "kevdev-refresh && docker build --no-cache . && make clean && make"
test = { exec = "task test", description = "Run the tests" }
```

```nix
# shells/robot.nix: extra arguments for the kind's builder
{ pkgs, ... }:
{
  helix.config.editor.rulers = [ 120 ];   # overrides, same shape as helix.nix
}
```

```nix
# shells/hand-made.nix: a whole shell
{ pkgs, mkKevShell, ... }:
mkKevShell {
  name = "hand-made";
  languages = [ "rust" ];
}
```

A `.nix` file is called with `pkgs`, `lib`, `mkKevShell`, `mkDevcontainerShell`, `mkRos2Shell`,
`mkMoveItProShell` and `languageModules`. Any other TOML key goes to the kind's builder as an
argument (`image`, `prefix` for a devcontainer). For the `kev` kind an unknown key is an error,
since mkKevShell would quietly turn it into an environment variable. An unknown kind or package
is an error too, naming the shell.

A shell around one package or tool (a Python package, the VM) is made in `flake.nix`, from the
package's own environment: `mkKevShell { name; languages; inputsFrom = [ package.devShell ]; }`.
Every Python package gets one on its own (see CONTRIBUTING.md).

`mkKevShell` arguments, all optional except `name`: `languages`, `packages`, `inputsFrom`,
`helix`, `files` (more generated files, `{ path; format = "toml" | "json"; data; }`),
`gitExcludes`, `shellHook`, `scripts`, and anything else `mkShell` takes.

## Project commands

`scripts` (the `[scripts]` table, or the `scripts` argument) gives a project its own commands
without committing anything to it, for what would be a Taskfile task if the repo were yours. Each
is a command on PATH in the shell that:

- runs from the project root (where the shell was entered, `$KEV_DEV_ROOT`), wherever you call it,
- runs with `set -euo pipefail`, so `refresh` stops at the first failing step,
- is listed with its description (or its command) when the shell loads.

A shell without scripts is unchanged.

In a container shell (devcontainer, ros2, moveit-pro) scripts run on your machine, not in the
container. A step that needs the container goes through `<prefix>dock`:

```toml
[scripts]
refresh = "docker build -t team:latest . && arm-refresh && armdock make"
```

## Hooks

`hooks` (TOML only, the `kev` kind only) is a list of shell commands run in order each time the
shell loads: on entering the project with direnv, and on each `kev-dev run`. They run in the
shell itself, in the project root, after the command menu, so an `export` or a
`source .venv/bin/activate` stays in effect. Keep them quick and safe to repeat. Their output
goes to the terminal on entry and to stderr under `kev-dev run`. A `.nix` file's `shellHook`
replaces them. A shell without hooks is unchanged.

## Adding a language

Add `languages/<name>.nix`. It is found on its own, with no other file to edit:

```nix
{ pkgs, pkgs-stable, ... }:
{
  packages = [ pkgs.some-language-server ];        # tools on PATH
  helix.languages.language = [ { name = "..."; auto-format = true; } ];   # optional
  helix.languages.language-server = { };          # optional
  vscodeExtensions = [ "publisher.extension" ];   # for devcontainer.json, optional
  helixRuntime = drv;   # a grammar and queries Helix lacks, optional (below)
}
```

**A language Helix has no grammar for** (SystemRDL) also sets `helixRuntime`: a derivation holding
`grammars/<name>.so` and `queries/<name>/highlights.scm`. `lib/helix.nix` builds the shell's `hx`
from nixpkgs' Helix with that runtime linked in beside Helix's own, so the grammar and its
highlighting work in every shell that picks the language, the dev container's `hx` included.
It is a wrapper because nixpkgs' `hx` sets `HELIX_RUNTIME` itself, so a shell's `HELIX_RUNTIME`
is ignored, and writing into `~/.config/helix/runtime` would change Helix outside the shell. Two
traps, both handled in `languages/systemrdl.nix`:

- Build the grammar at tree-sitter ABI 14 (`tree-sitter generate --abi 14`). Helix 25.07 skips an
  ABI 15 grammar, and `hx --health` still reports its parser as found.
- A language Helix already has a grammar for (tcl, rust) needs no runtime. Linking a second copy
  fails the build.

Languages today: bash, cpp, docker, json, markdown, nix, python, rust, systemrdl, tcl, toml, xml
(with URDF and xacro), yaml. They follow ROS 2's standards (CONTRIBUTING.md). `cpp` formats with
uncrustify and ament's `ament_code_style.cfg` (pinned from ament_lint, as `ament_uncrustify` does,
also as `ros-format-cpp`), and provides cpplint, cppcheck and clangd. A project with its own
style, such as a `.clang-format`, sets its formatter in its shell's `helix` argument.

| Language | Language server | Also |
|---|---|---|
| `rust` | rust-analyzer | rustfmt, clippy. cargo and rustc come from the project, or kev-dev's |
| `systemrdl` | systemrdl-lsp (from PyPI, built here) | Tree-sitter grammar and highlights, built here (`helixRuntime`) |
| `tcl` | tclsp, from tclint (diagnostics, formatting) | tclint, tclfmt. They read the project's `tclint.toml` |

Not yet: ROS 2 tooling on the host.

## Dev containers

For a project whose toolchain lives in a team image, `mkDevcontainerShell` generates
`.devcontainer/devcontainer.json` and runs Helix inside the container through a `/nix` mount:

```nix
my-project = mkDevcontainerShell {
  name = "my-project";
  image = "team_dev_image:latest";
  prefix = "mp";                         # names the commands
  containerWorkspace = "/path/in/container";
  languages = [ "cpp" "python" ];        # Helix settings, and the json's VS Code extensions
  nixTools = [ pkgs.ripgrep ];           # personal tools on PATH inside the container
  # optional: hxName, remoteUser, workspaceFolder, shellInit, extraPackages, helix, devcontainer
};
```

Commands, named from `prefix`: `<prefix>-up`, `<prefix>-stop`, `<prefix>-refresh` (recreate after
an image or json change), `<prefix>hx` (Helix in the container), `<prefix>-shell`,
`<prefix>dock <cmd>` (run anything in it). The shell lists them when it loads.

The generated json is team-shaped and Nix-free, so it can be committed for teammates who use VS
Code or the devcontainer CLI. The personal mounts (`/nix`, the Helix config, X11) are added by
`<prefix>-up`, never written into the json. `mkRos2Shell` specializes it for a ROS 2 workspace
(`/ws` layout, persistent build, install and log, colcon with a compile database, ament-style
formatting, ROS-sourced pylsp, `ros-build`). `mkMoveItProShell` specializes it for a MoveIt Pro
workspace (the repo mounted at `/home/<username>/user_ws` as `moveit_pro` does, MoveIt's overlays
sourced, C++ formatted by clangd from the workspace's `.clang-format`, `mp-build`, and a
`moveit_pro` wrapper on the system Python). `example-devcontainer` is a working template.

## Adding a kind of shell

A new kind (a shell around a Makefile project, ...) is a new file in
`lib/` built on `mkKevShell` or `mkDevcontainerShell`, exported from `default.nix`. The existing
kinds do not change. `lib/ros2.nix` is the example.

## Shells kept in another repo

A repo of shells that do not belong here (work projects) builds them on this mechanism through
the flake's `lib.devshells.<system>`: `pkgs`, `mkKevShell`, `mkDevcontainerShell`, `mkRos2Shell`,
`mkMoveItProShell`, `languageModules` and `loadShells` (`devShells = loadShells ./shells;` loads
a folder laid out as above). Its `.envrc` points the input at the local checkout, so
its shells match the system you switched to:

```bash
use flake /path/to/other-repo#<shell> \
  --override-input my-nix-configs "path:$HOME/src/my_nix_configs"
```

## Where tools go

From the work repo. Three questions decide it: who needs it (the team: the project's repo or
image. Just me: here), where it runs (host: shell packages. Container: the image or `nixTools`),
and does it need the container's environment (its Python packages, ROS libraries, apt packages:
then the image, no exceptions).

| What | Where |
|---|---|
| Compilers, debuggers, build tools | The team image (or the project's flake) |
| Linters and formatters CI enforces | The team image, so the editor matches CI exactly |
| Their settings (`pyproject.toml`, `.clang-format`) | The project's repo |
| LSPs that inspect the environment (pylsp, clangd in a container) | Where the environment is: the image, or the project's shell |
| Self-contained personal tools (ripgrep, lazygit) | `nixTools`, or a shell's `packages` |
| Editor behavior for every project | `helix.nix` |
| Editor behavior for one language | `languages/<name>.nix` |
| Editor behavior for one project | The shell's `helix` argument |
| Secrets, licenses, user identity | The host environment. Never here, never in the json |

## Checks

`nix flake check` runs `tests.nix`: the shells folder loader on `test-shells/` (a TOML shell, a
TOML shell with its `.nix`, a hand-written shell, and a typo'd key, unknown kind or package
refused), a shell's scripts (run from the root, stop at a failure, listed on entry), its hooks
(run in order in the shell, refused when not a list or on a container kind), entering a
shell in a repo subfolder writes the merged files
and excludes exactly those paths once, a devcontainer json carries the image and the languages'
extensions and no store paths, an unknown language is an error, a MoveIt Pro shell's json and C++
formatter are what MoveIt Pro expects, kev-dev's main tools start, and kev-dev's `hx` loads the
SystemRDL grammar and highlights.
