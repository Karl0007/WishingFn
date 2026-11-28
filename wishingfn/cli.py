from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

APP_NAME = "WishingFn"
KANATA_HOST = "127.0.0.1"
KANATA_PORT = 47864
EMPTY_CLIPBOARD_MARKERS = (
    "CLIPBOARD selection doesn't exist",
    "selection doesn't exist",
    "target STRING not available",
    "target \"STRING\" not available",
)
COMMANDS = {
    "add-clipboard",
    "open-clipboard",
    "menu",
    "manage",
    "config-path",
    "run-kanata",
    "install-autostart",
    "uninstall-autostart",
}


class Favorite:
    __slots__ = ("kind", "value", "label")

    def __init__(self, kind: str, value: str, label: str) -> None:
        self.kind = kind
        self.value = value
        self.label = label


def split_label(label: str) -> tuple[str, str]:
    """Split a label into (group, leaf). `Tools/grep` -> (`Tools`, `grep`).

    Only the FIRST `/` is treated as a separator; nested `Tools/Net/curl` becomes
    (`Tools`, `Net/curl`). A label with no `/` belongs to the empty group.
    """
    head, sep, tail = label.partition("/")
    if not sep:
        return "", label
    head = head.strip()
    tail = tail.strip()
    if not head or not tail:
        return "", label
    return head, tail


def build_menu_rows(favorites: list["Favorite"]) -> list[dict]:
    """Walk favorites in list order, inserting a header row whenever the group
    changes (including back-to-empty). Each row is one of:
      {"kind": "header", "group": "Tools"}
      {"kind": "item",   "fav_index": 3, "group": "Tools", "leaf": "grep"}
    Empty-group items render without a preceding header.
    """
    rows: list[dict] = []
    last_group: str | None = None
    for index, favorite in enumerate(favorites):
        group, leaf = split_label(favorite.label)
        if group and group != last_group:
            rows.append({"kind": "header", "group": group})
            last_group = group
        elif not group:
            last_group = ""
        rows.append({"kind": "item", "fav_index": index, "group": group, "leaf": leaf})
    return rows


def load_ui():
    from . import ui

    return ui


def which(command: str) -> str | None:
    import shutil

    return shutil.which(command)


def app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def resource_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return app_root()


def bundled_kanata() -> Path:
    name = "kanata.exe" if platform.system() == "Windows" else "kanata"
    roots = [app_root(), resource_root()]
    for root in roots:
        candidate = root / "vendor" / "kanata" / name
        if candidate.exists():
            return candidate
    return roots[-1] / "vendor" / "kanata" / name


def bundled_config() -> Path:
    roots = [app_root(), resource_root()]
    for root in roots:
        candidate = root / "config" / "wishingfn.kbd"
        if candidate.exists():
            return candidate
    return roots[-1] / "config" / "wishingfn.kbd"


def command_launcher() -> str:
    if platform.system() == "Windows":
        if (app_root() / "WishingFn.exe").exists():
            return "WishingFn.exe"
        return "wishingfn.cmd"
    return "wishingfn"


def runtime_config_path() -> Path:
    return config_dir() / "wishingfn.kbd"


def materialize_runtime_config(config: Path) -> Path:
    rendered = config.read_text(encoding="utf-8")
    rendered = rendered.replace("__WISHINGFN_CMD__", command_launcher())
    rendered = rendered.replace("__WISHINGFN_ADD__", hotkey_command("add-clipboard"))
    rendered = rendered.replace("__WISHINGFN_OPEN__", hotkey_command("open-clipboard"))
    rendered = rendered.replace("__WISHINGFN_MENU__", hotkey_command("menu"))
    rendered = rendered.replace("__WISHINGFN_KEYBOARDS__", render_keyboard_block())
    target = runtime_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or target.read_text(encoding="utf-8") != rendered:
        target.write_text(rendered, encoding="utf-8", newline="\n")
    return target


def config_dir() -> Path:
    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / APP_NAME
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_NAME.lower()


