# WishingFn Agent Notes

This file is for coding agents and maintainers. Human-facing usage lives in `README.md` and `README.en.md`.

## Architecture

WishingFn is split into two layers:

- Kanata keyboard layer: `config/wishingfn.kbd`
- Python feature layer: `wishingfn/cli.py`

Release packages bundle Kanata under `vendor/kanata`; users do not need to install Kanata separately.

Kanata config template: `config/wishingfn.kbd` uses `__WISHINGFN_CMD__`. `run-kanata` materializes a platform-specific config under the WishingFn config directory, using `wishingfn.cmd` on Windows and `wishingfn` on macOS/Linux.

## Python Commands

```powershell
python -m wishingfn add-clipboard
python -m wishingfn open-clipboard
python -m wishingfn menu
python -m wishingfn run-kanata
python -m wishingfn install-autostart
python -m wishingfn uninstall-autostart
```

`add-clipboard` and `open-clipboard` actually prefer selected text first. Because the WishingFn layer remaps `c` while CapsLock is held, `read_selected_text` on Windows polls `GetAsyncKeyState(VK_CAPITAL)` and waits up to 500 ms for the user to release CapsLock before synthesizing `Ctrl+C`; otherwise the layer eats the `c` keystroke and the selection is never copied. They restore the previous clipboard when it was readable, and fall back to clipboard if no selection is found. Empty Linux clipboard errors such as `CLIPBOARD selection doesn't exist` should be treated as empty clipboard, not as user-facing failures.

The favorites JSON is built from `Favorite.kind/value/label` directly. `Favorite` declares `__slots__`, so `favorite.__dict__` raises `AttributeError`; never reach for it when serializing.

Holding CapsLock turns the mouse wheel horizontal: `mwu`/`mwd` are added to `defsrc`, pass through unchanged on the base layer, and remap to `mwheel-left`/`mwheel-right` on the WishingFn layer. The interval/distance for those scroll actions is `50 120` (one notch per ~50 ms).

The menu UI groups favorites by the prefix before the first `/` in the label (`Tools/grep` and `Tools/awk` both render under a `TOOLS` header). `wishingfn.cli.split_label` and `build_menu_rows` produce the row plan that both `menu()` and `manage()` consume. Group membership is purely a presentation of the saved label — there is no separate group field on disk. Items with no `/` render at the same indent and need no header.

Favorites are linearly ordered. Both UIs support left-button drag to reorder; the row that the drop falls inside (or the spot just before a header) determines insertion. Reordering across groups changes the linear list only — to actually move a favorite into a different group the user must rename its label.

