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
"""Which profile this machine uses: the command line, else the config file, else personal."""

from __future__ import annotations

import os
from pathlib import Path
import tomllib
from typing import TYPE_CHECKING

import click
from mk_kev_dev.profiles import PROFILES

if TYPE_CHECKING:
    from collections.abc import Mapping

    from mk_kev_dev.profiles import Profile


def config_path(environ: Mapping[str, str] | None = None) -> Path:
    """
    Return where the config file lives (home-manager writes it, src/modules/mk-kev-dev.nix).

    :param environ: the environment (os.environ when None)
    :return: $XDG_CONFIG_HOME/mk-kev-dev/config.toml, or under ~/.config
    """
    env = os.environ if environ is None else environ
    base = Path(env['XDG_CONFIG_HOME']) if env.get('XDG_CONFIG_HOME') else Path.home() / '.config'
    return base / 'mk-kev-dev' / 'config.toml'


def profile(name: str | None, path: Path | None = None) -> Profile:
    """
    Pick the profile.

    :param name: the --profile option, if given
    :param path: the config file (config_path() when None)
    :return: the profile
    :raises click.ClickException: the config file is unreadable or names an unknown profile
    """
    source = '--profile'
    if name is None:
        file = path or config_path()
        try:
            config = tomllib.loads(file.read_text())
        except FileNotFoundError:
            config = {}
        except (OSError, tomllib.TOMLDecodeError) as error:
            message = f'cannot read {file}: {error}'
            raise click.ClickException(message) from None
        name = str(config.get('profile', 'personal'))
        source = str(file)
    if name not in PROFILES:
        message = (
            f'unknown profile {name!r} (from {source}), expected one of {", ".join(PROFILES)}'
        )
        raise click.ClickException(message)
    return PROFILES[name]
