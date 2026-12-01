# Kev Dev
This is my development environment that I like to use, but is not project specific.
So it mostly contains my current favorite modal editor, helix, and supporting programs.

## How it works
We use a combination of nix flake dev shells and [direnv](https://direnv.net/)to automatically enable a fully deterministic dev environment.
I followed [Effortless dev environments with Nix and direnv](https://determinate.systems/posts/nix-direnv/).
In additon I use [nix-direnv](https://github.com/nix-community/nix-direnv) an extension of direnv to improve performance with nix flakes.
When you cd into the directory it automatically activates the deterministic environment.

The shell lives in [my_nix_configs](https://github.com/fnivek/my_nix_configs) as `devShells.<system>.kev-dev`.
Point a project's `.envrc` at your local checkout, so the shell matches the system you switched to:

```
use flake "$HOME/projects/my_nix_configs#kev-dev"
```

The shell follows whatever branch that checkout has, so switch back to `main` after testing a branch.
Run `kevdev-refresh` after editing the shell or switching branches: nix-direnv only notices changes to
`flake.nix` and `flake.lock` on its own.

Where there is no local checkout, or in a shared repo, use GitHub instead, and `kevdev-refresh --github`
to pick up new pushes:

```
use flake github:fnivek/my_nix_configs#kev-dev
```

Or enter it once with `nix develop ~/projects/my_nix_configs#kev-dev`.

## Environment
### Helix - modal editor
Using the version in the repo flake's `nixpkgs-unstable` input.
Languages servers are installed for:
* yaml
* toml
* json
* nix
* bash

### go-task - replacement for make
I use task across most projects so I include the latest version globaly.
