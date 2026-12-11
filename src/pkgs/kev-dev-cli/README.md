# kev-dev

Creates and edits per-project Nix dev shells that live outside the project, in my_nix_configs (or
kev_dev_project_specific at work): nothing is committed to the project, so it works in any repo.

## Usage

```bash
kev-dev create                          # a shell for this folder: languages detected,
                                        # named after the git repo (else the folder)
kev-dev create ~/src/robot -p cmake     # another folder, with an extra package
kev-dev create --name arm -l cpp        # choose the name and the languages
kev-dev create --commit                 # also commit the new shell file
kev-dev create --shell kev-dev          # use an existing shell (kev-dev: every language)
kev-dev add ripgrep -l rust             # add packages and languages to this project's shell
kev-dev add -s 'refresh=task clean build' -e MODE=dev   # a project command, a variable
kev-dev add -k 'source .venv/bin/activate'             # a hook, run each time it loads
kev-dev remove ripgrep -e MODE          # take them out again
kev-dev search ripgrep                  # find a package's name for add and --pkg
kev-dev run refresh                     # a project command, without direnv
kev-dev run -- pytest -x                # any command in the project's shell
kev-dev edit                            # open the shell's file in $EDITOR (--nix: the .nix)
kev-dev rename arm2                     # rename this project's shell (files and .envrc)
kev-dev delete                          # delete this project's shell and its .envrc (asks)
kev-dev delete old-robot                # delete a shell by name, touching no project
kev-dev info                            # what this project's shell is and is built from
kev-dev doctor                          # check nix, direnv and the repos, with fixes
kev-dev shells                          # the shells and languages there are
kev-dev where                           # the profile and repos this machine uses, and how found
kev-dev where --forget                  # search for the repos again next time
```

`kev-dev <command> --help` lists every option. Tab completion (bash, zsh, fish) comes with the
package, and completes shell names and languages.

## Finding packages

`kev-dev search TERM...` searches the nixpkgs the shells are built from (`nixpkgs-unstable` as
my_nix_configs' `flake.lock` pins it), so what it finds is what a shell can have. Each TERM is a
regular expression matched against names and descriptions, and all must match. It prints the
attribute path `kev-dev add` and `--pkg` take, the version and the description, the exact name
first, at most 20 (`-n 0` for all). The first search of a nixpkgs revision takes about a minute,
then nix's cache makes it a few seconds.

## Running without direnv

`kev-dev run COMMAND` runs a command in the project's shell where direnv is not loaded: a script,
ssh, another shell. The shell's hook runs in the project root, as under direnv, and the command in
the folder `run` was called from (project commands always run from the root). The banner and the
command menu go to stderr, so stdout is the command's own, and the exit code is the command's.
Options for the command go after `--`. `kev-dev run` alone lists the project commands.

## Renaming and deleting

`kev-dev rename NEW` moves the project's shell files (`.toml`, and `.nix` if there is one) in the
shells repo, staged as a rename, and points the project's `.envrc` at the new name. nix checks
the renamed shell, and a refusal puts everything back. The shared `kev-dev` and `default`
shells, and shells written by hand in Nix, are not renamed. Another project using the shell needs
`kev-dev create --shell NEW --force`.

`kev-dev delete` lists the project's shell files and its `.envrc`, asks, then deletes them, staged
(`--keep-envrc` keeps the `.envrc`, `--yes` does not ask). `kev-dev delete NAME` deletes a shell
by name and touches no project. The project's `.direnv/` is direnv's cache: deleting it lets nix
garbage-collect the shell. Both take `--commit`.

## Checking

`kev-dev info` shows the project's shell: its file, kind, languages, packages, env and commands,
the shells repo's commit (and whether it has uncommitted changes, which the shell is built from
too), the pinned nixpkgs, and whether direnv allows the `.envrc`. `kev-dev doctor` checks nix
(with flakes), direnv, nix-direnv, the repos and the project's shell, and says how to fix each
failure. It exits 1 when one fails.

## What `create` does

1. Picks the shell's name: `--name`, else the `origin` remote's repo name (`Robot_Arm.git` gives
   `robot-arm`), else the folder's name.
