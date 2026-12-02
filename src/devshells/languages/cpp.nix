# C and C++, to ROS 2's standard (CONTRIBUTING.md): uncrustify with ament's ament_code_style.cfg
# formats (as ament_uncrustify does), cpplint and cppcheck check (as ament_cpplint and
# ament_cppcheck do), and clangd gives the LSP with clang-tidy diagnostics.
#
# ROS packages carry no formatter config of their own: ament_lint's is the standard, so it is
# pinned here. A project with its own style (a .clang-format, such as MoveIt) overrides the
# formatter in its shell: helix.languages.language = [ { name = "cpp"; formatter.command = "clang-format"; } ].
{ pkgs, ... }:
let
  inherit (pkgs) lib uncrustify;

  # ament_uncrustify picks this config for uncrustify >= 0.78.1, and the older one below that.
  amentCodeStyle = pkgs.fetchurl {
    url = "https://raw.githubusercontent.com/ament/ament_lint/4dee501b460ba7a3107c4dd50c3ae5e90c78b359/ament_uncrustify/ament_uncrustify/configuration/ament_code_style_0_78.cfg";
    hash = "sha256-oP7bEb9lAOn2pgp6TcUip9UrJQxNQrXBan5WsL6BvSY=";
  };

  # stdin to stdout, for the editor. `ros-format-cpp --replace <files>` formats files in place.
  ros-format-cpp =
    assert lib.assertMsg (lib.versionAtLeast uncrustify.version "0.78.1")
      "ament_code_style_0_78.cfg needs uncrustify >= 0.78.1, nixpkgs has ${uncrustify.version}";
    pkgs.writeShellScriptBin "ros-format-cpp" ''
      if [ "''${1:-}" = --replace ]; then
        shift
        exec ${uncrustify}/bin/uncrustify -c ${amentCodeStyle} -l CPP -q --replace --no-backup "$@"
      fi
      exec ${uncrustify}/bin/uncrustify -c ${amentCodeStyle} -l CPP -q
    '';
in
{
  packages = with pkgs; [
    clang
    clang-tools
    uncrustify
    cpplint
    cppcheck
    ros-format-cpp
  ];
  helix.languages.language = [
    {
      name = "cpp";
      formatter.command = "${ros-format-cpp}/bin/ros-format-cpp";
      auto-format = true;
    }
    {
      name = "c";
      formatter.command = "${ros-format-cpp}/bin/ros-format-cpp";
      auto-format = true;
    }
  ];
  vscodeExtensions = [ "llvm-vs-code-extensions.vscode-clangd" ];
}
