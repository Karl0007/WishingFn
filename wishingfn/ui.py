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


def manage(load_favorites, save_favorites, open_value, Favorite, build_menu_rows) -> int:
    from tkinter import Button, END, LEFT, RIGHT, BROWSE, BOTH, X, Y, Frame, Listbox, Scrollbar, Tk, messagebox, simpledialog

    favorites = load_favorites()
    root = Tk()
    root.title("WishingFn Favorites")
    root.geometry("820x460")

    frame = Frame(root)
    frame.pack(fill=BOTH, expand=True, padx=10, pady=10)

    scrollbar = Scrollbar(frame)
    scrollbar.pack(side=RIGHT, fill=Y)

    listbox = Listbox(frame, selectmode=BROWSE, yscrollcommand=scrollbar.set, activestyle="dotbox", font=("Consolas", 10))
    listbox.pack(side=LEFT, fill=BOTH, expand=True)
    scrollbar.config(command=listbox.yview)

    rows: list[dict] = []
    drag = {"origin_listbox_idx": None, "active": False}

    def refresh(preserve_fav_index: int | None = None) -> None:
        nonlocal rows
        rows = build_menu_rows(favorites)
        listbox.delete(0, END)
        for row in rows:
            if row["kind"] == "header":
                listbox.insert(END, f"[{row['group']}]")
            else:
                fav = favorites[row["fav_index"]]
                indent = "    " if row["group"] else ""
                listbox.insert(END, f"{indent}{row['leaf']:<32} <{fav.kind}>  {fav.value}")
        if preserve_fav_index is not None:
            for i, row in enumerate(rows):
                if row["kind"] == "item" and row["fav_index"] == preserve_fav_index:
                    listbox.selection_clear(0, END)
                    listbox.selection_set(i)
                    listbox.activate(i)
                    listbox.see(i)
                    return
        if rows:
            for i, row in enumerate(rows):
                if row["kind"] == "item":
                    listbox.selection_set(i)
                    listbox.activate(i)
                    return

    def current_row() -> dict | None:
        selection = listbox.curselection()
        if not selection:
            return None
        idx = int(selection[0])
        if 0 <= idx < len(rows):
            return rows[idx]
        return None

    def current_fav_index() -> int | None:
        row = current_row()
        if row and row["kind"] == "item":
            return row["fav_index"]
        return None

    def open_selected(event=None, shell: bool = False) -> None:
        fav_index = current_fav_index()
        if fav_index is None:
            return
        favorite = favorites[fav_index]
        if open_value(favorite.value, favorite.kind, shell=shell) == 0:
            root.destroy()

    def open_selected_shell(event=None) -> None:
        open_selected(shell=True)

    def rename_selected(event=None) -> None:
        fav_index = current_fav_index()
        if fav_index is None:
            return
        favorite = favorites[fav_index]
        label = simpledialog.askstring("WishingFn", "Alias / display name (use Group/Name to organize):", initialvalue=favorite.label, parent=root)
        if not label:
            return
        favorites[fav_index] = Favorite(kind=favorite.kind, value=favorite.value, label=label.strip())
        save_favorites(favorites)
        refresh(preserve_fav_index=fav_index)

    def delete_selected(event=None) -> None:
        fav_index = current_fav_index()
        if fav_index is None:
            return
        favorite = favorites[fav_index]
        if messagebox.askyesno("WishingFn", f"Delete favorite?\n\n{favorite.label}\n{favorite.value}"):
            del favorites[fav_index]
            save_favorites(favorites)
            refresh()

    def on_press(event) -> None:
        idx = listbox.nearest(event.y)
        if idx < 0 or idx >= len(rows) or rows[idx]["kind"] != "item":
            drag["origin_listbox_idx"] = None
            return
        drag["origin_listbox_idx"] = idx
        drag["active"] = False

    def on_drag(event) -> None:
        if drag["origin_listbox_idx"] is None:
            return
        target_idx = listbox.nearest(event.y)
        if target_idx == drag["origin_listbox_idx"]:
            return
        drag["active"] = True
        listbox.selection_clear(0, END)
        listbox.selection_set(target_idx)
        listbox.activate(target_idx)

    def on_release(event) -> None:
        origin = drag["origin_listbox_idx"]
        was_drag = drag["active"]
        drag["origin_listbox_idx"] = None
        drag["active"] = False
        if origin is None or not was_drag:
            return
        target_idx = listbox.nearest(event.y)
        if target_idx < 0 or target_idx >= len(rows):
            return
        moved_fav_index = rows[origin]["fav_index"]
        target_fav_index = None
        for r in range(target_idx, len(rows)):
            if rows[r]["kind"] == "item":
                target_fav_index = rows[r]["fav_index"]
                break
        if target_fav_index is None:
            target_fav_index = len(favorites)
        if target_idx > origin and rows[target_idx]["kind"] == "item":
            target_fav_index = rows[target_idx]["fav_index"] + 1
        favorite = favorites.pop(moved_fav_index)
        if target_fav_index > moved_fav_index:
            target_fav_index -= 1
        favorites.insert(target_fav_index, favorite)
        save_favorites(favorites)
        refresh(preserve_fav_index=target_fav_index)

    def on_right_release(event) -> None:
        idx = listbox.nearest(event.y)
        if idx < 0 or idx >= len(rows) or rows[idx]["kind"] != "item":
            return
        listbox.selection_clear(0, END)
        listbox.selection_set(idx)
        listbox.activate(idx)
        open_selected_shell()

    buttons = Frame(root)
    buttons.pack(fill=X, padx=10, pady=(0, 10))
    Button(buttons, text="Open", command=open_selected).pack(side=LEFT, padx=(0, 8))
    Button(buttons, text="Open (shell)", command=open_selected_shell).pack(side=LEFT, padx=(0, 8))
    Button(buttons, text="Rename", command=rename_selected).pack(side=LEFT, padx=(0, 8))
    Button(buttons, text="Delete", command=delete_selected).pack(side=LEFT, padx=(0, 8))
    Button(buttons, text="Close", command=root.destroy).pack(side=LEFT)

    listbox.bind("<Double-Button-1>", open_selected)
    listbox.bind("<Return>", open_selected)
    listbox.bind("<F2>", rename_selected)
    listbox.bind("<Delete>", delete_selected)
    listbox.bind("<ButtonPress-1>", on_press, add=True)
    listbox.bind("<B1-Motion>", on_drag)
    listbox.bind("<ButtonRelease-1>", on_release, add=True)
    listbox.bind("<ButtonRelease-3>", on_right_release)
    refresh()
    root.mainloop()
    return 0