def keyboards_file() -> Path:
    """Optional keyboard overrides, one device name per line ('#' comments).

    Prefix a name with '!' to exclude an auto-detected device.
    """
    return config_dir() / "keyboards.txt"


SKIP_KEYBOARD_NAMES = {"kanata", "libvirtualhid Keyboard", "steamos-manager"}
LETTER_KEY_CODES = range(30, 45)  # KEY_A..KEY_Z
MIN_LETTER_KEYS = 10


def _letter_key_count(block: str) -> int:
    keyline = ""
    for line in block.splitlines():
        if line.startswith("B: KEY="):
            keyline = line.split("=", 1)[1].strip()
            break
    words = keyline.split()

    def has(code: int) -> bool:
        index = len(words) - 1 - code // 64
        return index >= 0 and bool((int(words[index], 16) >> (code % 64)) & 1)

    return sum(1 for code in LETTER_KEY_CODES if has(code))


def keyboard_names_from_proc(text: str) -> list[str]:
    """Pick real keyboards out of /proc/bus/input/devices.

    Kanata without an include list grabs every input device, so only devices
    with a keyboard handler and a letter-key bitmap are selected. Pointer,
    gamepad, power/video and our own virtual devices are left alone.
    """
    names: list[str] = []
    for block in text.strip().split("\n\n"):
        if not block.strip():
            continue
        name = ""
        handlers = ""
        for line in block.splitlines():
            if line.startswith("N: Name="):
                parts = line.split('"')
                if len(parts) >= 3:
                    name = parts[1]
            elif line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1]
        if not name or name in SKIP_KEYBOARD_NAMES:
            continue
        # Keyboard interfaces that live on a mouse/controller composite device
        # (e.g. "Mouse for Windows") belong to the pointer side; leave them.
        if "mouse" in name.lower():
            continue
        if "kbd" not in handlers.split():
            continue
        if _letter_key_count(block) < MIN_LETTER_KEYS:
            continue
        if name not in names:
            names.append(name)
    return names


def detect_keyboard_names() -> list[str]:
    if platform.system() != "Linux":
        return []
    try:
        text = Path("/proc/bus/input/devices").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return keyboard_names_from_proc(text)


def load_keyboard_overrides() -> tuple[list[str], set[str]]:
    path = keyboards_file()
    includes: list[str] = []
    excludes: set[str] = set()
    if not path.exists():
        return includes, excludes
    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.split("#", 1)[0].strip()
        if not value:
            continue
        if value.startswith("!"):
            name = value[1:].strip()
            if name:
                excludes.add(name)
        elif value not in includes:
            includes.append(value)
    return includes, excludes


def load_keyboard_names() -> list[str]:
    """Auto-detected keyboards plus user overrides (Linux only)."""
    if platform.system() != "Linux":
        return []
    names = detect_keyboard_names()
    includes, excludes = load_keyboard_overrides()
    for name in includes:
        if name not in names:
            names.append(name)
    return [name for name in names if name not in excludes]


def render_keyboard_block() -> str:
    """Build the `linux-dev-names-include` block for the Kanata config.

    Kanata grabs every input device when no include list is present, which
    breaks touchpads, mice and gamepads. WishingFn therefore only grabs the
    auto-detected keyboards (plus overrides) here.
    """
    names = load_keyboard_names()
    if platform.system() != "Linux" or not names:
        return ""
    lines = ["  linux-dev-names-include ("]
    lines.extend(f'    "{name}"' for name in names)
    lines.append("  )")
    return "\n".join(lines) + "\n"


def data_file() -> Path:
    return config_dir() / "favorites.json"


def hotkey_command(command: str) -> str:
    if platform.system() == "Windows" and (app_root() / "WishingFn.exe").exists():
        return f'"{app_root() / "WishingFn.exe"}" {command}'
    return f"{command_launcher()} {command}"


def menu_lock_file() -> Path:
    return config_dir() / "menu.lock"


