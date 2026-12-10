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
kev-dev shells                          # the shells and languages there are
kev-dev where                           # the profile and repos this machine uses
```

`kev-dev <command> --help` lists every option.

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

Edit the shell later in its TOML file: kind, languages, packages, env and project commands
(`[scripts]`), see `src/devshells/README.md`.

## Finding the repos

The checkouts are in different places on different machines, so each is found, never assumed:

| Repo | Given by | Else |
|---|---|---|
| my_nix_configs | `--configs PATH` | `$KEV_DEV_CONFIGS`, else a search of `~` (3 levels) for `flake.nix` with `src/devshells/lib/load-shells.nix` |
| kev_dev_project_specific (work) | `--shells-repo PATH` | `$KEV_DEV_PROJECT_SPECIFIC`, else a search of `~` for `flake.nix` with `shells/` |

Two checkouts found is an error that lists them: set the variable to pick one.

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
