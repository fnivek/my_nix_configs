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
"""Finding a repo's checkout: flag, environment variable, or a search of the home folder."""

from __future__ import annotations

from pathlib import Path
import shutil
from typing import TYPE_CHECKING

from kev_dev.locate import candidates, find_repo, forget, locate, RepoNotFoundError, state_path
from kev_dev.profiles import CONFIGS, PROJECT_SPECIFIC
import pytest

if TYPE_CHECKING:
    from tests.conftest import Home


def test_found_by_search(home: Home) -> None:
    """With no flag or variable, the one checkout under the home folder is found."""
    assert find_repo(CONFIGS) == home.configs
    assert find_repo(PROJECT_SPECIFIC) == home.work


def test_explicit_path_wins(home: Home, monkeypatch: pytest.MonkeyPatch) -> None:
    """A given path wins over the variable."""
    monkeypatch.setenv('KEV_DEV_CONFIGS', '/nonexistent')
    assert find_repo(CONFIGS, home.configs) == home.configs


def test_environment_variable(home: Home) -> None:
    """The variable is used when no path is given."""
    environ = {'KEV_DEV_CONFIGS': str(home.configs)}
    assert find_repo(CONFIGS, environ=environ, home=home.path / 'empty') == home.configs


@pytest.mark.usefixtures('home')
def test_wrong_path_says_what_is_missing(tmp_path: Path) -> None:
    """A path that is not the repo names the missing markers."""
    with pytest.raises(RepoNotFoundError, match=r'is not a my_nix_configs checkout: it lacks'):
        find_repo(CONFIGS, tmp_path)
    with pytest.raises(RepoNotFoundError, match=r'\(\$KEV_DEV_CONFIGS\)'):
        find_repo(CONFIGS, environ={'KEV_DEV_CONFIGS': str(tmp_path)})


def test_none_found(tmp_path: Path) -> None:
    """Nothing found names the flag and the variable."""
    with pytest.raises(RepoNotFoundError, match=r'Pass its path, or set \$KEV_DEV_CONFIGS'):
        find_repo(CONFIGS, environ={}, home=tmp_path)


def test_several_found(home: Home) -> None:
    """Two checkouts are listed, and neither is guessed."""
    second = home.path / 'other' / 'my_nix_configs'
    (second / 'src' / 'devshells' / 'lib').mkdir(parents=True)
    (second / 'flake.nix').write_text('{ }\n')
    (second / 'src' / 'devshells' / 'lib' / 'load-shells.nix').write_text('{ }\n')
    with pytest.raises(RepoNotFoundError, match='Several my_nix_configs checkouts found') as error:
        find_repo(CONFIGS, environ={})
    assert str(second) in error.value.message


def test_search_skips_hidden_build_and_deep_folders(tmp_path: Path) -> None:
    """The search stays shallow and out of hidden and build folders."""
    for folder in ('a/b/c/d', '.cache/x', 'node_modules/y', 'a/result/z'):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / 'link').symlink_to(tmp_path / 'a')
    (tmp_path / 'a' / 'file').write_text('')
    found = {path.relative_to(tmp_path).as_posix() for path in candidates(tmp_path)}
    assert found == {'a', 'a/b', 'a/b/c'}


def test_search_skips_unreadable_folders(tmp_path: Path) -> None:
    """A folder that cannot be listed is passed over."""
    locked = tmp_path / 'locked'
    (locked / 'inside').mkdir(parents=True)
    locked.chmod(0o000)
    try:
        assert [path.name for path in candidates(tmp_path)] == ['locked']
    finally:
        locked.chmod(0o755)


def test_search_result_saved_and_reused(home: Home) -> None:
    """A checkout found by searching is saved, and used next time without searching."""
    state = home.path / '.local' / 'state' / 'kev-dev' / 'repos.toml'
    assert locate(CONFIGS) == (home.configs, 'found')
    assert f'my_nix_configs = "{home.configs}"' in state.read_text()
    # A second clone would make the search ambiguous: the saved one is used instead.
    second = home.path / 'other' / 'my_nix_configs'
    shutil.copytree(home.configs, second)
    assert locate(CONFIGS) == (home.configs, 'saved')
    assert locate(PROJECT_SPECIFIC) == (home.work, 'found')
    assert 'kev_dev_project_specific = ' in state.read_text()
    assert 'my_nix_configs = ' in state.read_text()


def test_stale_saved_path_searches_again(home: Home) -> None:
    """A saved checkout that moved is searched for again, and the new place saved."""
    assert locate(CONFIGS)[1] == 'found'
    moved = home.path / 'code' / 'my_nix_configs'
    moved.parent.mkdir()
    home.configs.rename(moved)
    assert locate(CONFIGS) == (moved, 'found')
    assert locate(CONFIGS) == (moved, 'saved')


def test_flag_and_variable_beat_saved(home: Home, tmp_path: Path) -> None:
    """A given path and the variable still win over a saved one, and are not saved."""
    other = tmp_path / 'elsewhere'
    shutil.copytree(home.configs, other)
    state = home.path / '.local' / 'state' / 'kev-dev' / 'repos.toml'
    assert locate(CONFIGS, other) == (other, 'given')
    assert not state.exists()
    assert locate(CONFIGS)[1] == 'found'
    environ = {'KEV_DEV_CONFIGS': str(other), 'XDG_STATE_HOME': str(state.parent.parent)}
    assert locate(CONFIGS, environ=environ) == (other, '$KEV_DEV_CONFIGS')
    assert f'"{home.configs}"' in state.read_text()


def test_unreadable_or_unwritable_state(home: Home) -> None:
    """A broken state file is ignored, and one that cannot be written is not an error."""
    state = home.path / '.local' / 'state' / 'kev-dev' / 'repos.toml'
    state.parent.mkdir(parents=True)
    state.write_text('not = [toml')
    assert locate(CONFIGS) == (home.configs, 'found')
    assert locate(CONFIGS) == (home.configs, 'saved')
    state.unlink()
    state.parent.chmod(0o500)
    try:
        assert locate(CONFIGS) == (home.configs, 'found')
    finally:
        state.parent.chmod(0o755)


def test_state_path(tmp_path: Path) -> None:
    """$XDG_STATE_HOME, else ~/.local/state."""
    assert state_path({'XDG_STATE_HOME': '/s'}) == Path('/s/kev-dev/repos.toml')
    assert state_path({}, tmp_path) == tmp_path / '.local/state/kev-dev/repos.toml'


def test_forget(tmp_path: Path) -> None:
    """Forgetting deletes the file, and says when there was nothing."""
    state = tmp_path / 'repos.toml'
    assert not forget(state)
    state.write_text('')
    assert forget(state)
    assert not state.exists()
