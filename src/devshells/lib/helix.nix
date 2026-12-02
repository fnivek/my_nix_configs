# The Helix a shell runs: nixpkgs' Helix, plus the extra tree-sitter grammars and queries its
# language modules bring (a module's `helixRuntime`: grammars/<name>.so and queries/<name>/).
#
# nixpkgs' hx wrapper sets HELIX_RUNTIME to its own runtime, overriding any HELIX_RUNTIME in the
# shell, so extra grammars need their own runtime and wrapper: Helix's runtime with the extras linked
# in beside it. A language Helix already has cannot be replaced (the link fails the build).
{ pkgs }:
runtimes:
if runtimes == [ ] then
  pkgs.helix
else
  let
    runtime = pkgs.runCommand "helix-runtime-extended" { } ''
      mkdir -p $out/grammars $out/queries
      for rt in ${pkgs.helix.runtime} ${toString runtimes}; do
        for dir in grammars queries; do
          [ -d "$rt/$dir" ] || continue
          for entry in "$rt/$dir"/*; do
            ln -sT "$(readlink -f "$entry")" "$out/$dir/$(basename "$entry")"
          done
        done
      done
    '';
  in
  # Built like nixpkgs' helix (a symlinkJoin of helix-unwrapped and a wrapper), with this runtime.
  # Wrapping pkgs.helix again would not work: its own wrapper sets HELIX_RUNTIME last.
  pkgs.symlinkJoin {
    pname = "helix";
    inherit (pkgs.helix) version meta;
    paths = [ pkgs.helix-unwrapped ];
    nativeBuildInputs = [ pkgs.makeBinaryWrapper ];
    postBuild = ''
      wrapProgram $out/bin/hx --set HELIX_RUNTIME "${runtime}"
    '';
    passthru = { inherit runtime; };
  }
