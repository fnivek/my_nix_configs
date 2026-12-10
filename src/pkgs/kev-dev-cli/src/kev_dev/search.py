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
"""Search the nixpkgs the shells are built from, for the names kev-dev add and --pkg take."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import TYPE_CHECKING

from kev_dev import tools
from kev_dev.status import SHELLS_NIXPKGS

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from kev_dev.tools import Runner

# nix search names a package legacyPackages.<system>.<attribute path>.
PREFIX = re.compile(r'^legacyPackages\.[^.]+\.')


@dataclass(frozen=True)
class Package:
    """
    One search result.

    :ivar attr: the attribute path, as a shell file's packages list takes it
    :ivar version: its version, may be empty
    :ivar description: its one-line description, may be empty
    """

    attr: str
    version: str
    description: str


def rank(package: Package, terms: Sequence[str]) -> tuple[int, int, str]:
    """
    Order results: an attribute named exactly a term first, then top-level ones, then by name.

    :param package: a result
    :param terms: the search terms
    :return: the sort key
    """
    last = package.attr.rsplit('.', 1)[-1].lower()
    exact = 0 if last in {term.lower() for term in terms} else 1
    return exact, package.attr.count('.'), package.attr


def search(configs: Path, terms: Sequence[str], runner: Runner | None = None) -> list[Package]:
    """
    Search the nixpkgs locked in the configs' flake.lock (the shells' nixpkgs).

    The first search of a nixpkgs revision takes about a minute. nix caches it after that.

    :param configs: the my_nix_configs checkout
    :param terms: regular expressions, all of which must match the name or description
    :param runner: runs nix (tools.run when None)
    :return: the matches, best first
    """
    output = (runner or tools.run)(
        [
            'nix',
            'search',
            '--inputs-from',
            f'path:{configs}',
            SHELLS_NIXPKGS,
            *terms,
            '--json',
        ]
    )
    found: dict[str, dict[str, str]] = json.loads(output or '{}')
    packages = [
        Package(
            PREFIX.sub('', attr),
            str(fields.get('version', '')),
            str(fields.get('description', '')),
        )
        for attr, fields in found.items()
    ]
    return sorted(packages, key=lambda package: rank(package, terms))