def menu(load_favorites, save_favorites, open_value, acquire_menu_lock, Favorite, build_menu_rows) -> int:
    from tkinter import Tk, Canvas, simpledialog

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
    try:
        window.attributes("-alpha", 0.0)
    except Exception:
        pass

    transparent = "#ff00ff"
    try:
        window.configure(bg=transparent)
        window.attributes("-transparentcolor", transparent)
    except Exception:
        transparent = "#10131a"
        window.configure(bg=transparent)

    width = 470
    item_height = 52
    header_row_height = 26
    title_band_height = 42
    footer_height = 34
    outer_padding = 10
    inner_padding = 14
    drag_threshold = 6

    rows: list[dict] = build_menu_rows(favorites)
    layout = {"visible_count": 0, "body_height": 0, "height": 0, "max_visible": 14}

    def recompute_layout() -> None:
        # Body height grows up to max_visible rows, mixing item/header heights
        # in current row order. Window geometry follows the body so the menu
        # always tightly fits its content.
        max_visible = layout["max_visible"]
        visible = min(len(rows), max_visible)
        body = sum(
            (header_row_height if rows[i]["kind"] == "header" else item_height)
            for i in range(visible)
        )
        layout["visible_count"] = visible
        layout["body_height"] = body
        layout["height"] = outer_padding * 2 + title_band_height + body + footer_height + 12

    recompute_layout()
    x = root.winfo_pointerx() + 12
    y = root.winfo_pointery() + 12
    screen_width = root.winfo_screenwidth()
    screen_height = root.winfo_screenheight()
    x = min(x, max(0, screen_width - width - 12))
    y = min(y, max(0, screen_height - layout["height"] - 44))
    window.geometry(f"{width}x{layout['height']}+{x}+{y}")

    def first_item_row() -> int:
        for i, row in enumerate(rows):
            if row["kind"] == "item":
                return i
        return 0

    selected_row = {"index": first_item_row()}
    scroll = {"offset": 0}
    state = {
        "renaming": False,
        "closing": False,
        "drag_origin_row": None,
        "drag_origin_y": 0,
        "drag_active": False,
        "drag_target": None,
    }
    row_bounds: list[tuple[int, int, int, int, int]] = []

    canvas = Canvas(window, width=width, height=layout["height"], bg=transparent, highlightthickness=0, bd=0)
    canvas.pack(fill="both", expand=True)

    def rounded_rect(x1, y1, x2, y2, radius, fill, outline=None, width_px=1):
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

    def clamp_scroll(offset: int) -> int:
        return max(0, min(offset, max(0, len(rows) - layout["visible_count"])))

    def visible_window() -> tuple[int, int]:
        scroll["offset"] = clamp_scroll(scroll["offset"])
        start = scroll["offset"]
        return start, min(start + layout["visible_count"], len(rows))

    def ensure_selected_visible() -> None:
        sel = selected_row["index"]
        if sel < scroll["offset"]:
            scroll["offset"] = sel
        elif sel >= scroll["offset"] + layout["visible_count"]:
            scroll["offset"] = sel - layout["visible_count"] + 1
        scroll["offset"] = clamp_scroll(scroll["offset"])

    def has_overflow() -> bool:
        return len(rows) > layout["visible_count"]

    def row_y_top(row_index: int) -> int | None:
        start, stop = visible_window()
        if row_index < start or row_index >= stop:
            return None
        y_pos = outer_padding + title_band_height
        for i in range(start, row_index):
            y_pos += header_row_height if rows[i]["kind"] == "header" else item_height
        return y_pos

    def redraw() -> None:
        canvas.delete("all")
        row_bounds.clear()
        rounded_rect(8, 8, width - 8, layout["height"] - 8, 20, "#111827", "#344155")
        rounded_rect(10, 10, width - 10, 78, 18, "#202a3a", "#202a3a")
        rounded_rect(10, 72, width - 10, layout["height"] - 10, 18, "#151b26", "#151b26")
        canvas.create_text(inner_padding + 8, 30, text="WishingFn", anchor="w", fill="#f2f6ff", font=("Segoe UI", 11, "bold"))
        item_total = sum(1 for r in rows if r["kind"] == "item")
        canvas.create_text(width - inner_padding - 10, 30, text=f"{item_total} favorites", anchor="e", fill="#95a1b8", font=("Segoe UI", 8, "bold"))

        start, stop = visible_window()
        y_pos = outer_padding + title_band_height
        for row_idx in range(start, stop):
            row = rows[row_idx]
            row_x1 = inner_padding
            row_x2 = width - inner_padding
            if row["kind"] == "header":
                row_y1 = y_pos
                row_y2 = y_pos + header_row_height - 4
                mid = (row_y1 + row_y2) // 2
                canvas.create_text(row_x1 + 6, mid, text=row["group"].upper(), anchor="w", fill="#7f8aa3", font=("Segoe UI", 8, "bold"))
                canvas.create_line(row_x1 + 80, mid, row_x2 - 6, mid, fill="#252d3e")
                row_bounds.append((row_idx, row_x1, row_y1, row_x2, row_y2))
                y_pos += header_row_height
                continue
            row_y1 = y_pos
            row_y2 = y_pos + item_height - 6
            active = row_idx == selected_row["index"]
            dragging = state["drag_active"] and state["drag_origin_row"] == row_idx
            fill = "#3b73ff" if active else "#202838"
            outline = "#7aa2ff" if active else "#273247"
            text_fill = "#ffffff" if active else "#edf1f8"
            sub_fill = "#dce7ff" if active else "#9aa6ba"
            if dragging:
                fill = "#1f2a44"
                outline = "#4d6cba"
                text_fill = "#cfd8ee"
                sub_fill = "#8794ad"
            rounded_rect(row_x1, row_y1, row_x2, row_y2, 13, fill, outline)
            favorite = favorites[row["fav_index"]]
            canvas.create_text(row_x1 + 13, row_y1 + 15, text=row["leaf"], anchor="w", fill=text_fill, font=("Segoe UI", 10, "bold"))
            badge = kind_badge(favorite.kind)
            badge_width = max(42, len(badge) * 8 + 16)
            rounded_rect(row_x2 - badge_width - 10, row_y1 + 10, row_x2 - 10, row_y1 + 30, 9, "#111827" if active else "#151b26", None)
            canvas.create_text(row_x2 - badge_width / 2 - 10, row_y1 + 20, text=badge, anchor="center", fill=sub_fill, font=("Segoe UI", 7, "bold"))
            canvas.create_text(row_x1 + 13, row_y1 + 35, text=trim(favorite.value), anchor="w", fill=sub_fill, font=("Segoe UI", 8))
            row_bounds.append((row_idx, row_x1, row_y1, row_x2, row_y2))
            y_pos += item_height

        if state["drag_active"] and state["drag_target"] is not None:
            indicator_y = drop_indicator_y(state["drag_target"])
            if indicator_y is not None:
                canvas.create_line(inner_padding + 4, indicator_y, width - inner_padding - 4, indicator_y, fill="#7aa2ff", width=2)

        if has_overflow():
            track_x = width - inner_padding + 4
            track_top = outer_padding + title_band_height + 4
            track_bottom = layout["height"] - outer_padding - footer_height - 8
            track_height = max(0, track_bottom - track_top)
            canvas.create_line(track_x, track_top, track_x, track_bottom, fill="#252d3e", width=2)
            if track_height > 0 and len(rows) > 0:
                thumb_h = max(18, int(track_height * layout["visible_count"] / len(rows)))
                max_thumb_top = track_bottom - thumb_h
                offset_max = max(1, len(rows) - layout["visible_count"])
                thumb_top = track_top + int((max_thumb_top - track_top) * scroll["offset"] / offset_max)
                canvas.create_line(track_x, thumb_top, track_x, thumb_top + thumb_h, fill="#5d6b8a", width=2)

        footer_y = layout["height"] - outer_padding - 20
        canvas.create_text(inner_padding + 8, footer_y, text="Enter open   RClick shell   Drag reorder   Del/F2/Esc", anchor="w", fill="#818ca0", font=("Segoe UI", 8))

    def drop_indicator_y(target_row: int) -> int | None:
        start, stop = visible_window()
        y_pos = outer_padding + title_band_height
        for row_idx in range(start, stop):
            if row_idx == target_row:
                return y_pos - 2
            y_pos += header_row_height if rows[row_idx]["kind"] == "header" else item_height
        if target_row == stop:
            return y_pos - 2
        return None

    def row_at(event_x: int, event_y: int) -> int | None:
        for index, x1, y1, x2, y2 in row_bounds:
            if x1 <= event_x <= x2 and y1 <= event_y <= y2:
                return index
        return None

    def nearest_drop_row(event_y: int) -> int:
        start, stop = visible_window()
        y_pos = outer_padding + title_band_height
        for row_idx in range(start, stop):
            row_h = header_row_height if rows[row_idx]["kind"] == "header" else item_height
            mid = y_pos + row_h // 2
            if event_y < mid:
                return row_idx
            y_pos += row_h
        return stop

    def select_item(row_index: int) -> None:
        row_index = max(0, min(row_index, len(rows) - 1))
        if rows[row_index]["kind"] != "item":
            return
        if row_index == selected_row["index"]:
            return
        selected_row["index"] = row_index
        ensure_selected_visible()
        redraw()

    def move_selection(delta: int) -> None:
        i = selected_row["index"] + delta
        while 0 <= i < len(rows) and rows[i]["kind"] != "item":
            i += delta
        if 0 <= i < len(rows):
            select_item(i)

    def scroll_by(rows_delta: int) -> None:
        new_offset = clamp_scroll(scroll["offset"] + rows_delta)
        if new_offset == scroll["offset"]:
            return
        scroll["offset"] = new_offset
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
        if state["closing"]:
            return
        if state["renaming"]:
            return
        state["closing"] = True
        # Fade-out felt nice but each frame keeps mainloop alive ~120 ms,
        # long enough that fast caps+x re-presses arrive while the queue is
        # still being drained and get treated as residue. Snap-close instead.
        try:
            window.destroy()
        except Exception:
            pass
        if done:
            done()

    def open_fav_index(fav_index: int, shell: bool = False) -> None:
        favorite = favorites[fav_index]
        close_menu(lambda: open_value(favorite.value, favorite.kind, shell=shell))

    def open_selected(event=None) -> None:
        row = rows[selected_row["index"]]
        if row["kind"] == "item":
            open_fav_index(row["fav_index"])

    def rebuild_rows(preserve_fav_index: int | None = None) -> None:
        nonlocal rows
        rows = build_menu_rows(favorites)
        recompute_layout()
        try:
            canvas.config(height=layout["height"])
            current_geom = window.geometry()
            # geometry returns "WxH+X+Y"; only width/height vary on rebuild.
            plus = current_geom.find("+")
            position_suffix = current_geom[plus:] if plus != -1 else ""
            window.geometry(f"{width}x{layout['height']}{position_suffix}")
        except Exception:
            pass
        if preserve_fav_index is not None:
            for i, row in enumerate(rows):
                if row["kind"] == "item" and row["fav_index"] == preserve_fav_index:
                    selected_row["index"] = i
                    ensure_selected_visible()
                    return
        if not (0 <= selected_row["index"] < len(rows) and rows[selected_row["index"]]["kind"] == "item"):
            selected_row["index"] = first_item_row()
        ensure_selected_visible()

    def delete_selected(event=None) -> None:
        row = rows[selected_row["index"]]
        if row["kind"] != "item":
            return
        del favorites[row["fav_index"]]
        save_favorites(favorites)
        if not favorites:
            close_menu()
            return
        rebuild_rows()
        redraw()

    def rename_selected(event=None) -> None:
        row = rows[selected_row["index"]]
        if row["kind"] != "item":
            return
        fav_index = row["fav_index"]
        favorite = favorites[fav_index]
        state["renaming"] = True
        window.attributes("-topmost", False)
        label = simpledialog.askstring("WishingFn", "Alias / display name (use Group/Name to organize):", initialvalue=favorite.label, parent=window)
        state["renaming"] = False
        window.attributes("-topmost", True)
        if not window.winfo_exists():
            return
        if not label:
            window.focus_force()
            return
        favorites[fav_index] = Favorite(kind=favorite.kind, value=favorite.value, label=label.strip())
        save_favorites(favorites)
        rebuild_rows(preserve_fav_index=fav_index)
        redraw()
        window.focus_force()

    def pointer_inside_window() -> bool:
        pointer_x = window.winfo_pointerx()
        pointer_y = window.winfo_pointery()
        left = window.winfo_rootx()
        top = window.winfo_rooty()
        right = left + window.winfo_width()
        bottom = top + window.winfo_height()
        return left <= pointer_x <= right and top <= pointer_y <= bottom

    def watch_outside_click(previous_down: bool = False) -> None:
        if state["closing"]:
            return
        is_down = False
        clicked_since_last_poll = False
        if platform.system() == "Windows":
            try:
                import ctypes

                user32 = ctypes.windll.user32
                left_state = user32.GetAsyncKeyState(0x01)
                right_state = user32.GetAsyncKeyState(0x02)
                is_down = bool((left_state | right_state) & 0x8000)
                clicked_since_last_poll = bool((left_state | right_state) & 0x0001)
            except Exception:
                is_down = False
        active = not (state["renaming"] or state["drag_origin_row"] is not None)
        rising_edge = is_down and not previous_down
        if active and (rising_edge or clicked_since_last_poll) and not pointer_inside_window():
            close_menu()
            return
        window.after(25, lambda: watch_outside_click(is_down))

    def on_motion(event) -> None:
        if state["drag_active"]:
            return
        index = row_at(event.x, event.y)
        if index is not None and rows[index]["kind"] == "item":
            select_item(index)

    def on_left_press(event) -> None:
        index = row_at(event.x, event.y)
        if index is None or rows[index]["kind"] != "item":
            return
        state["drag_origin_row"] = index
        state["drag_origin_y"] = event.y
        state["drag_active"] = False
        state["drag_target"] = None

    def on_left_motion(event) -> None:
        if state["drag_origin_row"] is None:
            return
        if not state["drag_active"]:
            if abs(event.y - state["drag_origin_y"]) < drag_threshold:
                return
            state["drag_active"] = True
        state["drag_target"] = nearest_drop_row(event.y)
        redraw()

    def on_left_release(event) -> None:
        origin = state["drag_origin_row"]
        target = state["drag_target"]
        was_drag = state["drag_active"]
        state["drag_origin_row"] = None
        state["drag_active"] = False
        state["drag_target"] = None
        if origin is None:
            index = row_at(event.x, event.y)
            if index is None:
                close_menu()
            return
        if not was_drag:
            row = rows[origin]
            if row["kind"] == "item":
                open_fav_index(row["fav_index"])
            return
        if target is None:
            redraw()
            return
        moved_fav_index = rows[origin]["fav_index"]
        target_fav_index = target_fav_position(target)
        if target_fav_index is None:
            redraw()
            return
        favorite = favorites.pop(moved_fav_index)
        if target_fav_index > moved_fav_index:
            target_fav_index -= 1
        favorites.insert(target_fav_index, favorite)
        save_favorites(favorites)
        rebuild_rows(preserve_fav_index=target_fav_index)
        redraw()

    def target_fav_position(target_row: int) -> int | None:
        # Map a row-level insertion index to a favorites-list insertion index.
        # Insertion before rows[target_row] means: "right before that row's fav_index"
        # for an item row, or "right before the next item after a header row".
        for r in range(target_row, len(rows)):
            if rows[r]["kind"] == "item":
                return rows[r]["fav_index"]
        return len(favorites)

    def on_right_release(event) -> None:
        index = row_at(event.x, event.y)
        if index is None or rows[index]["kind"] != "item":
            return
        open_fav_index(rows[index]["fav_index"], shell=True)

    canvas.bind("<Motion>", on_motion)
    canvas.bind("<ButtonPress-1>", on_left_press)
    canvas.bind("<B1-Motion>", on_left_motion)
    canvas.bind("<ButtonRelease-1>", on_left_release)
    canvas.bind("<ButtonRelease-3>", on_right_release)
    window.bind("<Escape>", lambda _event: close_menu())
    window.bind("<Return>", open_selected)
    window.bind("<Delete>", delete_selected)
    window.bind("<F2>", rename_selected)
    window.bind("<Down>", lambda _event: move_selection(1))
    window.bind("<Up>", lambda _event: move_selection(-1))
    def on_wheel(event) -> None:
        # Windows/macOS: event.delta is a multiple of 120 per notch.
        # Linux X11 uses Button-4/5 instead, bound separately below.
        step = 1 if event.delta < 0 else -1
        scroll_by(step * 3)

    canvas.bind("<MouseWheel>", on_wheel)
    canvas.bind("<Button-4>", lambda _event: scroll_by(-3))
    canvas.bind("<Button-5>", lambda _event: scroll_by(3))
    window.bind("<Prior>", lambda _event: scroll_by(-layout["visible_count"]))
    window.bind("<Next>", lambda _event: scroll_by(layout["visible_count"]))
    window.bind("<Home>", lambda _event: (scroll_by(-len(rows)), select_item(first_item_row())))
    window.bind("<End>", lambda _event: (scroll_by(len(rows)),))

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
