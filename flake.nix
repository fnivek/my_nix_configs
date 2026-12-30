{
  description = "NixOS configuration";

  inputs = {
    nixpkgs-unstable.url = "github:nixos/nixpkgs/nixos-unstable";
    nixpkgs.url = "github:nixos/nixpkgs/nixos-25.11";
    home-manager = {
      url = "github:nix-community/home-manager/release-25.11";
      inputs = {
        nixpkgs.follows = "nixpkgs";
      };
    };
    nix-colors = {
      url = "github:misterio77/nix-colors";
    };
    # Privileged access management (PAM) shim enables using PAMs on non-nixos systems.
    # i3lock, swaylock, etc all need access to standard PAMs but nix builds them to use nixos PAM.
    # See https://github.com/nix-community/home-manager/issues/7027 for details.
    pam-shim = {
      url = "github:Cu3PO42/pam_shim/next";
      inputs = {
        nixpkgs.follows = "nixpkgs";
      };
    };
  };

  outputs =
    inputs@{
      nixpkgs,
      nixpkgs-unstable,
      home-manager,
      nix-colors,
      pam-shim,
      ...
    }:
    let
      system = "x86_64-linux";
      pkgs = import nixpkgs {
        inherit system;
        config.allowUnfree = true;
      };
      pkgs-unstable = import nixpkgs-unstable {
        inherit system;
        config.allowUnfree = true;
      };

      localPackages = import ./src/pkgs { inherit pkgs pkgs-unstable; };

      # NixOS systems.
      mkHost = hostname: {
        name = hostname;
        value = nixpkgs.lib.nixosSystem {
          inherit system;
          specialArgs = {
            inherit inputs;
          };
          modules = [
            # System level
            ./src/hosts/${hostname}

            # User level
            home-manager.nixosModules.home-manager
            {
              home-manager = {
                useGlobalPkgs = true;
                useUserPackages = true;
                users.kdfrench = {
                  imports = [
                    ./src/hosts/${hostname}/settings.nix
                    ./src/modules/home.nix
                  ];
                };
                # Optionally, use home-manager.extraSpecialArgs to pass
                # arguments to home.nix
                extraSpecialArgs = {
                  inherit inputs;
                  inherit pkgs-unstable;
                  username = "kdfrench";
                  inherit nix-colors;
                  inherit pam-shim;
                  isNixOs = true;
                };
              };
            }
          ];
        };
      };
      mkHome =
        { hostname, username }:
        home-manager.lib.homeManagerConfiguration {
          inherit pkgs;

          modules = [
            ./src/hosts/${hostname}/settings.nix
            ./src/modules/home.nix
            {
              home.username = "${username}";
              home.homeDirectory = "/home/${username}";
            }
          ];

          extraSpecialArgs = {
            inherit inputs;
            inherit pkgs-unstable;
            inherit username;
            inherit nix-colors;
            inherit pam-shim;
            isNixOs = false;
          };
        };

      # The dev shell mechanism (mkKevShell and friends) and its shells, for one system.
      devshells =
        shellSystem:
        import ./src/devshells {
          pkgs = import nixpkgs-unstable { system = shellSystem; };
          pkgs-stable = import nixpkgs { system = shellSystem; };
        };

      vm = import ./src/vm { pkgs = pkgs-unstable; };
    in
    {
      packages.${system} = localPackages // {
        # Run the assistant in a VM: `nix run github:fnivek/my_nix_configs#start-vm`.
        inherit (vm)
          start-vm
          stop-vm
          assistant-vm
          vm-ssh
          reset-vm
          ;
      };

      # The dev shell builders, for flakes kept in other repos that build their own shells on this
      # mechanism: `inputs.my-nix-configs.lib.devshells.<system>.mkKevShell { ... }`. pkgs is the
      # nixpkgs the builders use, so those shells' tools match this repo's.
      lib.devshells = nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ] (shellSystem: {
        inherit (devshells shellSystem)
          pkgs
          mkKevShell
          mkDevcontainerShell
          mkRos2Shell
          mkMoveItProShell
          languageModules
          loadShells
          ;
      });

      # Every dev shell is a mkKevShell (src/devshells/README.md), e.g.
      # `use flake "$HOME/src/my_nix_configs#kev-dev"` in a project's .envrc.
      devShells =
        nixpkgs.lib.recursiveUpdate
          (nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ] (
            shellSystem: (devshells shellSystem).shells
          ))
          {
            ${system} =
              let
                inherit (devshells system) mkKevShell shells;
                # A shell made here (for the VM or a package) must not hide a general shell of
                # the same name: `use flake ...#kev-dev` would load the wrong one, silently.
                guard =
                  extra:
                  let
                    clash = builtins.attrNames (builtins.intersectAttrs shells extra);
                  in
                  if clash == [ ] then
                    extra
                  else
                    throw "devShells: ${toString clash} would hide the general shell of that name in src/devshells/shells/: rename the package or tool";
              in
              guard (
                {
                  vm = mkKevShell {
                    name = "vm";
                    languages = [
                      "bash"
                      "nix"
                    ];
                    inputsFrom = [ vm.shell ];
                  };
                }
                # Every Python package's shell: its environment from the Python standard
                # (src/pkgs/python-package.nix), with the editor layer on top.
                // nixpkgs.lib.mapAttrs (
                  name: package:
                  mkKevShell {
                    inherit name;
                    languages = [
                      "python"
                      "toml"
                    ];
                    inputsFrom = [ package.devShell ];
                  }
                ) (nixpkgs.lib.filterAttrs (_: package: package ? devShell) localPackages)
              );
          };

      nixosConfigurations = builtins.listToAttrs (
        builtins.map mkHost [
          "hagrid"
          "hedwig"
        ]
      );
      homeConfigurations = {
        "kevinfrench@MSS01-T4" = mkHome {
          hostname = "MSS01-T4";
          username = "kevinfrench";
        };
        "kdfrench@MSS01-WKS62.motivss.local" = mkHome {
          hostname = "MSS01-WKS62.motivss.local";
          username = "kdfrench";
        };
      };

      # `nix flake check` builds every package and dev shell the flake exposes, instead of only evaluating them.
      checks.${system} =
        (inputs.self.packages.${system} or { })
        // (inputs.self.devShells.${system} or { })
        // import ./src/pkgs/i3-scripts/tests.nix { inherit pkgs; }
        // (devshells system).checks
        // {
          # Other repos build their shells through lib.devshells (src/devshells/README.md), so a
          # dropped or renamed export breaks them: every export must exist, and mkKevShell must
          # build a shell through it.
          lib-devshells =
            let
              exported = inputs.self.lib.devshells.${system};
              missing = builtins.filter (name: !(exported ? ${name})) [
                "pkgs"
                "mkKevShell"
                "mkDevcontainerShell"
                "mkRos2Shell"
                "mkMoveItProShell"
                "languageModules"
                "loadShells"
              ];
            in
            assert missing == [ ] || throw "lib.devshells is missing: ${toString missing}";
            exported.mkKevShell {
              name = "lib-devshells";
              languages = [ "nix" ];
            };
          # A failed gh-todoist-sync run must start the desktop notification unit.
          gh-todoist-sync-units =
            let
              units = inputs.self.homeConfigurations."kevinfrench@MSS01-T4".config.xdg.configFile;
              unit = name: units."systemd/user/${name}.service".source;
            in
            pkgs.runCommand "gh-todoist-sync-units" { } ''
              grep -qx 'OnFailure=gh-todoist-sync-failed.service' ${unit "gh-todoist-sync"}
              grep -q 'notify-send.*gh-todoist-sync failed' ${unit "gh-todoist-sync-failed"}
              touch $out
            '';
        };
    };
}
