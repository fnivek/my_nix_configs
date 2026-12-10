# Copyright 2026 Kevin French
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
Where shells live on each kind of machine, and the .envrc that points at them.

Two repos matter. The configs repo (my_nix_configs) holds the shell mechanism and the generic
kev-dev shell, on every machine. The shells repo is where a new project-specific shell is added:
the configs repo itself on personal machines, kev_dev_project_specific at work. Everything that
differs between the two kinds of machine is in PROFILES, so adapting one is a change here only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class RepoKind:
    """
    A repo the tool finds on disk.

    :ivar name: what messages call it
    :ivar env_var: environment variable that gives its path
    :ivar markers: files (relative to the root) that identify a checkout
    """

    name: str
    env_var: str
    markers: tuple[str, ...]

    def matches(self, path: Path) -> bool:
        """
        Tell whether a directory is a checkout of this repo.

        :param path: the directory
        :return: True when every marker (a file or folder) exists in it
        """
        return all((path / marker).exists() for marker in self.markers)


CONFIGS = RepoKind(
    name='my_nix_configs',
    env_var='KEV_DEV_CONFIGS',
    markers=('flake.nix', 'src/devshells/lib/load-shells.nix'),
)
PROJECT_SPECIFIC = RepoKind(
    name='kev_dev_project_specific',
    env_var='KEV_DEV_PROJECT_SPECIFIC',
    markers=('flake.nix', 'shells'),
)

# The generic shell, in the configs repo on every machine.
GENERIC_SHELL = 'kev-dev'
# The configs repo's languages, one file each (src/devshells/README.md).
LANGUAGES_DIR = 'src/devshells/languages'


@dataclass(frozen=True)
class Profile:
    """
    One kind of machine.

    :ivar name: personal or work
    :ivar shells_repo: where new project-specific shells go
    :ivar shells_dir: the folder in that repo with a file per shell (lib/load-shells.nix)
    :ivar overrides_configs: the shells repo takes the configs repo as its `my-nix-configs` input,
        pointed at the local checkout
    """

    name: str
    shells_repo: RepoKind
    shells_dir: str
    overrides_configs: bool

    def flake_args(self, configs: Path) -> list[str]:
        """
        Return the extra nix arguments for a flake in the shells repo.

        :param configs: the configs checkout
        :return: arguments for nix eval, nix develop or `use flake`
        """
        if not self.overrides_configs:
            return []
        return ['--override-input', 'my-nix-configs', f'path:{configs}']


PROFILES = {
    'personal': Profile(
        name='personal',
        shells_repo=CONFIGS,
        shells_dir='src/devshells/shells',
        overrides_configs=False,
    ),
    # Shells built on this repo's mechanism through lib.devshells, with `devShells = loadShells
    # ./shells;` (src/devshells/README.md, "Shells kept in another repo").
    'work': Profile(
        name='work',
        shells_repo=PROJECT_SPECIFIC,
        shells_dir='shells',
        overrides_configs=True,
    ),
}
