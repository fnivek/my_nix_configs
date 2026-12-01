# Shell hook that writes generated files into the project on shell entry, and git-ignores them
# locally (.git/info/exclude, never the shared .gitignore). Files are copies, not store symlinks,
# so tools may write to them, and they are rewritten only when their content changed.
#
# Only personal files are generated (editor config, devcontainer.json). A project's own standards
# (ruff, clang-format, clang-tidy settings) live in the project's repo, and the tools read them there.
{ pkgs, lib }:
{
  # [ { path = ".helix/config.toml"; format = "toml" | "json"; data = { ... }; } ]
  files,
  # More paths to exclude locally, relative to the shell's directory (.envrc, .direnv, ...).
  gitExcludes ? [ ],
}:
let
  formats = {
    toml = pkgs.formats.toml { };
    json = pkgs.formats.json { };
  };
  render = file: formats.${file.format}.generate (baseNameOf file.path) file.data;
  write = file: ''
    if ! ${pkgs.diffutils}/bin/cmp -s ${render file} ${lib.escapeShellArg file.path}; then
      mkdir -p "$(dirname ${lib.escapeShellArg file.path})"
      install -m 644 ${render file} ${lib.escapeShellArg file.path}
    fi
  '';
  excludes = map (file: file.path) files ++ gitExcludes;
in
lib.concatMapStrings write files
+ ''
  # Anchor each path at this directory, so a shell in a monorepo subfolder excludes only its files.
  if _prefix=$(${pkgs.git}/bin/git rev-parse --show-prefix 2>/dev/null) \
    && _gitdir=$(${pkgs.git}/bin/git rev-parse --git-common-dir 2>/dev/null); then
    mkdir -p "$_gitdir/info"
    for _p in ${lib.escapeShellArgs excludes}; do
      grep -qxF "/$_prefix$_p" "$_gitdir/info/exclude" 2>/dev/null \
        || echo "/$_prefix$_p" >> "$_gitdir/info/exclude"
    done
    unset _p
  fi
  unset _prefix _gitdir
''
