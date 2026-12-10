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
"""The command line end to end, on real git checkouts in a fake home folder."""

from __future__ import annotations

from typing import TYPE_CHECKING

from mk_kev_dev.cli import main
import pytest
from tests.conftest import git

if TYPE_CHECKING:
    from pathlib import Path

    from click.testing import CliRunner, Result
    from tests.conftest import Home


def init(runner: CliRunner, *args: str, answer: str | None = None) -> Result:
    """
    Run mk-kev-dev init, without direnv unless a test adds it.

    :param runner: the click runner
    :param args: init's arguments
    :param answer: what to type at a prompt
    :return: the result
    """
    return runner.invoke(main, ['init', *args], input=answer)


@pytest.mark.usefixtures('path_dir')
def test_generic_shell(home: Home, runner: CliRunner) -> None:
    """With no options, the folder gets kev-dev from the configs checkout, $HOME relative."""
    project = home.path / 'src' / 'robot'
    result = init(runner, str(project))
    assert result.exit_code == 0, result.output
    assert (project / '.envrc').read_text().splitlines()[1] == (
        'use flake "$HOME/src/my_nix_configs#kev-dev"'
    )
    assert 'direnv not found' in result.output


@pytest.mark.usefixtures('path_dir')
def test_current_folder_is_the_default(
    home: Home, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without DIR, the current folder is set up."""
    project = home.path / 'here'
    project.mkdir()
    monkeypatch.chdir(project)
    assert init(runner).exit_code == 0
    assert (project / '.envrc').exists()


def test_direnv_allow(home: Home, runner: CliRunner, direnv_log: Path) -> None:
    """With direnv on PATH, the folder is allowed."""
    project = home.path / 'p'
    result = init(runner, str(project))
    assert result.exit_code == 0, result.output
    assert direnv_log.read_text().split() == ['allow', str(project)]


def test_no_allow(home: Home, runner: CliRunner, direnv_log: Path) -> None:
    """--no-allow leaves direnv alone and says how to allow."""
    result = init(runner, str(home.path / 'p'), '--no-allow')
    assert result.exit_code == 0
    assert not direnv_log.exists()
    assert 'direnv allow ~/p' in result.output


@pytest.mark.usefixtures('path_dir')
def test_existing_envrc_is_kept(home: Home, runner: CliRunner) -> None:
    """An existing .envrc is not replaced without --force."""
    project = home.path / 'p'
    project.mkdir()
    (project / '.envrc').write_text('mine\n')
    result = init(runner, str(project))
    assert result.exit_code == 1
    assert '--force replaces it' in result.output
    assert (project / '.envrc').read_text() == 'mine\n'
    assert init(runner, str(project), '--force').exit_code == 0
    assert 'kev-dev' in (project / '.envrc').read_text()


@pytest.mark.usefixtures('path_dir')
def test_new_shell(home: Home, runner: CliRunner) -> None:
    """--new adds a formatted shell to the configs' shells file and points the folder at it."""
    project = home.path / 'robot'
    result = init(runner, str(project), '--new', 'robot', '-l', 'cpp', '-l', 'python')
    assert result.exit_code == 0, result.output
    shells = (home.configs / 'src/devshells/shells.nix').read_text()
    assert '  robot = mkKevShell {\n    name = "robot";\n' in shells
    assert 'languages = [\n      "cpp"\n      "python"\n    ];' in shells
    assert '#robot"' in (project / '.envrc').read_text()
    assert 'Next: commit the new shell in ~/src/my_nix_configs.' in result.output


@pytest.mark.usefixtures('path_dir')
def test_new_shell_without_languages(home: Home, runner: CliRunner) -> None:
    """A new shell may have no languages (the base tools only)."""
    result = init(runner, str(home.path / 'p'), '--new', 'bare')
    assert result.exit_code == 0, result.output
    assert 'languages = [ ];' in (home.configs / 'src/devshells/shells.nix').read_text()


@pytest.mark.usefixtures('path_dir')
@pytest.mark.parametrize(
    ('args', 'message'),
    [
        (['--new', 'robot', '-l', 'cobol'], 'unknown cobol. Languages: cpp, nix, python, rust'),
        (
            ['--new', 'kev-dev'],
            'shell kev-dev exists in ~/src/my_nix_configs: use --shell kev-dev',
        ),
        (['--new', 'Robot'], 'use lowercase letters, digits and dashes'),
        (['--shell', 'nope'], 'no shell nope in ~/src/my_nix_configs. Shells: default, kev-dev'),
        (['--shell', 'a', '--new', 'b'], 'use --shell or --new, not both'),
        (['-l', 'cpp'], '--lang only goes with --new'),
    ],
)
def test_refused(home: Home, runner: CliRunner, args: list[str], message: str) -> None:
    """Bad requests are refused with what to do instead, and nothing is written."""
    before = home.snapshot()
    result = init(runner, str(home.path / 'p'), *args)
    assert result.exit_code != 0
    assert message in result.output
    assert home.snapshot() == before


@pytest.mark.usefixtures('path_dir')
def test_existing_project_shell(home: Home, runner: CliRunner) -> None:
    """--shell names a shell that already exists."""
    result = init(runner, str(home.path / 'p'), '--shell', 'default')
    assert result.exit_code == 0, result.output
    assert '#default"' in (home.path / 'p' / '.envrc').read_text()


@pytest.mark.usefixtures('path_dir')
def test_dirty_repo_declined_changes_nothing(home: Home, runner: CliRunner) -> None:
    """Uncommitted changes are listed, and answering no leaves every file as it was."""
    (home.configs / 'flake.nix').write_text('{ edited = true; }\n')
    before = home.snapshot()
    result = init(runner, str(home.path / 'p'), '--new', 'robot', answer='n\n')
    assert result.exit_code == 1
    assert (
        'Warning: ~/src/my_nix_configs has uncommitted changes:\n     M flake.nix' in result.output
    )
    assert 'Are you sure you want to continue?' in result.output
    assert home.snapshot() == before


@pytest.mark.usefixtures('path_dir')
def test_dirty_repo_confirmed(home: Home, runner: CliRunner) -> None:
    """Answering yes goes on."""
    (home.configs / 'new-file').write_text('x\n')
    result = init(runner, str(home.path / 'p'), answer='y\n')
    assert result.exit_code == 0, result.output
    assert '?? new-file' in result.output
    assert (home.path / 'p' / '.envrc').exists()


@pytest.mark.usefixtures('path_dir')
def test_dirty_repo_with_yes(home: Home, runner: CliRunner) -> None:
    """--yes warns but does not ask."""
    for number in range(12):
        (home.configs / f'f{number:02}').write_text('x\n')
    result = init(runner, str(home.path / 'p'), '--yes')
    assert result.exit_code == 0, result.output
    assert 'Are you sure' not in result.output
    assert '... and 2 more' in result.output


@pytest.mark.usefixtures('path_dir')
def test_clean_repo_does_not_ask(home: Home, runner: CliRunner) -> None:
    """A clean repo gives no warning and no question."""
    result = init(runner, str(home.path / 'p'))
    assert 'Warning' not in result.output
    assert 'Are you sure' not in result.output


@pytest.mark.usefixtures('path_dir')
def test_work_new_shell(home: Home, runner: CliRunner) -> None:
    """At work a new shell goes in the work repo, built on the local configs checkout."""
    project = home.path / 'fpga'
    result = init(runner, str(project), '--profile', 'work', '--new', 'fpga', '-l', 'nix')
    assert result.exit_code == 0, result.output
    assert '  fpga = mkKevShell {' in (home.work / 'nix/shells.nix').read_text()
    assert (project / '.envrc').read_text().splitlines()[1] == (
        'use flake "$HOME/work/kev_dev_project_specific#fpga" '
        '"--override-input" "my-nix-configs" "path:$HOME/src/my_nix_configs"'
    )
    assert git(home.configs, 'status', '--short') == ''


@pytest.mark.usefixtures('path_dir')
def test_work_generic_shell_comes_from_configs(home: Home, runner: CliRunner) -> None:
    """At work, kev-dev is still my_nix_configs' own shell."""
    result = init(runner, str(home.path / 'p'), '--profile', 'work')
    assert result.exit_code == 0, result.output
    assert '"$HOME/src/my_nix_configs#kev-dev"' in (home.path / 'p' / '.envrc').read_text()


@pytest.mark.usefixtures('path_dir')
def test_work_profile_from_config_file(home: Home, runner: CliRunner) -> None:
    """The config file home-manager writes picks the work profile."""
    config = home.path / '.config' / 'mk-kev-dev' / 'config.toml'
    config.parent.mkdir(parents=True)
    config.write_text('profile = "work"\n')
    result = runner.invoke(main, ['where'])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        'Profile:     work',
        'Configs:     ~/src/my_nix_configs',
        'New shells:  ~/work/kev_dev_project_specific/nix/shells.nix',
    ]


