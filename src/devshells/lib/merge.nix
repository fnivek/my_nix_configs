# Merge helpers for Helix config data ({ config, languages }), from the work repo's shells.
{ lib }:
rec {
  # languages.toml data: `language` is a list of tables keyed by `name`, so recursiveUpdate cannot
  # merge it. Entries in `over` are recursiveUpdated onto the base entry with the same name (or
  # appended when new), and untouched base entries pass through. Everything else deep-merges.
  mergeLanguages =
    base: over:
    let
      baseLangs = base.language or [ ];
      overLangs = over.language or [ ];
      overNames = map (l: l.name) overLangs;
      mergedOver = map (
        l: lib.recursiveUpdate (lib.findFirst (b: b.name == l.name) { } baseLangs) l
      ) overLangs;
      keptBase = builtins.filter (l: !(builtins.elem l.name overNames)) baseLangs;
      rest = lib.recursiveUpdate (removeAttrs base [ "language" ]) (removeAttrs over [ "language" ]);
    in
    rest
    // lib.optionalAttrs (baseLangs != [ ] || overLangs != [ ]) {
      language = keptBase ++ mergedOver;
    };

  # Merge two { config, languages } pairs. `over` wins.
  mergeHelix = base: over: {
    config = lib.recursiveUpdate (base.config or { }) (over.config or { });
    languages = mergeLanguages (base.languages or { }) (over.languages or { });
  };

  # Merge a list of { config, languages } pairs, later ones winning.
  mergeAllHelix = builtins.foldl' mergeHelix { };
}
