# gh-todoist-sync

One-way sync of GitHub Enterprise issues and pull requests into Todoist. A systemd user timer
runs `gh-todoist-sync sync` every 10 minutes on the hosts that import
`src/modules/gh-todoist-sync.nix`. Commands and options: `gh-todoist-sync --help`.

## One-time setup on each machine

1. `task switch` to install the tool and the timer.
2. `gh-todoist-sync setup`. It logs `gh` in to your server with the `read:project` scope if
   needed, asks for the Todoist API token, then walks through project and section mappings.
   Rerun it any time to update the mappings. It keeps your current answers as defaults.
3. `gh-todoist-sync sync --dry-run` to preview, then let the timer take over.

Use the same `config.toml` on every machine (copy it after setup on the first one). Different
mappings on two machines would make them undo each other's section moves.

## Where things live

| What | Where |
|---|---|
| Mappings, searches, title templates | `~/.config/gh-todoist-sync/config.toml` |
| Todoist token | `~/.config/gh-todoist-sync/todoist_token` (mode 600) or `$TODOIST_API_TOKEN` |
| GitHub credentials | `gh`'s own store (`gh auth status --hostname <host>`) |
| Logs | `journalctl --user -u gh-todoist-sync` |

## How the sync behaves

- A task belongs to the sync while it has the `gh` label and a `gh-todoist-sync: <url>` line in
  its description.
- GitHub sets the title, the section (from the project status), completion, and the labels named
  in `config.toml`. You own every other label, the project after creation, priority, due date,
  description text and comments.
- Completing a task in Todoist dismisses it. It is not recreated while the item still matches,
  for `completed_lookback_days`. Uncomplete it to bring it back.
- Running on several machines is safe: creates carry a fixed Todoist command uuid per GitHub item,
  so Todoist runs only the first one. If any GitHub search fails, the run stops before Todoist
  is touched.

## Development

Nix pins every dependency through the flake. The package's checks run ruff and the tests:

```bash
nix build .#gh-todoist-sync
```

Outside Nix, with a virtual environment: `pip install -e . --group dev`, then `ruff check`,
`ruff format --check` and `pytest`. The coverage report goes to `tests/coverage/`.
