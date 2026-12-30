# KineticSync

KineticSync backs up KineticWE keybinds and settings, plus Noctalia settings and local plugin folders, to a private GitHub repository. Install it on each machine to restore the same setup.

Display layout, input device ids, and monitor-specific Noctalia entries stay on each machine.

## Requirements

- Python 3.11 or newer
- `git` and the GitHub CLI (`gh`)
- `python-gobject`, GTK 4, and libadwaita for the graphical interface

On Arch or CachyOS:

```sh
sudo pacman -S python git github-cli python-gobject gtk4 libadwaita
gh auth login
```

## Install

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
kineticsync disable
kineticsync status
```

Running `kineticsync` with no arguments opens the graphical interface. From there you can back up this machine, restore from GitHub, sync, and turn automatic syncing on or off.

The first backup creates a private repository named `kineticsync-settings` on the signed-in GitHub account.

If this machine and GitHub both changed, KineticSync stops and asks which side to keep. Automatic sync sends a notification and does not overwrite either side.

## What is synced

- KineticWE keybinds, custom keybind actions, appearance, window rules, and global compositor settings
- Noctalia bar layout, widgets, plugin settings, plugin sources, and shell options
- Local path plugin folders listed in Noctalia settings
- The avatar image, when that file exists

## What stays local

- Display configuration and input device ids
- Desktop ids, tile trees, and Xwayland scale
- Lock-screen positions and per-monitor wallpapers
- File paths that do not exist on the current machine
