# shellcheck shell=bash
# Intentionally no shebang: writeShellApplication adds one.
set -euo pipefail

usage() {
  cat <<'EOF'
kevdev-refresh — rebuild this project's kev-dev shell from the flake its .envrc uses

Usage:
  kevdev-refresh            Rebuild the shell, e.g. after editing or switching branches in a local
                            my_nix_configs checkout.
  kevdev-refresh --github   First fetch the latest github:fnivek/my_nix_configs, for an .envrc that
                            uses the GitHub flake.
  kevdev-refresh -h|--help  Show this help.

Why it is needed: nix-direnv watches only the flake's flake.nix and flake.lock, so after an edit
under src/devshells/ or a branch switch the shell stays stale until a reload. `direnv reload`
touches .envrc, which nix-direnv also watches, so the next load rebuilds the shell.

Requirements:
  - nix and direnv on PATH (direnv is included in this dev shell).
  - Run it inside a project whose .envrc uses `use flake` (nix-direnv).
EOF
}

github=0
case "${1-}" in
  -h|--help)
    usage
    exit 0
    ;;
  --github)
    github=1
    ;;
  "" )
    ;;
  * )
    echo "kevdev-refresh: unknown option: $1" >&2
    usage
    exit 2
    ;;
esac

for tool in nix direnv; do
  if ! command -v "$tool" > /dev/null 2>&1; then
    echo "kevdev-refresh: '$tool' not found on PATH" >&2
    exit 127
  fi
done

if [ "$github" -eq 1 ]; then
  nix flake metadata github:fnivek/my_nix_configs --refresh > /dev/null
fi

direnv reload