Right-clicking a favorite in either UI calls `open_value(value, kind, shell=True)`. For `path` kinds this opens a terminal at the directory (or the file's parent); for `url` kinds it opens a console that prints the URL; for `command` kinds it falls through to the existing terminal flow.

Daemon dedupes hotkey commands purely by drain, never by time window. After `execute_command` returns, `drain_duplicates` consumes any same-named commands that piled up while the handler was running and pushes back the first different command it finds. The mainloop close path is `window.destroy()` directly (no fade-out) so the queue is drained the moment the menu disappears, and the next `caps+x` press always wins.

Outside-click dismissal polls the mouse every 25 ms and combines `GetAsyncKeyState`'s 0x8000 (currently down) and 0x0001 (clicked since last poll) bits so quick clicks between polls are not lost. The watcher keeps polling during rename dialogs and drag-and-drop but only triggers `close_menu` while neither is active.

The menu canvas caps itself at `layout["max_visible"]` rows (default 14). When the row count exceeds the cap, a thin scroll-track is drawn on the right and `scroll["offset"]` plus mousewheel / Page Up / Page Down move the viewport without changing the selection. Adding, deleting or renaming an entry calls `rebuild_rows`, which recomputes `layout["height"]`, resizes both the canvas and the window geometry, and reclamps the scroll offset — so the chrome always tightly fits the current row count.

## Data

Favorites are stored as JSON:

- Windows: `%APPDATA%\WishingFn\favorites.json`
- macOS: `~/Library/Application Support/WishingFn/favorites.json`
- Linux: `$XDG_CONFIG_HOME/wishingfn/favorites.json` or `~/.config/wishingfn/favorites.json`

Each favorite has:

```json
{
  "kind": "path | url | command",
  "value": "...",
  "label": "..."
}
```

## Build Windows Package

```powershell
.\scripts\build-windows.ps1 -Version 0.1.0
```

Outputs:

```text
dist\WishingFn\
dist\WishingFn-windows-x64-0.1.0.zip
```

## Local Windows Install From Built Package

```powershell
.\scripts\install-windows.ps1
```

This copies the built package to `%LOCALAPPDATA%\WishingFn`, creates a user Startup-folder autostart shortcut, and prints the manual start command.

## Remote Windows Install / Update / Uninstall

Wrapper:

```powershell
irm https://raw.githubusercontent.com/Karl0007/WishingFn/main/scripts/install/install.ps1 | iex
irm https://raw.githubusercontent.com/Karl0007/WishingFn/main/scripts/install/update.ps1 | iex
irm https://raw.githubusercontent.com/Karl0007/WishingFn/main/scripts/install/uninstall.ps1 | iex
$env:WISHINGFN_PURGE_DATA="1"; irm https://raw.githubusercontent.com/Karl0007/WishingFn/main/scripts/install/uninstall.ps1 | iex
```

Implementation: `scripts/install/install-latest-windows.ps1`.

The installer downloads `https://github.com/Karl0007/WishingFn/releases/latest/download/WishingFn-windows-x64.zip` directly to avoid GitHub API rate limits.

## macOS / Linux Status

`scripts/install/install.sh` downloads platform release assets; macOS/Linux runtime permissions still need real-device verification:

```bash
curl -fsSL https://raw.githubusercontent.com/Karl0007/WishingFn/main/scripts/install/install.sh | bash
curl -fsSL https://raw.githubusercontent.com/Karl0007/WishingFn/main/scripts/install/install.sh | bash -s -- update
curl -fsSL https://raw.githubusercontent.com/Karl0007/WishingFn/main/scripts/install/install.sh | bash -s -- uninstall
```

macOS/Linux packaging jobs are present in `.github/workflows/release.yml`. The workflow downloads Kanata v1.11.0 zip assets (`linux-binaries-x64.zip`, `macos-binaries-x64.zip`, `macos-binaries-arm64.zip`) and picks a `cmd_allowed` binary when present. OS permissions should be verified on real machines.

## GitHub Release

Push a tag to publish the Windows zip:

```powershell
git tag v0.1.0
git push origin v0.1.0
```

Workflow: `.github/workflows/release.yml`.

## Verification Checklist

```powershell
python -m py_compile wishingfn\__init__.py wishingfn\__main__.py wishingfn\cli.py scripts\wishingfn_entry.py
.\scripts\build-windows.ps1 -Version dev
dist\WishingFn\WishingFn.exe --help
```

Kanata config smoke test:

```powershell
$p = Start-Process -FilePath dist\WishingFn\WishingFn.exe -ArgumentList run-kanata -WorkingDirectory dist\WishingFn -PassThru -RedirectStandardOutput kanata.out -RedirectStandardError kanata.err
Start-Sleep -Seconds 3
Stop-Process -Id $p.Id -Force
Get-Content kanata.out
```

Expected evidence includes `config file is valid` and `entering the processing loop`.

## Linux Keyboard Capture

`config/wishingfn.kbd` keeps a `__WISHINGFN_KEYBOARDS__` placeholder inside `defcfg`.
`materialize_runtime_config` replaces it with a `linux-dev-names-include` block built
from auto-detected keyboards (`/proc/bus/input/devices`: `kbd` handler plus a letter-key
bitmap, excluding mouse composites and kanata/libvirtualhid/steamos-manager) plus optional
overrides from `~/.config/wishingfn/keyboards.txt` (`name` forces a device, `!name` excludes).
The placeholder must render to nothing on Windows/macOS. Do not remove the placeholder
on Linux: Kanata without an include list grabs every input device, including touchpads,
mice and gamepads, which breaks normal pointer/gamepad input.

The Kanata push-message listener must keep a long-lived socket. `socket.create_connection`
timeouts apply to later reads too; a short timeout used to reconnect every second and
Kanata leaked one accepted socket per reconnect.

Kanata's own device watcher does not reliably register keyboards that appear after
startup (notably Bluetooth keyboards that connect after boot). `run_kanata` therefore
monitors `/proc/bus/input/devices` every two seconds and restarts kanata when a name
listed in `keyboards.txt` becomes newly present; startup scanning then picks it up.
