import os
import platform
import sys
import time
from pathlib import Path


def ask_label(default: str) -> str | None:
    try:
        from tkinter import Tk, simpledialog

        root = Tk()
        root.withdraw()
        label = simpledialog.askstring("WishingFn", "Alias / display name:", initialvalue=default)
        root.destroy()
        if label is None:
            return None
        label = label.strip()
        return label or default
    except Exception:
        return default


def manage(load_favorites, save_favorites, open_value, Favorite) -> int:
    from tkinter import Button, END, LEFT, RIGHT, SINGLE, BOTH, X, Y, Frame, Listbox, Scrollbar, Tk, messagebox, simpledialog

    favorites = load_favorites()
    root = Tk()
    root.title("WishingFn Favorites")
    root.geometry("820x460")

    frame = Frame(root)
    frame.pack(fill=BOTH, expand=True, padx=10, pady=10)

    scrollbar = Scrollbar(frame)
    scrollbar.pack(side=RIGHT, fill=Y)

    listbox = Listbox(frame, selectmode=SINGLE, yscrollcommand=scrollbar.set)
    listbox.pack(side=LEFT, fill=BOTH, expand=True)
    scrollbar.config(command=listbox.yview)

    def refresh() -> None:
        listbox.delete(0, END)
        for favorite in favorites:
            listbox.insert(END, f"[{favorite.kind}] {favorite.label}    {favorite.value}")

    def selected_index() -> int | None:
        selection = listbox.curselection()
        if not selection:
            return None
        return int(selection[0])

    def open_selected(event=None) -> None:
        index = selected_index()
        if index is None:
            return
        favorite = favorites[index]
        if open_value(favorite.value, favorite.kind) == 0:
            root.destroy()

    def rename_selected(event=None) -> None:
        index = selected_index()
        if index is None:
            return
        favorite = favorites[index]
        label = simpledialog.askstring("WishingFn", "Alias / display name:", initialvalue=favorite.label, parent=root)
        if not label:
            return
        favorites[index] = Favorite(kind=favorite.kind, value=favorite.value, label=label.strip())
        save_favorites(favorites)
        refresh()
        listbox.selection_set(index)

    def delete_selected(event=None) -> None:
        index = selected_index()
        if index is None:
            return
        favorite = favorites[index]
        if messagebox.askyesno("WishingFn", f"Delete favorite?\n\n{favorite.label}\n{favorite.value}"):
            del favorites[index]
            save_favorites(favorites)
            refresh()

    buttons = Frame(root)
    buttons.pack(fill=X, padx=10, pady=(0, 10))
    Button(buttons, text="Open", command=open_selected).pack(side=LEFT, padx=(0, 8))
    Button(buttons, text="Rename", command=rename_selected).pack(side=LEFT, padx=(0, 8))
    Button(buttons, text="Delete", command=delete_selected).pack(side=LEFT, padx=(0, 8))
    Button(buttons, text="Close", command=root.destroy).pack(side=LEFT)

    listbox.bind("<Double-Button-1>", open_selected)
    listbox.bind("<Return>", open_selected)
    listbox.bind("<F2>", rename_selected)
    listbox.bind("<Delete>", delete_selected)
    refresh()
    if favorites:
        listbox.selection_set(0)
    root.mainloop()
    return 0


