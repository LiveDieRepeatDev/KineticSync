{
  description = "Sync KineticWE and Noctalia settings across machines with GitHub";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = nixpkgs.lib.genAttrs systems;
    in {
      packages = forAllSystems (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in {
          default = pkgs.python3Packages.buildPythonApplication {
            pname = "kineticsync";
            version = "1.0.7";
            pyproject = true;
            src = self;
            build-system = [ pkgs.python3Packages.setuptools ];
            dependencies = [ pkgs.python3Packages.pyside6 ];
            nativeBuildInputs = [ pkgs.qt6.wrapQtAppsHook ];
            buildInputs = [ pkgs.qt6.qtbase ];
            makeWrapperArgs = [
              "--prefix"
              "PATH"
              ":"
              (pkgs.lib.makeBinPath [ pkgs.git pkgs.gh ])
            ];
            postInstall = ''
              install -Dm644 packaging/kineticsync.desktop \
                $out/share/applications/kineticsync.desktop
              install -Dm644 packaging/kineticsync-applet.desktop \
                $out/etc/xdg/autostart/kineticsync-applet.desktop
              install -Dm644 packaging/kineticsync-applet.service \
                $out/lib/systemd/user/kineticsync-applet.service
              for size in 16 22 24 32 48 64 128 256 512; do
                install -Dm644 packaging/icons/hicolor/''${size}x''${size}/apps/kineticsync.png \
                  $out/share/icons/hicolor/''${size}x''${size}/apps/kineticsync.png
              done
            '';
            doCheck = false;
            meta = {
              description = "Sync KineticWE and Noctalia settings across machines with GitHub";
              homepage = "https://github.com/LiveDieRepeatDev/KineticSync";
              license = pkgs.lib.licenses.mit;
              mainProgram = "kineticsync";
              platforms = pkgs.lib.platforms.linux;
            };
          };
        });

      nixosModules.default = { config, lib, pkgs, ... }:
        let
          cfg = config.programs.kineticsync;
        in {
          options.programs.kineticsync.enable = lib.mkEnableOption "KineticSync";
          config = lib.mkIf cfg.enable {
            environment.systemPackages = [ self.packages.${pkgs.system}.default ];
          };
        };
    };
}