def acquire_menu_lock():
    if platform.system() == "Windows":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "WishingFnMenuMutex")
        if not handle:
            return None
        if kernel32.GetLastError() == 183:
            kernel32.CloseHandle(handle)
            return None
        return lambda: kernel32.CloseHandle(handle)

    lock_path = menu_lock_file()
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return None
    os.write(fd, str(os.getpid()).encode("utf-8"))

    def release() -> None:
        try:
            os.close(fd)
        finally:
            lock_path.unlink(missing_ok=True)

    return release


def normalize_clipboard_text(text: str) -> str:
    text = text.strip().strip("\ufeff")
    if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
        text = text[1:-1].strip()
    return text


def is_empty_clipboard_error(message: str) -> bool:
    return any(marker.lower() in message.lower() for marker in EMPTY_CLIPBOARD_MARKERS)


def should_accept_copied_selection(previous: str, current: str, had_previous: bool) -> bool:
    if not current:
        return False
    if not had_previous:
        return True
    return current != previous


def restore_clipboard(previous: str, had_previous: bool) -> None:
    if not had_previous:
        return
    try:
        write_clipboard(previous)
    except Exception:
        pass


def read_clipboard() -> str:
    system = platform.system()
    if system == "Windows":
        try:
            from tkinter import Tk

            root = Tk()
            root.withdraw()
            text = root.clipboard_get()
            root.destroy()
            return normalize_clipboard_text(text)
        except Exception as exc:
            message = str(exc)
            if is_empty_clipboard_error(message):
                return ""
            raise RuntimeError(f"Unable to read clipboard: {message}") from exc

    candidates = []
    if system == "Darwin":
        candidates = [["pbpaste"]]
    else:
        candidates = [["wl-paste", "-n"], ["xclip", "-selection", "clipboard", "-o"], ["xsel", "--clipboard", "--output"]]

    for command in candidates:
        if which(command[0]):
            completed = subprocess.run(command, check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if completed.returncode == 0:
                return normalize_clipboard_text(completed.stdout)
            error = (completed.stderr or completed.stdout or "").strip()
            if is_empty_clipboard_error(error):
                return ""
    raise RuntimeError("No supported clipboard command found.")


def write_clipboard(text: str) -> None:
    system = platform.system()
    if system == "Windows":
        from tkinter import Tk

        root = Tk()
        root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
        root.destroy()
        return
    if system == "Darwin" and which("pbcopy"):
        subprocess.run(["pbcopy"], input=text, text=True, check=True)
        return
    if which("wl-copy"):
        subprocess.run(["wl-copy"], input=text, text=True, check=True)
        return
    if which("xclip"):
        subprocess.run(["xclip", "-selection", "clipboard"], input=text, text=True, check=True)
        return
    if which("xsel"):
        subprocess.run(["xsel", "--clipboard", "--input"], input=text, text=True, check=True)
        return
    raise RuntimeError("No supported clipboard writer found.")


def wait_for_trigger_release(timeout: float = 0.5) -> None:
    """Wait briefly for the hotkey trigger key (CapsLock on Windows) to be physically released.

    The kanata WishingFn layer is engaged while CapsLock is held. Sending a synthetic
    Ctrl+C (or other layer-mapped key) before the user releases CapsLock causes the
    keystroke to be intercepted and remapped, breaking selection capture.
    """
    if platform.system() != "Windows":
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not (user32.GetAsyncKeyState(0x14) & 0x8000):
                break
            time.sleep(0.01)
    except Exception:
        return


def copy_selection_to_clipboard() -> None:
    system = platform.system()
    if system == "Windows":
        import ctypes

        user32 = ctypes.windll.user32
        user32.keybd_event(0x11, 0, 0, 0)
        user32.keybd_event(0x43, 0, 0, 0)
        user32.keybd_event(0x43, 0, 2, 0)
        user32.keybd_event(0x11, 0, 2, 0)
        return
    if system == "Darwin":
        subprocess.run(["osascript", "-e", 'tell application "System Events" to keystroke "c" using command down'], check=False)
        return
    if which("ydotool"):
        subprocess.run(["ydotool", "key", "29:1", "46:1", "46:0", "29:0"], check=False)
        return
    if which("xdotool"):
        subprocess.run(["xdotool", "key", "ctrl+c"], check=False)
        return
    raise RuntimeError("No supported selection copy command found.")


def read_selected_text(timeout: float = 0.8) -> str:
    previous = ""
    had_previous = False
    try:
        previous = read_clipboard()
        had_previous = True
    except Exception:
        previous = ""
        had_previous = False

    wait_for_trigger_release()
    try:
        copy_selection_to_clipboard()
    except Exception:
        return ""

    deadline = time.monotonic() + timeout
    selected = ""
    while time.monotonic() < deadline:
        time.sleep(0.05)
        try:
            current = read_clipboard()
        except Exception:
            continue
        if should_accept_copied_selection(previous, current, had_previous):
            selected = current
            break

    restore_clipboard(previous, had_previous)

    return selected


def read_target_text() -> str:
    selected = read_selected_text()
    if selected:
        return selected
    return read_clipboard()


def infer_kind(value: str) -> str:
    if looks_like_url(value):
        return "url"
    if looks_like_path(value):
        return "path"
    return "command"


def looks_like_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def looks_like_path(value: str) -> bool:
    if not value:
        return False
    expanded = expand_path(value)
    if expanded.exists():
        return True
    if value.startswith(("~/", "./", "../", "/")):
        return True
    if len(value) >= 3 and value[1:3] in (":\\", ":/"):
        return True
    return False


def expand_path(value: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(value)))


