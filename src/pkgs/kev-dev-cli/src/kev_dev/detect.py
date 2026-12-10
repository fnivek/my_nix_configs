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
Guess a project's languages from its files: extensions, well-known file names and shebangs.

In a git repo the files are what git lists (tracked, and untracked but not ignored), so build
output and vendored folders stay out. Elsewhere the folder is walked, skipping hidden and build
folders. Only languages the configs repo has a module for count.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import subprocess
from typing import TYPE_CHECKING

from kev_dev.locate import SKIP

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

EXTENSIONS = {
    '.py': 'python',
    '.pyi': 'python',
    '.rs': 'rust',
    '.c': 'cpp',
    '.cc': 'cpp',
    '.cpp': 'cpp',
    '.cxx': 'cpp',
    '.h': 'cpp',
    '.hh': 'cpp',
    '.hpp': 'cpp',
    '.hxx': 'cpp',
    '.nix': 'nix',
    '.sh': 'bash',
    '.bash': 'bash',
    '.json': 'json',
    '.md': 'markdown',
    '.toml': 'toml',
    '.yaml': 'yaml',
    '.yml': 'yaml',
    '.tcl': 'tcl',
    '.rdl': 'systemrdl',
    '.xml': 'xml',
    '.urdf': 'xml',
    '.xacro': 'xml',
    '.dockerfile': 'docker',
}
NAMES = {
    'Dockerfile': 'docker',
    'Containerfile': 'docker',
    'Cargo.toml': 'rust',
    'pyproject.toml': 'python',
    'setup.py': 'python',
    'package.xml': 'xml',
    'CMakeLists.txt': 'cpp',
}
# The interpreter in a shebang (`#!/usr/bin/env python3`, `#!/bin/bash`).
INTERPRETERS = {
    'python': 'python',
    'python3': 'python',
    'bash': 'bash',
    'sh': 'bash',
    'tclsh': 'tcl',
    'wish': 'tcl',
}
# Enough to read a shebang line.
SHEBANG_BYTES = 128
# A walk outside git stops here, so a huge folder cannot hang the command.
MAX_FILES = 20000


def files(root: Path) -> list[Path]:
    """
    List the project's files.

    :param root: the project folder
    :return: the files, relative to the root
    """
    try:
        output = subprocess.run(  # noqa: S603 (fixed git arguments, no shell)
            [  # noqa: S607 (git from the wrapper's PATH)
                'git',
                '-C',
                str(root),
                'ls-files',
                '-z',
                '--cached',
                '--others',
                '--exclude-standard',
            ],
            capture_output=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return list(_walk(root))
    return [Path(name) for name in output.decode().split('\0') if name]


def _walk(root: Path) -> Iterator[Path]:
    count = 0
    stack = [root]
    while stack:
        folder = stack.pop()
        try:
            children = sorted(folder.iterdir())
        except OSError:
            continue
        for child in children:
            if child.name.startswith('.') or child.name in SKIP or child.is_symlink():
                continue
            if child.is_dir():
                stack.append(child)
            elif child.is_file():
                if count >= MAX_FILES:
                    return
                count += 1
                yield child.relative_to(root)


def shebang(path: Path) -> str | None:
    """
    Name the language of a script's shebang.

    :param path: the file
    :return: the language, or None without a known shebang
    """
    try:
        with path.open('rb') as file:
            first = file.read(SHEBANG_BYTES).split(b'\n', 1)[0].decode(errors='replace')
    except OSError:
        return None
    if not first.startswith('#!'):
        return None
    words = first[2:].split()
    if words and Path(words[0]).name == 'env':
        words = [word for word in words[1:] if not word.startswith('-')]
    return INTERPRETERS.get(Path(words[0]).name) if words else None


def language_of(root: Path, relative: Path) -> str | None:
    """
    Name one file's language.

    :param root: the project folder
    :param relative: the file, relative to the root
    :return: the language, or None
    """
    if relative.name in NAMES:
        return NAMES[relative.name]
    if relative.suffix:
        return EXTENSIONS.get(relative.suffix.lower())
    return shebang(root / relative)


def detect(root: Path, known: Iterable[str]) -> Counter[str]:
    """
    Count the project's files by language.

    :param root: the project folder
    :param known: the languages the configs repo has modules for
    :return: files per language, most first
    """
    allowed = set(known)
    counts: Counter[str] = Counter()
    for relative in files(root):
        language = language_of(root, relative)
        if language in allowed:
            counts[language] += 1
    return counts
