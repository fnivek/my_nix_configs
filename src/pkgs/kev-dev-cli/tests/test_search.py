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
"""kev-dev search, with nix search faked."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from kev_dev import search, tools
from kev_dev.cli import main
import pytest

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from click.testing import CliRunner
    from tests.conftest import Home

pytestmark = pytest.mark.usefixtures('path_dir')

# What `nix search ... --json` prints, in nix's own (alphabetical) order.
RESULTS = {
    'legacyPackages.x86_64-linux.amber': {
        'description': 'A code search and replace tool, like ripgrep',
        'pname': 'amber',
        'version': '0.6.0',
    },
    'legacyPackages.x86_64-linux.python313Packages.ripgrepy': {
        'description': 'Python interface to ripgrep',
        'pname': 'python3.13-ripgrepy',
        'version': '2.2.0',
    },
    'legacyPackages.x86_64-linux.ripgrep': {
        'description': 'Utility that combines the usability of The Silver Searcher',
        'pname': 'ripgrep',
        'version': '15.1.0',
    },
    'legacyPackages.x86_64-linux.ripgrep-all': {
        'description': 'Ripgrep, but also search in PDFs, E-Books, Office documents',
        'pname': 'ripgrep-all',
        'version': '0.10.9',
    },
}


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """
    Fake nix search: record each call, answer with RESULTS when a term is ripgrep, else {}.

    :param monkeypatch: pytest's monkeypatch
    :return: the recorded calls
    """
    recorded: list[list[str]] = []

    def fake(args: Sequence[str]) -> str:
        recorded.append(list(args))
        return json.dumps(RESULTS if 'ripgrep' in args else {})

    monkeypatch.setattr(tools, 'run', fake)
    return recorded


def test_search_uses_the_shells_nixpkgs(home: Home, calls: list[list[str]]) -> None:
    """The search runs on the nixpkgs-unstable locked in the configs repo, with every term."""
    search.search(home.configs, ['^clang', 'tools'])
    assert calls == [
        [
            'nix',
            'search',
            '--inputs-from',
            f'path:{home.configs}',
            'nixpkgs-unstable',
            '^clang',
            'tools',
            '--json',
        ]
    ]


@pytest.mark.usefixtures('home', 'calls')
def test_search_prints_names_add_takes(runner: CliRunner, monkeypatch: pytest.MonkeyPatch) -> None:
    """Names lose legacyPackages.<system>., the exact match comes first, nested ones last."""
    monkeypatch.setenv('COLUMNS', '200')
    result = runner.invoke(main, ['search', 'ripgrep'])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert [line.split()[0] for line in lines[:4]] == [
        'ripgrep',
        'amber',
        'ripgrep-all',
        'python313Packages.ripgrepy',
    ]
    assert lines[0].split()[1] == '15.1.0'
    assert 'Silver Searcher' in lines[0]
    assert lines[-1] == 'Add one: kev-dev add ripgrep'
    assert 'legacyPackages' not in result.output


@pytest.mark.usefixtures('home', 'calls')
def test_search_limit(runner: CliRunner) -> None:
    """-n shows the best few and says how many more there are. -n 0 shows them all."""
    result = runner.invoke(main, ['search', 'ripgrep', '-n', '1'])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[1:] == [
        '... 3 more (-n 0 shows all, or narrow the search)',
        'Add one: kev-dev add ripgrep',
    ]
    every = runner.invoke(main, ['search', 'ripgrep', '-n', '0'])
    assert len(every.output.splitlines()) == len(RESULTS) + 1


@pytest.mark.usefixtures('home', 'calls')
def test_search_fits_the_terminal(runner: CliRunner, monkeypatch: pytest.MonkeyPatch) -> None:
    """A long description is cut to the terminal's width, never below 20 characters of it."""
    monkeypatch.setenv('COLUMNS', '60')
    lines = runner.invoke(main, ['search', 'ripgrep']).output.splitlines()
    assert lines[0].endswith('...')
    assert max(len(line) for line in lines[:4]) <= 60
    monkeypatch.setenv('COLUMNS', '10')
    narrow = runner.invoke(main, ['search', 'ripgrep']).output.splitlines()[0]
    assert narrow.endswith('...')
    assert len(narrow.split('  ')[-1]) == 20


@pytest.mark.usefixtures('home', 'calls')
def test_search_no_match(runner: CliRunner) -> None:
    """No match is an error that names the terms."""
    result = runner.invoke(main, ['search', 'zzq', 'nothing'])
    assert result.exit_code == 1
    assert 'no package matches zzq nothing' in result.output


@pytest.mark.usefixtures('home')
def test_search_needs_a_term(runner: CliRunner) -> None:
    """A search with no term is a usage error, not all of nixpkgs."""
    result = runner.invoke(main, ['search'])
    assert result.exit_code == 2


def test_rank() -> None:
    """Exact name first, top level before nested, then by name."""
    packages = [
        search.Package('b.ripgrep', '', ''),
        search.Package('zz', '', ''),
        search.Package('ripgrep', '', ''),
        search.Package('aa', '', ''),
    ]
    ranked = sorted(packages, key=lambda package: search.rank(package, ['RipGrep']))
    assert [package.attr for package in ranked] == ['ripgrep', 'b.ripgrep', 'aa', 'zz']


def test_search_parses_empty_output(tmp_path: Path) -> None:
    """Empty output (nothing printed) is no results."""
    assert search.search(tmp_path, ['x'], runner=lambda _args: '') == []