def load_favorites() -> list[Favorite]:
    path = data_file()
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    favorites = []
    for item in raw:
        value = str(item.get("value", "")).strip()
        if not value:
            continue
        kind = item.get("kind") or infer_kind(value)
        label = item.get("label") or default_label(kind, value)
        favorites.append(Favorite(kind=kind, value=value, label=label))
    return favorites


def save_favorites(favorites: list[Favorite]) -> None:
    path = data_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = [{"kind": favorite.kind, "value": favorite.value, "label": favorite.label} for favorite in favorites]
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def default_label(kind: str, value: str) -> str:
    if kind == "path":
        name = expand_path(value).name
        return name or value
    if kind == "url":
        parsed = urlparse(value)
        return parsed.netloc or value
    return value.splitlines()[0][:80]


def ask_label(default: str) -> str | None:
    return load_ui().ask_label(default)

def add_clipboard() -> int:
    value = read_target_text()
    if not value:
        notify("WishingFn", "Selection and clipboard are empty.")
        return 1
    kind = infer_kind(value)
    favorites = load_favorites()
    if any(favorite.value == value for favorite in favorites):
        notify("WishingFn", "Already favorited.")
        return 0
    label = ask_label(default_label(kind, value))
    if label is None:
        return 0
    favorites.append(Favorite(kind=kind, value=value, label=label))
    save_favorites(favorites)
    notify("WishingFn", f"Favorited {kind}: {label}")
    return 0


def open_clipboard() -> int:
    value = read_target_text()
    if not value:
        notify("WishingFn", "Selection and clipboard are empty.")
        return 1
    return open_value(value, infer_kind(value))


def open_value(value: str, kind: str, shell: bool = False) -> int:
    if kind == "url":
        if shell:
            return open_url_in_shell(value)
        import webbrowser

        webbrowser.open(value)
        return 0
    if kind == "path":
        path = expand_path(value)
        if not path.exists():
            notify("WishingFn", f"Path does not exist: {value}")
            return 1
        if shell:
            cwd = path if path.is_dir() else path.parent
            return open_shell(cwd)
        open_path(path)
        return 0
    return run_command(value)


