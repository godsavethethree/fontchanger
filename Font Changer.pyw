#!/usr/bin/env python3
"""Font Changer. Keep engine.py in the same folder."""
import contextlib
import ctypes
import ctypes.util
import io
import math
import shutil
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import engine

BG = "#221012"
SURFACE = "#31181a"
RAISED = "#462224"
TEXT = "#f7ede2"
MUTED = "#c3a59b"
ACCENT = "#e0ac65"
GREEN = "#b3c48b"
RED = "#ff9880"
SELECTED = "#64292b"
FAINT = "#94696a"
W, PAD = 520, 24
SAMPLE = "Rush B  100  30/90"

LIBRARY = engine.BACKUP_ROOT / "library"
APP_DIR = Path(sys.executable if getattr(sys, "frozen", False)
               else __file__).resolve().parent
FONT_DIR = APP_DIR / "fonts"
loaded = {}  # path -> family name usable by Tk, or None


# ---------- fonts ----------

def preview_family(path):
    """Make a font file usable in this window without installing it."""
    if path not in loaded:
        family = None
        try:
            if engine.WINDOWS:
                if ctypes.windll.gdi32.AddFontResourceExW(str(path), 0x10, 0):
                    family = engine.name_table_family(path, preferred=1)
            else:
                fc = ctypes.CDLL(ctypes.util.find_library("fontconfig")
                                 or "libfontconfig.so.1")
                if fc.FcConfigAppFontAddFile(None, bytes(path)):
                    family = engine.font_family(path)
        except (engine.Fail, OSError, AttributeError):
            pass
        loaded[path] = family
    return loaded[path]


def release(path):
    """Windows locks a loaded font file, so let go before changing it."""
    if loaded.pop(path, None) and engine.WINDOWS:
        ctypes.windll.gdi32.RemoveFontResourceExW(str(path), 0x10, 0)


def fonts_in(folder):
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir()
                   if p.is_file() and p.suffix.lower() in (".ttf", ".otf")),
                  key=lambda p: p.name.lower())


def save_font(path):
    path = Path(path)
    engine.font_family(path)  # rejects unreadable files
    LIBRARY.mkdir(parents=True, exist_ok=True)
    target = LIBRARY / path.name
    if path.resolve() != target.resolve():
        release(target)
        shutil.copy2(path, target)
    return target


# ---------- widgets ----------

def ui(size=14, weight="normal"):
    return ("Segoe UI" if engine.WINDOWS else "TkDefaultFont", -size, weight)


def rounded(canvas, x1, y1, x2, y2, r=8, **options):
    points = (x1+r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y2-r, x2, y2, x2-r, y2,
              x1+r, y2, x1, y2, x1, y2-r, x1, y1+r, x1, y1)
    return canvas.create_polygon(points, smooth=True, **options)


def canvas(parent, width, height):
    return tk.Canvas(parent, width=width, height=height, bg=parent["bg"],
                     highlightthickness=0)


def text(parent, value="", colour=TEXT, size=14, weight="normal"):
    return tk.Label(parent, text=value, bg=parent["bg"], fg=colour,
                    font=ui(size, weight), anchor="w", justify="left",
                    wraplength=W, bd=0, padx=0)


def button(parent, label, command, width, fill=RAISED, ink=TEXT):
    c = canvas(parent, width, 38)
    c.configure(cursor="hand2", takefocus=1)

    def draw(hover=False):
        c.delete("all")
        rounded(c, 1, 1, width - 1, 37, fill=fill,
                outline=TEXT if hover else fill)
        c.create_text(width / 2, 19, text=label, fill=ink, font=ui(14, "bold"))

    for event in ("<Enter>", "<FocusIn>"):
        c.bind(event, lambda _: draw(True))
    for event in ("<Leave>", "<FocusOut>"):
        c.bind(event, lambda _: draw())
    for event in ("<ButtonRelease-1>", "<Return>", "<space>"):
        c.bind(event, lambda _: command())
    draw()
    return c


