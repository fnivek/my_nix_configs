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
Change a shell's TOML file in place, keeping its comments and layout (tomlkit).

Lists (languages, packages) stay sorted and without repeats. hooks keeps its order, since the
hooks run in turn. Tables (env, scripts) are created when first needed and dropped when emptied.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import click
import tomlkit
from tomlkit import items

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from tomlkit.toml_document import TOMLDocument


def load(path: Path) -> TOMLDocument:
    """
    Read a shell file.

    :param path: the file
    :return: the document
    """
    return tomlkit.parse(path.read_text())


def dump(document: TOMLDocument) -> str:
    """
    Write a shell file back out.

    :param document: the document
    :return: its text, with the comments and layout it had
    """
    return tomlkit.dumps(document)


def _array(values: Iterable[str], *, ordered: bool = False) -> items.Array:
    array = tomlkit.array()
    array.extend(list(dict.fromkeys(values)) if ordered else sorted(set(values)))
    return array


def add_list(
    document: TOMLDocument, key: str, values: Iterable[str], *, ordered: bool = False
) -> list[str]:
    """
    Add values to a list (languages, packages, hooks).

    :param document: the shell file
    :param key: the list's key
    :param values: what to add
    :param ordered: keep the order, adding at the end, rather than sort
    :return: the values that were not there yet
    """
    current = [str(value) for value in document.get(key, [])]
    new = [value for value in dict.fromkeys(values) if value not in current]
    if new:
        document[key] = _array([*current, *new], ordered=ordered)
    return new


def remove_list(
    document: TOMLDocument, key: str, values: Iterable[str], *, ordered: bool = False
) -> list[str]:
    """
    Remove values from a list.

    :param document: the shell file
    :param key: the list's key
    :param values: what to remove
    :param ordered: keep the order of the rest rather than sort, and drop the key when emptied
    :return: the values that were there
    """
    current = [str(value) for value in document.get(key, [])]
    gone = [value for value in dict.fromkeys(values) if value in current]
    rest = [value for value in current if value not in gone]
    if gone and ordered and not rest:
        del document[key]
    elif gone:
        document[key] = _array(rest, ordered=ordered)
    return gone


def pairs(texts: Iterable[str], option: str) -> dict[str, str]:
    """
    Split KEY=VALUE options.

    :param texts: the option values
    :param option: the option's name, for errors
    :return: value by key
    :raises click.BadParameter: a text has no =, or an empty key
    """
    result: dict[str, str] = {}
    for text in texts:
        key, sep, value = text.partition('=')
        if not sep or not key.strip():
            message = f'{text!r}: use KEY=VALUE'
            raise click.BadParameter(message, param_hint=f"'{option}'")
        result[key.strip()] = value
    return result


def set_table(document: TOMLDocument, table: str, values: dict[str, str]) -> list[str]:
    """
    Set keys in a table (env, scripts), creating it when needed.

    :param document: the shell file
    :param table: the table's name
    :param values: value by key
    :return: the keys set
    """
    if not values:
        return []
    if table not in document:
        document[table] = tomlkit.table()
    section = document[table]
    for key, value in values.items():
        section[key] = value
    return list(values)


def unset_table(document: TOMLDocument, table: str, keys: Iterable[str]) -> list[str]:
    """
    Remove keys from a table, and the table when it is left empty.

    :param document: the shell file
    :param table: the table's name
    :param keys: the keys
    :return: the keys that were there
    """
    section = document.get(table)
    if section is None:
        return []
    gone = [key for key in dict.fromkeys(keys) if key in section]
    for key in gone:
        del section[key]
    if not section:
        del document[table]
    return gone