def menu(load_favorites, save_favorites, open_value, acquire_menu_lock, Favorite) -> int:
    from tkinter import Canvas, Tk, simpledialog

    release_menu_lock = acquire_menu_lock()
    if release_menu_lock is None:
        return 0

    favorites = load_favorites()
    root = Tk()
    root.withdraw()

    if not favorites:
        notify("WishingFn", "No favorites yet.")
        root.destroy()
        return 0

    window = root
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    alpha = {"value": 0.0}
    try:
        window.attributes("-alpha", alpha["value"])
    except Exception:
        alpha["value"] = 0.96

    transparent = "#ff00ff"
    try:
        window.configure(bg=transparent)
        window.attributes("-transparentcolor", transparent)
    except Exception:
        transparent = "#10131a"
        window.configure(bg=transparent)

    width = 470
    max_rows = min(len(favorites), 12)
    row_height = 52
    header_height = 42
    footer_height = 34
    outer_padding = 10
    inner_padding = 14
    height = outer_padding * 2 + header_height + row_height * max_rows + footer_height + 12
    x = root.winfo_pointerx() + 12
    y = root.winfo_pointery() + 12
    screen_width = root.winfo_screenwidth()
    screen_height = root.winfo_screenheight()
    x = min(x, max(0, screen_width - width - 12))
    y = min(y, max(0, screen_height - height - 44))
    window.geometry(f"{width}x{height}+{x}+{y}")

    selected = {"index": 0}
    state = {"renaming": False, "closing": False, "ignore_focus_until": 0.0}
    row_bounds: list[tuple[int, int, int, int, int]] = []

    canvas = Canvas(window, width=width, height=height, bg=transparent, highlightthickness=0, bd=0)
    canvas.pack(fill="both", expand=True)

    def rounded_rect(x1: int, y1: int, x2: int, y2: int, radius: int, fill: str, outline: str | None = None, width_px: int = 1) -> None:
        points = [
            x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
            x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
            x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
        ]
        canvas.create_polygon(points, smooth=True, splinesteps=24, fill=fill, outline=outline or fill, width=width_px)

    def kind_badge(kind: str) -> str:
        return {"path": "PATH", "url": "URL", "command": "CMD"}.get(kind, kind.upper())

    def trim(value: str, limit: int = 62) -> str:
        value = " ".join(value.split())
        return value if len(value) <= limit else value[: limit - 1] + "?"

    def visible_favorites() -> list[tuple[int, Favorite]]:
        start = max(0, min(selected["index"] - max_rows + 1, len(favorites) - max_rows))
        return list(enumerate(favorites[start : start + max_rows], start=start))

    def redraw() -> None:
        canvas.delete("all")
        row_bounds.clear()
        rounded_rect(8, 8, width - 8, height - 8, 20, "#111827", "#344155")
        rounded_rect(10, 10, width - 10, 78, 18, "#202a3a", "#202a3a")
        rounded_rect(10, 72, width - 10, height - 10, 18, "#151b26", "#151b26")
        canvas.create_text(inner_padding + 8, 30, text="WishingFn", anchor="w", fill="#f2f6ff", font=("Segoe UI", 11, "bold"))
        count_text = f"{len(favorites)} favorites"
        canvas.create_text(width - inner_padding - 10, 30, text=count_text, anchor="e", fill="#95a1b8", font=("Segoe UI", 8, "bold"))

        y_pos = outer_padding + header_height
        for index, favorite in visible_favorites():
            active = index == selected["index"]
            row_x1 = inner_padding
            row_y1 = y_pos
            row_x2 = width - inner_padding
            row_y2 = y_pos + row_height - 6
            fill = "#3b73ff" if active else "#202838"
            outline = "#7aa2ff" if active else "#273247"
            text_fill = "#ffffff" if active else "#edf1f8"
            sub_fill = "#dce7ff" if active else "#9aa6ba"
            rounded_rect(row_x1, row_y1, row_x2, row_y2, 13, fill, outline)
            canvas.create_text(row_x1 + 13, row_y1 + 15, text=favorite.label, anchor="w", fill=text_fill, font=("Segoe UI", 10, "bold"))
            badge = kind_badge(favorite.kind)
            badge_width = max(42, len(badge) * 8 + 16)
            rounded_rect(row_x2 - badge_width - 10, row_y1 + 10, row_x2 - 10, row_y1 + 30, 9, "#111827" if active else "#151b26", None)
            canvas.create_text(row_x2 - badge_width / 2 - 10, row_y1 + 20, text=badge, anchor="center", fill=sub_fill, font=("Segoe UI", 7, "bold"))
            canvas.create_text(row_x1 + 13, row_y1 + 35, text=trim(favorite.value), anchor="w", fill=sub_fill, font=("Segoe UI", 8))
            row_bounds.append((index, row_x1, row_y1, row_x2, row_y2))
            y_pos += row_height

        footer_y = height - outer_padding - 20
        canvas.create_text(inner_padding + 8, footer_y, text="Enter open   Del delete   F2 rename   Esc close", anchor="w", fill="#818ca0", font=("Segoe UI", 8))

    def row_at(event_x: int, event_y: int) -> int | None:
        for index, x1, y1, x2, y2 in row_bounds:
            if x1 <= event_x <= x2 and y1 <= event_y <= y2:
                return index
        return None

    def select(index: int) -> None:
        index = max(0, min(index, len(favorites) - 1))
        if index == selected["index"]:
            return
        selected["index"] = index
        redraw()

    def fade_to(target: float, done=None) -> None:
        try:
            current = float(window.attributes("-alpha"))
        except Exception:
            if done:
                done()
            return
        step = 0.12 if target > current else -0.12
        next_value = current + step
        if (step > 0 and next_value >= target) or (step < 0 and next_value <= target):
            window.attributes("-alpha", target)
            if done:
                done()
            return
        window.attributes("-alpha", max(0.0, min(0.96, next_value)))
        window.after(14, lambda: fade_to(target, done))

    def close_menu(done=None) -> None:
        if state["renaming"] or state["closing"]:
            return
        state["closing"] = True
        fade_to(0.0, lambda: (window.destroy(), done() if done else None))

    def open_index(index: int) -> None:
        favorite = favorites[index]
        close_menu(lambda: open_value(favorite.value, favorite.kind))

    def open_selected(event=None) -> None:
        open_index(selected["index"])

    def delete_selected(event=None) -> None:
        if not favorites:
            close_menu()
            return
        del favorites[selected["index"]]
        save_favorites(favorites)
        if not favorites:
            close_menu()
            return
        selected["index"] = min(selected["index"], len(favorites) - 1)
        redraw()

    def rename_selected(event=None) -> None:
        favorite = favorites[selected["index"]]
        state["renaming"] = True
        state["ignore_focus_until"] = time.monotonic() + 60.0
        window.attributes("-topmost", False)
        label = simpledialog.askstring("WishingFn", "Alias / display name:", initialvalue=favorite.label, parent=window)
        state["renaming"] = False
        state["ignore_focus_until"] = time.monotonic() + 0.8
        window.attributes("-topmost", True)
        if not window.winfo_exists():
            return
        if not label:
            window.focus_force()
            return
        favorites[selected["index"]] = Favorite(kind=favorite.kind, value=favorite.value, label=label.strip())
        save_favorites(favorites)
        redraw()
        window.focus_force()

    def move(delta: int) -> None:
        select(selected["index"] + delta)

    def pointer_inside_window() -> bool:
        pointer_x = window.winfo_pointerx()
        pointer_y = window.winfo_pointery()
        left = window.winfo_rootx()
        top = window.winfo_rooty()
        right = left + window.winfo_width()
        bottom = top + window.winfo_height()
        return left <= pointer_x <= right and top <= pointer_y <= bottom

    def watch_outside_click(previous_down: bool = False) -> None:
        if state["renaming"] or state["closing"]:
            return
        is_down = False
        if platform.system() == "Windows":
            try:
                import ctypes

                left_down = bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
                right_down = bool(ctypes.windll.user32.GetAsyncKeyState(0x02) & 0x8000)
                is_down = left_down or right_down
            except Exception:
                is_down = False
        if is_down and not previous_down and not pointer_inside_window():
            close_menu()
            return
        window.after(80, lambda: watch_outside_click(is_down))

    def on_motion(event) -> None:
        index = row_at(event.x, event.y)
        if index is not None:
            select(index)

    def on_click(event) -> None:
        index = row_at(event.x, event.y)
        if index is None:
            close_menu()
        else:
            open_index(index)

    canvas.bind("<Motion>", on_motion)
    canvas.bind("<ButtonRelease-1>", on_click)
    window.bind("<Escape>", lambda _event: close_menu())
    window.bind("<Return>", open_selected)
    window.bind("<Delete>", delete_selected)
    window.bind("<F2>", rename_selected)
    window.bind("<Down>", lambda _event: move(1))
    window.bind("<Up>", lambda _event: move(-1))

    redraw()
    window.deiconify()
    window.lift()
    window.focus_force()
    fade_to(0.96)
    window.after(300, watch_outside_click)
    try:
        root.mainloop()
    finally:
        release_menu_lock()
    return 0


