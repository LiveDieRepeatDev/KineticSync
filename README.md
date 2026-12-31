# KineticSync

KineticSync backs up KineticWE keybinds and settings, plus Noctalia settings and local plugin folders, to a private GitHub repository. Install it on each machine to restore the same setup.

Display layout, input device ids, and monitor-specific Noctalia entries stay on each machine.

## Requirements

- Python 3.11 or newer
- `git` and the GitHub CLI (`gh`)
- PySide6 for the graphical interface, which follows the active Noctalia palette

## Install

### Arch Linux or CachyOS

Add the KineticSync pacman repository and install the package:

```sh
sudo tee -a /etc/pacman.conf >/dev/null <<'EOF'

[kineticsync]
SigLevel = Optional TrustAll
Server = https://livedierepeatdev.github.io/KineticSync/$arch
EOF
sudo pacman -Sy
sudo pacman -S kineticsync
```

The repository packages are unsigned. `SigLevel = Optional TrustAll` lets pacman install them over HTTPS and still check the SHA-256 sums in the repository database.

### Fedora

Add the KineticSync DNF repository and install the package:

```sh
sudo tee /etc/yum.repos.d/kineticsync.repo >/dev/null <<'EOF'
[kineticsync]
name=KineticSync
baseurl=https://livedierepeatdev.github.io/KineticSync/fedora
enabled=1
gpgcheck=0
repo_gpgcheck=0
EOF
sudo dnf install kineticsync
```

The repository packages are unsigned. `gpgcheck=0` lets DNF install them over HTTPS.

### NixOS

Add the KineticSync flake to your NixOS configuration:

```nix
{
  inputs.kineticsync.url = "github:LiveDieRepeatDev/KineticSync";

  outputs = { nixpkgs, kineticsync, ... }: {
    nixosConfigurations.hostname = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [
        kineticsync.nixosModules.default
        {
          programs.kineticsync.enable = true;
        }
      ];
    };
  };
}
```

Then rebuild:

```sh
sudo nixos-rebuild switch --flake .
```

To install it for the current user without changing the system configuration:

```sh
nix profile install github:LiveDieRepeatDev/KineticSync
```

The flake is the Nix package repository. After a release, the same package is also available from the KineticSync binary cache. Cache files larger than GitHub Pages allows are stored on the matching GitHub release:

```sh
nix profile install \
  --extra-substituters https://livedierepeatdev.github.io/KineticSync/nix \
  --option require-sigs false \
  github:LiveDieRepeatDev/KineticSync
```

### From a clone

```sh
./install.sh
```

That installs `kineticsync` to `~/.local/bin` and adds a desktop entry.

## Use

```sh
kineticsync
kineticsync backup
kineticsync restore
kineticsync sync
kineticsync enable
kineticsync pause
kineticsync disable
kineticsync status
kineticsync applet
kineticsync interval --hours 6
kineticsync interval --days 1 --hours 0
```

Running `kineticsync` with no arguments opens the graphical interface. The window follows the active Noctalia palette, the same colors Kinetic Settings uses. From there you can sign in to GitHub, choose the private settings repository name, choose what to back up, back up this machine, restore from GitHub, sync, turn automatic syncing on or off, and set how often automatic sync runs in hours and days. Sign in opens a terminal with the `gh auth login` screen.

KineticSync also puts an icon in the Noctalia tray. Right-click that icon to pause automatic sync, enable automatic sync, or open the graphical interface. The applet starts when you log in.

The backup list is read from the current user's config files. KineticSync looks at `~/.config/kdeglobals`, `~/.config/kineticwe/kdeglobals`, and `~/.config/mimeapps.list` for the default terminal, browser, file manager, and other apps set in KineticWE or Noctalia. Each discovered app can be turned on to back up that app's config files.

```sh
kineticsync login
kineticsync repo
kineticsync repo my-settings
```

Save a repository name before the first backup. If that private repository does not exist yet, KineticSync creates it.

If this machine and GitHub both changed, KineticSync stops and asks which side to keep. Automatic sync sends a notification and does not overwrite either side.

## What is synced

- KineticWE keybinds, custom keybind actions, appearance, window rules, and global compositor settings
- Noctalia bar layout, widgets, plugin settings, plugin sources, and shell options
- Local path plugin folders listed in Noctalia settings
- The avatar image, when that file exists
- Default app choices and selected default-app config files, when those options are turned on

The graphical interface lets you choose which of those groups to include. Default apps are discovered from the current user's files, so the list follows whatever terminal, browser, file manager, and other defaults that user has set.

## What stays local

- Display configuration and input device ids
- Desktop ids, tile trees, and Xwayland scale
- Lock-screen positions and per-monitor wallpapers
- File paths that do not exist on the current machine
