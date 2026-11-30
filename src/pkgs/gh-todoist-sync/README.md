# gh-todoist-sync

One-way sync of GitHub Enterprise issues and pull requests into Todoist, so Todoist stays the one
list of what to do. A systemd user timer runs it every 10 minutes on the hosts that import
`src/modules/gh-todoist-sync.nix` (the two MSS01 work machines). No AI is involved: it is a plain
Python program.

A pull request waiting for your review becomes a task like:

```
Review [acme/robot](https://github.example.com/acme/robot) [PR#5 Fix motor](https://github.example.com/acme/robot/pull/5)
```

## One-time setup on each machine

1. `task switch` installs the tool and the timer.
2. `gh-todoist-sync setup` walks through everything, and is safe to rerun to change answers:
   - logs `gh` in to your server with the `read:project` scope if needed (`gh auth login`),
   - asks for the Todoist API token (Todoist: Settings > Integrations > Developer),
   - searches GitHub, then asks which Todoist project each repository and GitHub project goes
     to, and which Todoist section each GitHub status goes to.
3. `gh-todoist-sync sync --dry-run` previews the changes. The timer does the rest.

Copy `config.toml` from the first machine to the second instead of answering differently there.
Two machines with different mappings would keep undoing each other's section moves.

## Usage

| Command | What it does |
|---|---|
| `gh-todoist-sync sync` | Bring Todoist in line with GitHub once (what the timer runs) |
| `gh-todoist-sync sync --dry-run` | Print the changes without making them |
| `gh-todoist-sync setup` | Create or update the configuration interactively |
| `gh-todoist-sync --help` | Every option |
| `systemctl --user list-timers gh-todoist-sync` | When it runs next |
| `journalctl --user -u gh-todoist-sync` | What each run did |

## Where things live

| What | Where |
|---|---|
| Mappings, searches, title templates | `~/.config/gh-todoist-sync/config.toml` |
| Todoist token | `~/.config/gh-todoist-sync/todoist_token` (mode 600), or `$TODOIST_API_TOKEN` |
| GitHub credentials | `gh`'s own store (`gh auth status --hostname <host>`) |

Nothing secret, and nothing about your employer's repositories, is in this repository. The
configuration stays on each machine.

## Configuration

`setup` writes the file. The searches and title templates are edited by hand. Every field is
described on the `Config` and `QueryConfig` classes in `src/gh_todoist_sync/config.py`.

```toml
github_host = "github.example.com"
default_project = "Work"            # unmapped items; leave out for the Inbox
completed_lookback_days = 30        # how long completing a task dismisses it

[repo_projects]                     # owner/repo -> Todoist project
"acme/robot" = "Robot"

[github_projects]                   # GitHub project title -> Todoist project (wins over repo)
"Sprint" = "Work"

[status_sections]                   # GitHub status -> Todoist section
"Backlog" = "Backlog"
"In Progress" = "WIP"
"Blocked" = "Blocked"

[[queries]]                         # first matching query wins for an item
name = "review"
search = "is:open is:pr archived:false review-requested:@me"
title = "Review [{repo}]({repo_url}) [PR#{number} {title}]({url})"
labels = ["gh_review"]
```

Title placeholders: `{repo}`, `{repo_url}`, `{number}`, `{title}`, `{url}`, `{kind}` (`PR` or
`Issue`).

## How the sync behaves

- **Ownership.** GitHub sets the task title, the section, completion, the `gh` label and the
  labels named in `queries`. You own every other label (`state_waiting`, ...), the project once
  the task exists, priority, due date, description text and comments.
- **Identity.** A task belongs to the sync while it has the `gh` label and a
  `gh-todoist-sync: <url>` line in its description. Notes above that line are yours.
- **Sections.** The section is looked up by name in the project the task is in now. If that
  project has no such section, the task stays where it is.
- **Done.** When an item is closed, merged or no longer matches a search, its task is completed.
  Completing a task yourself dismisses it until `completed_lookback_days` pass. Uncomplete it to
  bring it back.
- **Several machines.** Creates carry a fixed Todoist command uuid per GitHub item, and Todoist
  runs a uuid only once, so two machines never make duplicates. Other changes write the same
  values from either machine. The timer adds up to 2 minutes of random delay.
- **Failures.** If any GitHub search fails, the run stops before touching Todoist, so an outage
  never completes your tasks. The run exits non-zero and the journal shows why.

## Development

Tasks run in a Nix dev shell with the exact versions the Nix build uses (pinned by `flake.lock`).
From the repository root:

| Task | What it does |
|---|---|
| `task gh-todoist-sync:test` | Unit tests. Arguments after `--` go to pytest |
| `task gh-todoist-sync:coverage` | Tests with branch coverage. HTML report in `tests/coverage/html/` |
| `task gh-todoist-sync:lint` | ruff check and format check |
| `task gh-todoist-sync:format` | ruff format and safe fixes |
| `task gh-todoist-sync:check` | lint plus coverage, as the Nix build runs them |
| `task gh-todoist-sync:build` | `nix build` of the package. The build runs lint and tests too |
| `task gh-todoist-sync:run -- sync --dry-run` | Run the Nix-built CLI with arguments |
| `task gh-todoist-sync:shell` | The dev shell itself |
| `task gh-todoist-sync:clean` | Remove the venv, caches and coverage report |

Standards: ruff with every rule enabled and a line length of 100 (`pyproject.toml`), Google style
docstrings, tests in Arrange-Act-Assert form that fake only `gh` and Todoist's HTTP API, and a
coverage floor of 90%.

### Layout

| Path | Contents |
|---|---|
| `src/gh_todoist_sync/cli.py` | click commands `sync` and `setup` |
| `src/gh_todoist_sync/sync.py` | The planner: GitHub items plus Todoist tasks to Todoist commands |
| `src/gh_todoist_sync/github.py` | GraphQL searches through `gh api graphql` |
| `src/gh_todoist_sync/todoist.py` | Reads through the official SDK, writes through `/api/v1/sync` |
| `src/gh_todoist_sync/config.py` | Config file and token handling |
| `tests/` | Unit tests. `conftest.py` holds the fakes |
| `package.nix` | Nix package. The version comes from `pyproject.toml` |
| `shell.nix` | Dev shell used by the tasks |
| `Taskfile.yml` | The tasks above, included by the root `Taskfile.yml` |
| `../../modules/gh-todoist-sync.nix` | home-manager module: package and systemd timer |

### Dependencies

Runtime: `click`, `httpx`, `todoist-api-python` (Todoist's official SDK) and `tomli-w` (the
standard library reads TOML but cannot write it). GitHub access is the official `gh` CLI. The
Nix package and the dev shell take Python packages from nixpkgs-unstable, because nixpkgs 25.11
only has `todoist-api-python` 2.x. Outside Nix: `pip install -e . --group dev`.