def open_url_in_shell(url: str) -> int:
    system = platform.system()
    if system == "Windows":
        subprocess.Popen(
            ["powershell.exe", "-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"Write-Host {json.dumps(url)}"],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
        return 0
    return run_command(f"echo {json.dumps(url)}")


def open_path(path: Path) -> None:
    system = platform.system()
    if system == "Windows":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif system == "Darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def open_shell(cwd: Path) -> int:
    system = platform.system()
    if system == "Windows":
        subprocess.Popen(
            ["powershell.exe", "-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass"],
            cwd=str(cwd),
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
        return 0
    if system == "Darwin":
        script = f'''
tell application "Terminal"
  activate
  do script "cd {json.dumps(str(cwd))[1:-1]}"
end tell
'''
        subprocess.Popen(["osascript", "-e", script])
        return 0
    terminal = find_linux_terminal()
    shell = which("bash") or which("sh") or "sh"
    if terminal:
        name = Path(terminal).name.lower()
        if name == "wt":
            args = [terminal, "-d", str(cwd), shell]
        elif name == "gnome-terminal":
            args = [terminal, f"--working-directory={cwd}", "--", shell]
        else:
            args = [terminal, "--working-directory", str(cwd), "-e", shell]
        subprocess.Popen(args, start_new_session=True)
        return 0
    subprocess.Popen([shell], cwd=str(cwd), start_new_session=True)
    return 0


def run_command(command: str) -> int:
    system = platform.system()
    if system == "Windows":
        subprocess.Popen(
            ["powershell.exe", "-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
    elif system == "Darwin":
        script = f'''
tell application "Terminal"
  activate
  do script {json.dumps(command)}
end tell
'''
        subprocess.Popen(["osascript", "-e", script])
    else:
        terminal = find_linux_terminal()
        if terminal:
            subprocess.Popen(terminal_command(terminal, command), start_new_session=True)
        else:
            subprocess.Popen(command, shell=True, start_new_session=True, executable=which("bash") or None)
    return 0


def find_linux_terminal() -> str | None:
    for name in ("wt", "gnome-terminal", "konsole", "xfce4-terminal", "xterm"):
        path = which(name)
        if path:
            return path
    return None


def terminal_command(terminal: str, command: str) -> list[str]:
    name = Path(terminal).name.lower()
    shell = which("bash") or which("sh") or "sh"
    hold = f'{command}; printf "\n[WishingFn] Command finished. Press Enter to close..."; read _'
    if name == "wt":
        return [terminal, shell, "-lc", hold]
    if name == "gnome-terminal":
        return [terminal, "--", shell, "-lc", hold]
    if name == "konsole":
        return [terminal, "--hold", "-e", shell, "-lc", command]
    if name == "xfce4-terminal":
        return [terminal, "--hold", "-e", f'{shell} -lc {json.dumps(command)}']
    return [terminal, "-hold", "-e", shell, "-lc", command]


def manage() -> int:
    return load_ui().manage(load_favorites, save_favorites, open_value, Favorite, build_menu_rows)

def menu() -> int:
    return load_ui().menu(load_favorites, save_favorites, open_value, acquire_menu_lock, Favorite, build_menu_rows)

def notify(title: str, message: str) -> None:
    return load_ui().notify(title, message)

def print_config_path() -> int:
    print(data_file())
    return 0


def parse_kanata_message(line: str) -> str | None:
    try:
        payload = json.loads(line)
    except json.JSONDecodeError:
        return None
    message_push = payload.get("MessagePush")
    if isinstance(message_push, dict):
        message = message_push.get("message")
        if isinstance(message, str):
            return message
        if isinstance(message, list) and len(message) == 1 and isinstance(message[0], str):
            return message[0]
    return None


def drain_duplicates(command_queue, command: str) -> int:
    """Pop same-named commands that piled up while a handler ran.

    Returns the count drained. The first different command is pushed back
    so it still runs in order. Pure FIFO consumption — no time windows.
    """
    from queue import Empty

    drained = 0
    while True:
        try:
            extra = command_queue.get_nowait()
        except Empty:
            break
        if extra == command:
            drained += 1
            continue
        command_queue.put(extra)
        break
    return drained


def start_kanata_message_listener(stop_event, command_queue):
    import socket
    from threading import Thread

    allowed = {"add-clipboard", "open-clipboard", "menu"}

    def listen() -> None:
        while not stop_event.is_set():
            try:
                connection = socket.create_connection((KANATA_HOST, KANATA_PORT), timeout=5)
            except OSError:
                time.sleep(0.5)
                continue
            try:
                # This is a long-lived push stream. The 1s connect timeout used
                # to apply to reads as well, so every idle second looked like a
                # dead connection and reconnected; Kanata does not reap the old
                # accepted sockets, which leaked one fd per second.
                connection.settimeout(None)
                connection.sendall(b'{"RequestFakeKeyNames":{}}\n')
                with connection.makefile("r", encoding="utf-8") as stream:
                    while not stop_event.is_set():
                        line = stream.readline()
                        if not line:
                            break
                        command = parse_kanata_message(line)
                        if command in allowed:
                            command_queue.put(command)
            except OSError:
                pass
            finally:
                connection.close()
            if not stop_event.is_set():
                time.sleep(0.2)

    thread = Thread(target=listen, daemon=True)
    thread.start()
    return thread


def start_keyboard_monitor(stop_event, restart_event, present: set[str]) -> None:
    """Restart kanata when a keyboard appears after startup.

    Kanata's own watcher does not reliably register keyboards that show up
    later (Bluetooth keyboards that connect after boot), so the service
    re-detects the keyboard list and relaunches kanata once a new one appears.
    """
    from threading import Thread

    def watch() -> None:
        while not stop_event.wait(2.0):
            current = set(load_keyboard_names())
            if current - present:
                present.clear()
                present.update(current)
                restart_event.set()
            else:
                present.clear()
                present.update(current)

    Thread(target=watch, daemon=True).start()


def run_kanata() -> int:
    from queue import Empty, Queue
    from threading import Event

    kanata = bundled_kanata()
    config = bundled_config()
    if not kanata.exists():
        raise RuntimeError(f"Bundled Kanata not found: {kanata}")
    if not config.exists():
        raise RuntimeError(f"Kanata config not found: {config}")
    config = materialize_runtime_config(config)
    stop_event = Event()
    restart_event = Event()
    command_queue = Queue()
    env = os.environ.copy()
    env["PATH"] = str(app_root()) + os.pathsep + env.get("PATH", "")
    args = [str(kanata), "--cfg", str(config), "--port", str(KANATA_PORT)]
    configured = set(load_keyboard_names()) if platform.system() == "Linux" else set()
    present = set(configured)

    def launch():
        if platform.system() == "Windows":
            return subprocess.Popen(args, cwd=str(app_root()), env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        return subprocess.Popen(args, cwd=str(app_root()), env=env)

    try:
        process = launch()
        if configured:
            start_keyboard_monitor(stop_event, restart_event, present)
        start_kanata_message_listener(stop_event, command_queue)
        while process.poll() is None:
            if restart_event.is_set():
                restart_event.clear()
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                config = materialize_runtime_config(bundled_config())
                process = launch()
                continue
            try:
                command = command_queue.get(timeout=0.02)
            except Empty:
                continue
            try:
                execute_command(command)
            except Exception as exc:
                notify("WishingFn", str(exc))
            drain_duplicates(command_queue, command)
        return process.returncode or 0
    finally:
        stop_event.set()


def windows_startup_file() -> Path:
    startup_dir = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return startup_dir / "WishingFn.cmd"


def install_autostart() -> int:
    system = platform.system()
    exe = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else Path(sys.argv[0]).resolve()
    if system == "Windows":
        startup_file = windows_startup_file()
        startup_file.parent.mkdir(parents=True, exist_ok=True)
        startup_file.write_text(f'@echo off\r\nstart "" /min "{exe}" run-kanata\r\n', encoding="utf-8")
        notify("WishingFn", f"Installed Windows autostart shortcut: {startup_file}")
        return 0
    if system == "Darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / "com.karl0007.wishingfn.plist"
        plist.parent.mkdir(parents=True, exist_ok=True)
        plist.write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.karl0007.wishingfn</string>
  <key>ProgramArguments</key>
  <array><string>{exe}</string><string>run-kanata</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>/tmp/wishingfn.out</string>
  <key>StandardErrorPath</key><string>/tmp/wishingfn.err</string>
</dict>
</plist>
''', encoding="utf-8")
        subprocess.run(["launchctl", "unload", str(plist)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["launchctl", "load", str(plist)], check=False)
        notify("WishingFn", f"Installed macOS LaunchAgent: {plist}")
        return 0
    service = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd" / "user" / "wishingfn.service"
    service.parent.mkdir(parents=True, exist_ok=True)
    service.write_text(f'''[Unit]
Description=WishingFn

[Service]
ExecStart={exe} run-kanata
Restart=always
RestartSec=2

[Install]
WantedBy=default.target
''', encoding="utf-8")
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
    subprocess.run(["systemctl", "--user", "enable", "--now", "wishingfn.service"], check=False)
    notify("WishingFn", f"Installed Linux systemd user service: {service}")
    return 0


def uninstall_autostart() -> int:
    system = platform.system()
    if system == "Windows":
        startup_file = windows_startup_file()
        startup_file.unlink(missing_ok=True)
        subprocess.run(["cmd", "/c", "schtasks /Delete /TN WishingFn /F >nul 2>nul"], check=False)
        notify("WishingFn", "Removed Windows autostart shortcut: WishingFn")
        return 0
    if system == "Darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / "com.karl0007.wishingfn.plist"
        subprocess.run(["launchctl", "unload", str(plist)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        plist.unlink(missing_ok=True)
        notify("WishingFn", "Removed macOS LaunchAgent: com.karl0007.wishingfn")
        return 0
    service = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd" / "user" / "wishingfn.service"
    subprocess.run(["systemctl", "--user", "disable", "--now", "wishingfn.service"], check=False)
    service.unlink(missing_ok=True)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
    notify("WishingFn", "Removed Linux systemd user service: wishingfn")
    return 0

def build_parser() -> argparse.ArgumentParser:
    import argparse

    parser = argparse.ArgumentParser(prog="wishingfn", description="Lightweight favorites and clipboard opener for MagicFn-style workflows.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("add-clipboard", help="Favorite the current clipboard text as a path, URL, or command.")
    subparsers.add_parser("open-clipboard", help="Open the current clipboard path/URL, or run it as a command.")
    subparsers.add_parser("menu", help="Open the lightweight favorites menu.")
    subparsers.add_parser("manage", help="Open the full favorites management panel.")
    subparsers.add_parser("config-path", help="Print the favorites file path.")
    subparsers.add_parser("run-kanata", help="Run bundled Kanata with WishingFn config.")
    subparsers.add_parser("install-autostart", help="Install WishingFn autostart.")
    subparsers.add_parser("uninstall-autostart", help="Remove WishingFn autostart.")
    return parser


def execute_command(command: str) -> int:
    if command == "add-clipboard":
        return add_clipboard()
    if command == "open-clipboard":
        return open_clipboard()
    if command == "menu":
        return menu()
    if command == "manage":
        return manage()
    if command == "config-path":
        return print_config_path()
    if command == "run-kanata":
        return run_kanata()
    if command == "install-autostart":
        return install_autostart()
    if command == "uninstall-autostart":
        return uninstall_autostart()
    return 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        if len(argv) == 1 and argv[0] in COMMANDS:
            return execute_command(argv[0])
        args = build_parser().parse_args(argv)
        return execute_command(args.command)
    except Exception as exc:
        notify("WishingFn", str(exc))
        return 1
    return 1