class FontList(tk.Canvas):
    """Rows showing each font's name and a sample, with a slim scrollbar."""
    ROW = 74

    def __init__(self, parent, height, on_pick, empty):
        super().__init__(parent, width=W, height=height, bg=parent["bg"],
                         highlightthickness=0, takefocus=1)
        self.height, self.on_pick, self.empty = height, on_pick, empty
        self.paths, self.marks, self.index, self.top = [], set(), None, 0
        self.bind("<Button-1>", self.press)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<MouseWheel>", lambda e: self.scroll(-40 if e.delta > 0 else 40))
        self.bind("<Button-4>", lambda _: self.scroll(-40))
        self.bind("<Button-5>", lambda _: self.scroll(40))
        self.bind("<Up>", lambda _: self.step(-1))
        self.bind("<Down>", lambda _: self.step(1))
        self.dragging = False

    def show(self, paths, selected=None, marks=()):
        self.paths, self.marks = list(paths), set(marks)
        self.index = self.paths.index(selected) if selected in self.paths else None
        self.scroll(0)

    def selected(self):
        return None if self.index is None else self.paths[self.index]

    def limit(self):
        return max(0, len(self.paths) * self.ROW - self.height)

    def scroll(self, amount):
        self.top = min(max(self.top + amount, 0), self.limit())
        self.draw()

    def draw(self):
        self.delete("all")
        rounded(self, 0, 0, W, self.height, r=8, fill=SURFACE)
        if not self.paths:
            self.create_text(W / 2, self.height / 2, text=self.empty, fill=MUTED,
                             font=ui(), width=W - 60, justify="center")
        for i, path in enumerate(self.paths):
            y = i * self.ROW - self.top
            if y + self.ROW < 0 or y > self.height:
                continue
            chosen = i == self.index
            # one card per font, with a gap between neighbours
            rounded(self, 8, y + 6, W - 18, y + self.ROW - 2, r=10,
                    fill=SELECTED if chosen else RAISED,
                    outline=ACCENT if chosen else RAISED, width=2)
            rounded(self, 16, y + 13, 68, y + self.ROW - 9, r=8,
                    fill=ACCENT if chosen else BG)
            family = preview_family(path)
            middle = y + self.ROW / 2 + 2
            self.create_text(42, middle, text="Ag" if family else "?",
                             fill=TEXT, font=(family, -26) if family else ui(22))
            added = path.name in self.marks
            name = path.stem if len(path.stem) <= 44 else path.stem[:43] + "\u2026"
            self.create_text(82, y + 24, text=name, anchor="w", fill=TEXT,
                             font=ui(13, "bold"))
            self.create_text(82, y + 49, anchor="w",
                             fill=TEXT if chosen else MUTED,
                             text=SAMPLE if family else "Preview unavailable",
                             font=(family, -18) if family else ui(13))
            if added:
                self.create_text(W - 30, y + 24, text="\u2713 Added",
                                 anchor="e", fill=GREEN, font=ui(12, "bold"))
        self.mask_corners()
        if self.limit():
            total = len(self.paths) * self.ROW
            size = max(30, self.height * self.height / total)
            y = (self.height - size) * self.top / self.limit()
            # Tk's round line caps come out lopsided, so build the pill from
            # rectangles: each end row is inset equally on both sides.
            left, top, bottom = W - 12, round(y + 5), round(y + size - 5)
            rows = [(top + 2, bottom - 2, 0)]
            for i, inset in enumerate((2, 1)):
                rows += [(top + i, top + i + 1, inset),
                         (bottom - i - 1, bottom - i, inset)]
            for y1, y2, inset in rows:
                self.create_rectangle(left + inset, y1, left + 6 - inset, y2,
                                      fill=FAINT, width=0)

    def mask_corners(self, r=8):
        """Paint over the corners so scrolling cards stay inside the curve."""
        angles = [math.radians(a) for a in range(0, 91, 10)]
        for x, dx in ((0, 1), (W, -1)):
            for y, dy in ((0, 1), (self.height, -1)):
                points = [x, y]
                for a in angles:
                    points += [x + dx * r * (1 - math.sin(a)),
                               y + dy * r * (1 - math.cos(a))]
                self.create_polygon(points, fill=self["bg"], outline=self["bg"])

    def press(self, event):
        self.focus_set()
        self.dragging = event.x > W - 16
        if self.dragging:
            return self.drag(event)
        index = int((event.y + self.top) // self.ROW)
        if 0 <= index < len(self.paths):
            self.pick(index)

    def drag(self, event):
        if self.dragging:
            self.top = self.limit() * event.y / self.height
            self.scroll(0)

    def step(self, direction):
        if self.paths:
            index = 0 if self.index is None else self.index + direction
            index = min(max(index, 0), len(self.paths) - 1)
            self.top = min(max(self.top, (index + 1) * self.ROW - self.height),
                           index * self.ROW)
            self.index = index
            self.scroll(0)
            self.on_pick(self.paths[index], keyboard=True)

    def pick(self, index):
        self.index = index
        self.draw()
        self.on_pick(self.paths[index], keyboard=False)


# ---------- windows ----------

class App(tk.Frame):
    def __init__(self, root):
        super().__init__(root, bg=BG, padx=PAD, pady=PAD)
        self.pack()
        root.title("Font Changer")
        root.configure(bg=BG)
        root.resizable(False, False)
        self.scale, self.adder = 1.0, None
        self.folder = tk.StringVar()

        text(self, "Font Changer", size=24, weight="bold").pack(fill="x")
        text(self, "Choose a font for Counter-Strike 2", MUTED).pack(fill="x")

        self.heading("Your fonts")
        self.list = FontList(self, 228, lambda *a, **k: self.draw_preview(),
                             "No fonts yet. Click \u201cAdd fonts\u201d to start.")
        self.list.pack()
        row = self.row()
        button(row, "+ Add fonts", self.open_adder, 140).pack(side="left")
        button(row, "Remove", self.remove, 100, BG, RED).pack(side="right")

        self.size_label = self.heading("Size")
        self.preview = canvas(self, W, 76)
        self.preview.pack()
        row = self.row()
        self.slider = canvas(row, W - 112, 38)
        self.slider.configure(takefocus=1, cursor="hand2")
        self.slider.pack(side="left")
        for event in ("<Button-1>", "<B1-Motion>"):
            self.slider.bind(event, self.slide)
        self.slider.bind("<Left>", lambda _: self.set_scale(self.scale - 0.05))
        self.slider.bind("<Right>", lambda _: self.set_scale(self.scale + 0.05))
        button(row, "Reset", lambda: self.set_scale(1.0), 100).pack(side="right")

        self.heading("CS2 folder")
        row = tk.Frame(self, bg=BG)
        row.pack(fill="x")
        field = canvas(row, W - 112, 38)
        field.pack(side="left")
        rounded(field, 1, 1, W - 113, 37, fill=SURFACE)
        entry = tk.Entry(field, textvariable=self.folder, bg=SURFACE, fg=TEXT,
                         insertbackground=TEXT, relief="flat", bd=0,
                         highlightthickness=0, font=ui(13))
        field.create_window(12, 19, window=entry, anchor="w", width=W - 136)
        button(row, "Browse", self.pick_folder, 100).pack(side="right")

        tk.Frame(self, bg=RAISED, height=1).pack(fill="x", pady=(24, 16))
        row = tk.Frame(self, bg=BG)
        row.pack(fill="x")
        button(row, "Restore default", self.restore, 160, BG, MUTED).pack(side="left")
        button(row, "Install font", self.install, 180, ACCENT, BG).pack(side="right")
        self.status = text(self, colour=GREEN, size=13)
        self.status.pack(fill="x", pady=(12, 0))
        tk.Label(self, text="godsavethethree", bg=BG, fg=FAINT,
                 font=ui(11), bd=0).pack(pady=(8, 0))

        self.refresh()
        self.set_scale(1.0)
        try:
            self.folder.set(str(engine.find_cs2(None)))
        except (engine.Fail, OSError):
            self.status.configure(fg=RED,
                                  text="CS2 wasn't found. Click Browse to choose it.")

    def heading(self, value):
        label = text(self, value, size=14, weight="bold")
        label.pack(fill="x", pady=(20, 8))
        return label

    def row(self):
        frame = tk.Frame(self, bg=BG)
        frame.pack(fill="x", pady=(8, 0))
        return frame

    def refresh(self, selected=None):
        self.list.show(fonts_in(LIBRARY), selected or self.list.selected())

    def slide(self, event):
        self.slider.focus_set()
        width = W - 112
        self.set_scale(0.8 + 0.5 * (event.x - 10) / (width - 20))

    def set_scale(self, value):
        self.scale = round(min(max(value, 0.8), 1.3) * 20) / 20
        note = "default" if self.scale == 1 else f"{self.scale - 1:+.0%}"
        self.size_label["text"] = f"Size  {self.scale:.2f}  ({note})"
        s, width = self.slider, W - 112
        x = 10 + (width - 20) * (self.scale - 0.8) / 0.5
        default = 10 + (width - 20) * 0.4
        s.delete("all")
        rounded(s, 4, 16, width - 4, 22, r=3, fill=RAISED)
        rounded(s, 4, 16, x, 22, r=3, fill=ACCENT)
        s.create_line(default, 7, default, 31, fill=MUTED, width=2)
        s.create_oval(x - 9, 10, x + 9, 28, fill=TEXT, outline=ACCENT, width=3)
        self.draw_preview()

    def draw_preview(self):
        self.preview.delete("all")
        rounded(self.preview, 0, 0, W, 76, r=8, fill=SURFACE)
        path = self.list.selected()
        family = preview_family(path) if path else None
        size = -round(28 * self.scale)
        self.preview.create_text(
            W / 2, 38, text=SAMPLE if path else "Select a font to preview it",
            fill=TEXT if path else MUTED,
            font=(family, size) if family else ui(-size if path else 14))

    def pick_folder(self):
        path = filedialog.askdirectory(title="Select Counter-Strike Global Offensive")
        if path:
            self.folder.set(path)

    def remove(self):
        path = self.list.selected()
        if path and messagebox.askyesno(
                "Font Changer", f"Remove {path.name} from your list?\n"
                "This doesn't change the font CS2 is using."):
            release(path)
            try:
                path.unlink()
            except OSError as exc:
                messagebox.showerror("Font Changer", str(exc))
            self.list.index = None
            self.refresh()
            self.draw_preview()

    def open_adder(self):
        if self.adder and self.adder.winfo_exists():
            return self.adder.lift()
        try:
            FONT_DIR.mkdir(exist_ok=True)
        except OSError:
            pass
        self.adder = window = tk.Toplevel(self, bg=BG, padx=PAD, pady=PAD)
        window.title("Add fonts")
        window.transient(self.winfo_toplevel())
        window.resizable(False, False)
        text(window, "Add fonts", size=20, weight="bold").pack(fill="x")
        text(window, "Click a font from your \u201cfonts\u201d folder.",
             MUTED).pack(fill="x", pady=(0, 16))

        def add(path):
            try:
                target = save_font(path)
            except (engine.Fail, OSError) as exc:
                messagebox.showerror("Font Changer", str(exc), parent=window)
                return
            self.refresh(target)
            self.draw_preview()
            update()

        def update():
            box.show(fonts_in(FONT_DIR),
                     marks={p.name for p in fonts_in(LIBRARY)})

        def browse():
            for path in filedialog.askopenfilenames(
                    parent=window,
                    filetypes=[("Fonts", "*.ttf *.otf *.TTF *.OTF")]):
                add(path)

        def picked(path, keyboard):
            if not keyboard:
                add(path)

        box = FontList(window, 302, picked,
                       f"Put .ttf or .otf files in:\n{FONT_DIR}")
        box.pack()
        box.bind("<Return>", lambda _: box.selected() and add(box.selected()))
        row = tk.Frame(window, bg=BG)
        row.pack(fill="x", pady=(16, 0))
        button(row, "Browse other fonts", browse, 180).pack(side="left")
        button(row, "Done", window.destroy, 120, ACCENT, BG).pack(side="right")
        update()

    def run(self, action):
        output = io.StringIO()
        try:
            cs2 = engine.find_cs2(self.folder.get().strip() or None)
            if engine.cs2_running():
                raise engine.Fail("Close CS2 first.")
            with contextlib.redirect_stdout(output):
                action(cs2)
        except (engine.Fail, OSError) as exc:
            self.status["text"] = ""
            messagebox.showerror("Font Changer", str(exc))
        else:
            self.status.configure(fg=GREEN,
                                  text="\u2713 Done. Start CS2 to see the change.")

    def install(self):
        font = self.list.selected()
        if not font:
            return messagebox.showerror("Font Changer", "Select a font first.")
        self.run(lambda cs2: engine.install(cs2, font, self.scale))

    def restore(self):
        if messagebox.askyesno("Font Changer", "Restore the default CS2 font?"):
            self.run(engine.restore)


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
