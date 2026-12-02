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
     to, which Todoist section each GitHub status goes to, and which searches get their own
     sections (see [Sections](#sections)),
   - on a rerun with searches that differ from the built-in ones, offers to replace them. The
     default answer keeps yours.
3. `gh-todoist-sync sync --dry-run` previews the changes. The timer does the rest.

Copy `config.toml` from the first machine to the second instead of answering differently there.
Two machines with different mappings would keep undoing each other's project and section moves.

## Usage

| Command | What it does |
|---|---|
| `gh-todoist-sync sync` | Bring Todoist in line with GitHub once (what the timer runs) |
| `gh-todoist-sync sync --dry-run` | Print the changes without making them |
| `gh-todoist-sync setup` | Create or update the configuration interactively |
| `gh-todoist-sync sections` | Each search's priority, query and section per status (reads only `config.toml`) |
| `gh-todoist-sync projects` | Which Todoist project each task belongs in, rules in the order tried (reads only `config.toml`) |
| `gh-todoist-sync --help` | Every option |
| `systemctl --user list-timers gh-todoist-sync` | When it runs next |
| `gh-todoist-sync sync --allow-mass-close` | Sync even when it completes most tasks at once |
| `journalctl --user -u gh-todoist-sync` | What each run did |

## What a run prints

`sync` and `sync --dry-run` print the same report, one block per changed task with names
instead of ids. The last line says whether anything was sent to Todoist.

```
CREATE  Review acme/robot PR#5 Fix motor
        https://github.example.com/acme/robot/pull/5
        project: Robot | section: Blocked | labels: gh, gh_review
UPDATE  Address review on acme/robot PR#7 Add encoder
        https://github.example.com/acme/robot/pull/7
        title: acme/robot PR#7 Add encoder -> Address review on acme/robot PR#7 Add encoder
        labels: state_waiting, gh, gh_authored -> state_waiting, gh, gh_changes_requested
        section: Blocked -> WIP (project Robot)
UPDATE  Review acme/robot PR#8 Tune gains
        https://github.example.com/acme/robot/pull/8
        project: Work -> Robot
        section: (no section) -> WIP (project Robot)
REOPEN  acme/robot PR#9 Add limits
        https://github.example.com/acme/robot/pull/9
        project: Robot | section: WIP
        reason: completed in Todoist but still open on GitHub. Finish it on GitHub.
DONE    Review acme/arm PR#3 Calibrate arm
        https://github.example.com/acme/arm/pull/3
        project: Robot | section: WIP
        reason: no longer matches any search (closed, merged, reviewed or unassigned)
Dry run: 5 change(s) planned. Nothing was sent to Todoist.
```

A real run ends with `5 change(s) applied to Todoist.` instead, and a run with nothing to do
prints `No changes. Todoist already matches GitHub.` The timer's runs land in the journal.

## Where things live

| What | Where |
|---|---|
| Mappings, searches, title templates | `~/.config/gh-todoist-sync/config.toml` |
| Todoist token | `~/.config/gh-todoist-sync/todoist_token` (mode 600), or `$TODOIST_API_TOKEN` |
| GitHub credentials | `gh`'s own store (`gh auth status --hostname <host>`) |

Nothing secret, and nothing about your employer's repositories, is in this repository. The
configuration stays on each machine.

## What becomes a task

Only work waiting on you. The built-in searches, in priority order (an item takes the first one
it matches):

| Search | GitHub query | Task title starts | Section |
|---|---|---|---|
| `changes_requested` | your open PRs with `review:changes_requested` | Address review on | WIP |
| `ci_failing` | your open PRs with `status:failure` | Fix CI on | WIP |
| `approved` | your open PRs with `review:approved` | Merge | WIP |
| `drafts` | your open PRs with `draft:true` | Finish draft | WIP |
| `review` | open PRs with `review-requested:@me`, including your teams | Review | WIP when `In Review` or on no board, else Blocked |
| `assigned` | open issues and PRs with `assignee:@me` | (repo and number) | Blocked when `In Review`, else global |
| `authored` | your other open PRs (a PR's author owns it) | (repo and number) | Blocked when `In Review` or on no board, else global |
| `no_project` | open issues and PRs with `no:project` | Add a project to | Backlog |

Issues you wrote are not included: writing an issue does not make it yours. Searches that
depend on your role (for example triage of unassigned work) go in `config.toml`.

Each search adds its own label (`gh_review`, `gh_ci_failing`, ...) so Todoist filters can tell
them apart. When an item moves from one search to another, for example a reviewer requests
changes on your PR, the task's title, label and section follow.

## Sections

A task's section comes from the `Status` field of the GitHub project the item is on. An item on
no project board, or with the field unset, has no status. The lookup, first in the search's own
table and then in the global `[status_sections]` table:

1. the status itself, ignoring case (`In review` matches `In Review`),
2. `"(no status)"`, only for items with no status,
3. `"*"`, which matches anything left.

If none match, or the task's project has no section with that name, the section is left
alone. `gh-todoist-sync sections` prints the result for every search and status:

```
#  search   query                                              In review  (no status)  other
-  -------  -------------------------------------------------  ---------  -----------  -------
1  review   is:open is:pr archived:false review-requested:@me  WIP        WIP          Blocked
2  authored is:open is:pr archived:false author:@me            Blocked    Blocked      -
```

`other` is what a status no table names gets, and `-` means the section is left alone. This is how a review is Blocked until the PR is `In Review`, while your own PR in review
is Blocked waiting on reviewers.

## Configuration

`setup` writes the file. The searches and title templates are edited by hand. Every field is
described on the `Config` and `QueryConfig` classes in `src/gh_todoist_sync/config.py`.

```toml
github_host = "github.example.com"
default_project = "Work"            # unmapped items; leave out for the Inbox
completed_lookback_days = 0         # 0: only GitHub decides done (see below)

[repo_projects]                     # owner/repo -> Todoist project
"acme/robot" = "Robot"

[github_projects]                   # GitHub project title -> Todoist project (wins over repo)
"Sprint" = "Work"

[status_sections]                   # GitHub status -> Todoist section, every search
"Backlog" = "Backlog"
"In Progress" = "WIP"
"Blocked" = "Blocked"

[[queries]]                         # first matching query wins for an item
name = "review"
search = "is:open is:pr archived:false review-requested:@me"
title = "Review [{repo}]({repo_url}) [PR#{number} {title}]({url})"
labels = ["gh_review"]

[queries.status_sections]           # this search only, checked before the global table
"In Review" = "WIP"
"(no status)" = "WIP"               # on no project board
"*" = "Blocked"                     # any other status
```

Title placeholders: `{repo}`, `{repo_url}`, `{number}`, `{title}`, `{url}`, `{kind}` (`PR` or
`Issue`).

## How the sync behaves

- **Ownership.** GitHub and `config.toml` set the task title, the project, the section,
  completion, the `gh` label and the labels named in `queries`. You own every other label
  (`state_waiting`, ...), priority, due date, description text and comments.
- **Projects.** Every run puts each task in the project its mappings give: the first mapped
  GitHub project, then the repository, then `default_project`, then the Inbox (`gh-todoist-sync
  projects` prints the rules). So changing a mapping moves the existing tasks on the next run
  (`UPDATE` with a `project:` line), and a task moved by hand in Todoist moves back. A task moves
  straight into its section when the new project has it, and to the project's top level when it
  does not. A mapping to a project Todoist does not have leaves the tasks where they are and
  logs a warning, so a typo never moves tasks to the Inbox.
- **Labels you remove from `config.toml`** stop being managed, so they stay on existing tasks
  as your own labels. Remove them in Todoist if you no longer want them.
- **Identity.** A task belongs to the sync while it has the `gh` label and a
  `gh-todoist-sync: <url>` line in its description. Notes above that line are yours.
- **Sections.** See [Sections](#sections). The section is looked up by name in the task's
  project.
- **Done.** When an item is closed, merged or no longer matches a search, its task is completed.
  GitHub decides done: a task you check off in Todoist while its item is still open is reopened
  on the next run (`REOPEN` in the report). Set `completed_lookback_days` (1 to 89) to make
  checking off a task in Todoist dismiss it for that many days instead.
- **Several machines.** Creates carry a fixed Todoist command uuid per GitHub item, and Todoist
  runs a uuid only once, so two machines never make duplicates. Other changes write the same
  values from either machine. The timer adds up to 2 minutes of random delay.
- **Failures.** If any GitHub search fails, the run stops before touching Todoist, so an outage
  never completes your tasks. The run exits non-zero and the journal shows why. A failed timer
  run also shows a desktop notification (`gh-todoist-sync-failed.service`, through
  `notify-send`), so broken credentials surface the same day.
- **Mass-close brake.** A search that succeeds but matches nothing (an edited query, a search
  index hiccup) would complete every task. So a run that would complete more than half of the
  managed tasks, and at least 3, stops before touching Todoist and exits non-zero. `sync
  --dry-run` shows those closes with a warning. When they are right (you really finished most
  of them), run `gh-todoist-sync sync --allow-mass-close` once.

## Development

Tasks run in a Nix dev shell with the exact versions the Nix build uses (pinned by `flake.lock`).
From the repository root:

| Task | What it does |
|---|---|
| `task gh-todoist-sync:test` | Unit tests. Arguments after `--` go to pytest |
| `task gh-todoist-sync:coverage` | Tests with branch coverage. HTML report in `tests/coverage/html/` |
| `task gh-todoist-sync:lint` | ruff check, format check and mypy |
| `task gh-todoist-sync:format` | ruff format and safe fixes |
| `task gh-todoist-sync:check` | lint, types and coverage, as the Nix build runs them |
| `task gh-todoist-sync:build` | `nix build` of the package. The build runs lint, types and tests too |
| `task gh-todoist-sync:run -- sync --dry-run` | Run the Nix-built CLI with arguments |
| `task gh-todoist-sync:shell` | The dev shell itself |
| `task gh-todoist-sync:clean` | Remove the venv, caches and coverage report |

Standards: the repo's Python standard (root CONTRIBUTING.md): ruff with every rule enabled, mypy
strict, a branch coverage floor of 90%. Here also: tests in Arrange-Act-Assert form that fake only
`gh` and Todoist's HTTP API.

### Layout

| Path | Contents |
|---|---|
| `src/gh_todoist_sync/cli.py` | click commands `sync` and `setup` |
| `src/gh_todoist_sync/sync.py` | The planner: GitHub items plus Todoist tasks to Todoist commands |
| `src/gh_todoist_sync/report.py` | The change report printed by `sync` |
| `src/gh_todoist_sync/github.py` | GraphQL searches through `gh api graphql` |
| `src/gh_todoist_sync/todoist.py` | Reads through the official SDK, writes through `/api/v1/sync` |
| `src/gh_todoist_sync/config.py` | Config file and token handling |
| `tests/` | Unit tests. `conftest.py` holds the fakes |
| `package.nix` | Nix package, built by the repo's Python standard (`../python-package.nix`), which also makes the dev shell. The version comes from `pyproject.toml` |
| `../python.Taskfile.yml` | The tasks above, shared by every Python package, included by the root `Taskfile.yml` |
| `../../modules/gh-todoist-sync.nix` | home-manager module: package and systemd timer |

### Dependencies

Runtime: `click`, `httpx`, `todoist-api-python` (Todoist's official SDK) and `tomli-w` (the
standard library reads TOML but cannot write it). GitHub access is the official `gh` CLI. The
Nix package and the dev shell take Python packages from nixpkgs-unstable, because nixpkgs 25.11
only has `todoist-api-python` 2.x. Outside Nix: `pip install -e . --group dev`.