def short_tip_text(text: str) -> str:
    text = " ".join(text.split())
    replacements = (
        ("Selection and clipboard are empty.", "Nothing to open"),
        ("Already favorited.", "Already saved"),
        ("No favorites yet.", "No favorites"),
    )
    for source, target in replacements:
        if text == source:
            return target
    if text.startswith("Favorited "):
        return "Saved"
    if text.startswith("Path does not exist:"):
        return "Path not found"
    if text.startswith("Installed "):
        return "Installed"
    if text.startswith("Removed "):
        return "Removed"
    return text if len(text) <= 36 else text[:35] + "?"


def notify(title: str, message: str) -> None:
    if os.environ.get("WISHINGFN_QUIET") == "1":
        return
    try:
        from tkinter import Canvas, Tk

        root = Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        try:
            root.attributes("-alpha", 0.0)
        except Exception:
            pass
        transparent = "#ff00ff"
        try:
            root.configure(bg=transparent)
            root.attributes("-transparentcolor", transparent)
        except Exception:
            transparent = "#10131a"
            root.configure(bg=transparent)

        text = short_tip_text(message.strip() or title)
        width = min(max(260, len(text) * 9 + 76), 460)
        height = 64
        canvas = Canvas(root, width=width, height=height, bg=transparent, highlightthickness=0, bd=0)
        canvas.pack(fill="both", expand=True)

        def rounded_rect(x1: int, y1: int, x2: int, y2: int, radius: int, fill: str, outline: str | None = None, width_px: int = 1) -> None:
            points = [
                x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
                x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
                x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
            ]
            canvas.create_polygon(points, smooth=True, splinesteps=30, fill=fill, outline=outline or fill, width=width_px)

        lower = text.lower()
        if any(word in lower for word in ("empty", "not found", "does not exist", "??")):
            accent = "#f3b64b"
        elif any(word in lower for word in ("favorited", "installed", "removed", "success", "??")):
            accent = "#5bd38b"
        else:
            accent = "#8aa4ff"

        rounded_rect(8, 8, width - 8, height - 8, 20, "#141a22", "#465164", 1)
        canvas.create_oval(28, height // 2 - 6, 40, height // 2 + 6, fill=accent, outline=accent)
        canvas.create_text(width // 2 + 12, height // 2, text=text, anchor="center", fill="#f2f5f9", font=("Segoe UI", 12, "bold"), width=width - 92)

        x = (root.winfo_screenwidth() - width) // 2
        y = int(root.winfo_screenheight() * 0.66)
        root.geometry(f"{width}x{height}+{x}+{y}")

        def fade(target: float, done=None) -> None:
            try:
                current = float(root.attributes("-alpha"))
            except Exception:
                if done:
                    done()
                return
            step = 0.16 if target > current else -0.14
            next_value = current + step
            if (step > 0 and next_value >= target) or (step < 0 and next_value <= target):
                root.attributes("-alpha", target)
                if done:
                    done()
                return
            root.attributes("-alpha", max(0.0, min(0.92, next_value)))
            root.after(10, lambda: fade(target, done))

        def close() -> None:
            fade(0.0, root.destroy)

        root.bind("<ButtonRelease-1>", lambda _event: close())
        fade(0.92)
        root.after(1500, close)
        root.mainloop()
    except Exception:
        print(f"{title}: {message}", file=sys.stderr)