2. Picks its languages: `-l` (repeat), else those detected from the files: extensions, well-known
   names (`Dockerfile`, `Cargo.toml`, `pyproject.toml`, ...) and shebangs (`#!/usr/bin/env
   python3`). In a git repo only what git lists counts, so ignored build output does not.
   `--no-detect` gives none.
3. Warns about uncommitted changes in the repos the shell is built from, and asks "Are you sure?".
   No answer writes nothing at all. `--yes` skips the question, not the warning.
4. Makes the folder a git repo if it is not one (`--no-git` leaves it).
5. Writes `src/devshells/shells/<name>.toml` (languages, `-p` packages), stages it (a git flake
   only sees files git knows) and evaluates it with nix, undoing everything if nix refuses it (a
   package that does not exist). `--commit` commits that file alone.
6. Writes `.envrc` (never over one without `--force`), for example
   `use flake "$HOME/src/my_nix_configs#robot-arm"`, and runs `direnv allow`.

## Changing a shell

`add` and `remove` change the shell of the project around the current folder (`-C DIR` for
another), found from its `.envrc`:

| Option | Changes |
|---|---|
| `PKG`... | `packages`, nixpkgs attribute paths (`ripgrep`, `python3Packages.numpy`) |
| `-l LANG` | `languages` |
| `-e KEY=VALUE` (`remove`: `-e KEY`) | `[env]`, environment variables |
| `-s NAME=COMMAND` (`remove`: `-s NAME`) | `[scripts]`, project commands run from the root |

The file keeps its comments and layout. The change is staged and checked with nix, and undone if
nix refuses it. Other uncommitted work in the shells repo is warned about, with the same question
as `create`. `--commit` commits the file. `.envrc` is touched so direnv reloads the shell on the
next prompt.

`edit` opens the TOML file, or with `--nix` the `.nix` file of extra arguments (made from a
template when missing), for anything TOML cannot say. A shell written by hand in Nix (`kev-dev`
itself) can only be changed with `edit`. The format is in `src/devshells/README.md`.

## Finding the repos

The checkouts are in different places on different machines, so each is found, never assumed:

| Repo | Given by | Else |
|---|---|---|
| my_nix_configs | `--configs PATH` | `$KEV_DEV_CONFIGS`, else the saved checkout, else a search of `~` (3 levels) for `flake.nix` with `src/devshells/lib/load-shells.nix` |
| kev_dev_project_specific (work) | `--shells-repo PATH` | `$KEV_DEV_PROJECT_SPECIFIC`, else the saved checkout, else a search of `~` for `flake.nix` with `shells/` |

A checkout the search finds is saved in `~/.local/state/kev-dev/repos.toml` (`$XDG_STATE_HOME`),
so the search runs once per machine. A saved checkout is used while it is still the repo: one that
moved is searched for again. `kev-dev where` says how each repo was found, and
`kev-dev where --forget` clears the saved ones, after a second clone for instance. Two checkouts
found by a search is an error that lists them: set the variable to pick one.

## Personal and work machines

| Profile | New shells go in | `.envrc` |
|---|---|---|
| `personal` | my_nix_configs, `src/devshells/shells/` | `use flake "<configs>#<shell>"` |
| `work` | kev_dev_project_specific, `shells/` | `use flake "<work repo>#<shell>" --override-input my-nix-configs "path:<configs>"` |

The work repo loads its folder with this repo's mechanism: `devShells = loadShells ./shells;`
(`lib.devshells`). The generic `kev-dev` shell always comes from my_nix_configs. The profile is
`--profile`, else `~/.config/kev-dev/config.toml`, which home-manager writes from
`hostSettings.isPersonal` (`src/modules/kev-dev.nix`), else `personal`. Everything that differs
between the two is in `src/kev_dev/profiles.py`.

## Development

`task kev-dev-cli:check` runs lint, types and the tests. The package (and its folder) is
`kev-dev-cli`, the command `kev-dev`: the name `kev-dev` belongs to the general dev shell. The tests use real git on temporary repos in
a fake home folder. Only nix is faked, as it cannot run in the build sandbox.