@pytest.mark.usefixtures('path_dir', 'home')
def test_shells(runner: CliRunner) -> None:
    """Shells lists each repo's shells and the languages."""
    result = runner.invoke(main, ['shells', '--profile', 'work'])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        '~/src/my_nix_configs: default, kev-dev',
        '~/work/kev_dev_project_specific: default, team-tool',
        'Languages: cpp, nix, python, rust',
    ]


@pytest.mark.usefixtures('path_dir')
def test_configs_given_explicitly(home: Home, runner: CliRunner, tmp_path: Path) -> None:
    """--configs outside the home folder is used and written as an absolute path."""
    elsewhere = tmp_path / 'opt' / 'configs'
    elsewhere.parent.mkdir()
    home.configs.rename(elsewhere)
    result = init(runner, str(home.path / 'p'), '--configs', str(elsewhere))
    assert result.exit_code == 0, result.output
    assert f'"{elsewhere}#kev-dev"' in (home.path / 'p' / '.envrc').read_text()


@pytest.mark.usefixtures('home')
def test_help_has_examples(runner: CliRunner) -> None:
    """The top help and init's help show common usage."""
    top = runner.invoke(main, ['--help']).output.splitlines()
    assert '  Common usage:' in top
    assert '    mk-kev-dev init                       kev-dev shell for this folder' in top
    assert '    mk-kev-dev init --new robot -l cpp -l python' in top
    init_help = runner.invoke(main, ['init', '-h']).output.splitlines()
    assert '    mk-kev-dev init --new robot -l cpp -l python' in init_help
    assert not [line for line in top + init_help if '\\b' in line]
