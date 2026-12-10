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
"""Language detection: extensions, file names, shebangs, and which files count."""

from __future__ import annotations

from pathlib import Path

from kev_dev import detect
import pytest
from tests.conftest import make_repo

KNOWN = ('bash', 'cpp', 'docker', 'python', 'rust', 'tcl', 'toml', 'xml')


@pytest.mark.parametrize(
    ('name', 'text', 'expected'),
    [
        ('a.PY', '', 'python'),
        ('b.hpp', '', 'cpp'),
        ('Dockerfile', '', 'docker'),
        ('Cargo.toml', '', 'rust'),
        ('run', '#!/usr/bin/env python3\n', 'python'),
        ('run', '#!/usr/bin/env -S bash -e\n', 'bash'),
        ('run', '#!/bin/sh\n', 'bash'),
        ('run', '#! /usr/bin/tclsh\n', 'tcl'),
        ('run', '#!/usr/bin/perl\n', None),
        ('run', '#!\n', None),
        ('LICENSE', 'MIT\n', None),
        ('notes.txt', '', None),
    ],
)
def test_language_of(tmp_path: Path, name: str, text: str, expected: str | None) -> None:
    """Each kind of clue names its language, and anything else names none."""
    (tmp_path / name).write_text(text)
    assert detect.language_of(tmp_path, Path(name)) == expected


def test_shebang_of_unreadable_file(tmp_path: Path) -> None:
    """A file that cannot be read has no shebang."""
    assert detect.shebang(tmp_path / 'missing') is None


def test_git_repo_uses_what_git_lists(tmp_path: Path) -> None:
    """In a repo, ignored files do not count and untracked ones do."""
    root = make_repo(tmp_path / 'r', {'a.py': '', '.gitignore': 'out/\n', 'out/x.rs': ''})
    (root / 'new.cpp').write_text('')
    counts = detect.detect(root, KNOWN)
    assert dict(counts) == {'python': 1, 'cpp': 1}


def test_folder_walk_skips_hidden_build_and_links(tmp_path: Path) -> None:
    """Outside git the walk skips hidden and build folders and symlinks."""
    for name in ('a.py', 'sub/b.py', '.hidden/c.py', 'node_modules/d.py', 'build/e.py'):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text('')
    (tmp_path / 'link.py').symlink_to(tmp_path / 'a.py')
    assert dict(detect.detect(tmp_path, KNOWN)) == {'python': 2}


def test_folder_walk_stops_at_the_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A huge folder is cut short instead of read whole."""
    monkeypatch.setattr(detect, 'MAX_FILES', 3)
    for number in range(10):
        (tmp_path / f'f{number}.py').write_text('')
    assert detect.detect(tmp_path, KNOWN)['python'] == 3


def test_unreadable_folder_is_skipped(tmp_path: Path) -> None:
    """A folder that cannot be listed is passed over."""
    (tmp_path / 'ok.rs').write_text('')
    locked = tmp_path / 'locked'
    locked.mkdir()
    locked.chmod(0o000)
    try:
        assert dict(detect.detect(tmp_path, KNOWN)) == {'rust': 1}
    finally:
        locked.chmod(0o755)


def test_only_known_languages_count(tmp_path: Path) -> None:
    """A language without a module in the configs repo is left out."""
    (tmp_path / 'a.md').write_text('')
    (tmp_path / 'b.py').write_text('')
    assert dict(detect.detect(tmp_path, ['python'])) == {'python': 1}
