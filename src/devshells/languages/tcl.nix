# Tcl: tclint's language server (tclsp: diagnostics and formatting), its linter (tclint) and
# formatter (tclfmt). They read the project's own tclint.toml. Helix has the Tcl grammar.
{ pkgs, ... }:
{
  packages = [ pkgs.tclint ];
  helix.languages = {
    language = [
      {
        name = "tcl";
        language-servers = [ "tclsp" ];
      }
    ];
    language-server.tclsp.command = "tclsp";
  };
  vscodeExtensions = [ "nmoroze.tclint" ];
}
