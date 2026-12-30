{ pkgs ? import <nixpkgs> { } }:

pkgs.python3Packages.buildPythonApplication {
  pname = "kineticsync";
  version = "1.0.0";
  pyproject = true;
  src = ./.;
  build-system = [ pkgs.python3Packages.setuptools ];
  dependencies = [ pkgs.python3Packages.pygobject3 ];
  nativeBuildInputs = [
    pkgs.gobject-introspection
    pkgs.wrapGAppsHook4
  ];
  buildInputs = [
    pkgs.gtk4
    pkgs.libadwaita
  ];
  makeWrapperArgs = [
    "--prefix"
    "PATH"
    ":"
    (pkgs.lib.makeBinPath [ pkgs.git pkgs.gh ])
  ];
  postInstall = ''
    install -Dm644 packaging/kineticsync.desktop \
      $out/share/applications/kineticsync.desktop
  '';
  doCheck = false;
  meta = {
    description = "Sync KineticWE and Noctalia settings across machines with GitHub";
    homepage = "https://github.com/LiveDieRepeatDev/KineticSync";
    license = pkgs.lib.licenses.mit;
    mainProgram = "kineticsync";
    platforms = pkgs.lib.platforms.linux;
  };
}
