# mk-kev-dev

Sets up a project's dev shell in one command: writes the project's `.envrc` pointing at this
machine's shells checkout, and adds a new shell there when the project needs its own.

## Usage

```bash
mk-kev-dev init                                # kev-dev shell for the current folder
mk-kev-dev init ~/src/robot                    # for another folder (made if missing)
mk-kev-dev init --shell i3-scripts             # an existing shell
mk-kev-dev init --new robot -l cpp -l python   # add shell "robot", then use it
mk-kev-dev shells                              # shells and languages to pick from
mk-kev-dev where                               # the profile and repos this machine uses
```

`init` then runs `direnv allow`, so the shell loads on the next `cd` there. `mk-kev-dev <command>
--help` lists every option.

## What `init` does

1. Finds the repos (below) and checks the shell: `--shell` must exist, `--new` must not, and its
   languages must be files in `src/devshells/languages/`.
2. Warns about uncommitted changes in the repos the shell is built from, and asks
   "Are you sure?". No answer changes nothing. `--yes` skips the question, not the warning.
3. With `--new`, adds a `mkKevShell` entry to the shells file and formats it with nixfmt. It does
   not commit: that is yours to do.
4. Writes `.envrc` (never over an existing one without `--force`), for example:

   ```bash
   use flake "$HOME/src/my_nix_configs#robot"
   ```

   Paths under your home folder are written as `$HOME/...`. Entering the shell adds `.envrc` to
   `.git/info/exclude` (src/devshells/README.md), so it never shows in `git status`.

## Finding the repos

The checkouts are in different places on different machines, so each is found, never assumed:

| Repo | Given by | Else |
|---|---|---|
| my_nix_configs | `--configs PATH` | `$KEV_DEV_CONFIGS`, else a search of `~` (3 levels) for `flake.nix` with `src/devshells/shells.nix` |
| kev_dev_project_specific (work) | `--shells-repo PATH` | `$KEV_DEV_PROJECT_SPECIFIC`, else a search of `~` for `flake.nix` with `nix/shells.nix` |

Two checkouts found is an error that lists them: set the variable to pick one.

## Personal and work machines

| Profile | New shells go in | `.envrc` for a new shell |
|---|---|---|
| `personal` | my_nix_configs, `src/devshells/shells.nix` | `use flake "<configs>#<shell>"` |
| `work` | kev_dev_project_specific, `nix/shells.nix` | `use flake "<work repo>#<shell>" --override-input my-nix-configs "path:<configs>"` |

The generic `kev-dev` shell always comes from my_nix_configs. The profile is `--profile`, else
`~/.config/mk-kev-dev/config.toml`, which home-manager writes from `hostSettings.isPersonal`
(`src/modules/mk-kev-dev.nix`), else `personal`. Everything that differs between the two is in
`src/mk_kev_dev/profiles.py`, so adapting the work side is a change there only.

## Development

`task mk-kev-dev:check` runs lint, types and the tests. The tests use real git and nixfmt on
temporary repos. Only nix is faked, as it cannot run in the build sandbox.
