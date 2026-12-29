#!/usr/bin/env python3
"""Font Changer. Keep engine.py in the same folder."""
import contextlib
import io
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import engine as cs2_font


BG, PANEL, TEXT, MUTED, ACCENT = "#161b22", "#232b36", "#eef1f5", "#98a5b5", "#f0a830"


def button(parent, text, command, primary=False):
    colour, ink = (ACCENT, BG) if primary else (PANEL, TEXT)
    return tk.Button(parent, text=text, command=command, bg=colour, fg=ink,
                     activebackground="#ffc35c" if primary else "#334050",
                     activeforeground=ink, relief="flat", bd=0, padx=16, pady=7,
                     cursor="hand2", highlightthickness=2,
                     highlightbackground=BG, highlightcolor=TEXT)


def label(parent, text="", size=10, colour=TEXT, weight="normal"):
    return tk.Label(parent, text=text, bg=BG, fg=colour, justify="left",
                    font=("TkDefaultFont", size, weight), wraplength=460)


class App(tk.Frame):
    def __init__(self, root):
        super().__init__(root, bg=BG, padx=24, pady=20)
        self.grid(sticky="nsew")
        root.title("Font Changer")
        root.configure(bg=BG)
        root.resizable(False, False)
        self.columnconfigure(0, weight=1)

        self.font = tk.StringVar()
        self.folder = tk.StringVar()
        self.scale = tk.DoubleVar(value=1.0)

        label(self, "Font Changer", 18, weight="bold").grid(
            row=0, column=0, sticky="w")
        self.picker(1, "Font file (.ttf or .otf)", self.font, self.pick_font)
        self.picker(3, "CS2 folder", self.folder, self.pick_folder)

        self.size_label = label(self, size=11, weight="bold")
        self.size_label.grid(row=5, column=0, sticky="w", pady=(18, 6))
        button(self, "Reset to 1.00", lambda: self.set_scale(1.0)).grid(
            row=5, column=1, sticky="e", pady=(12, 0))

        self.preview = tk.Canvas(self, width=460, height=90, bg=PANEL,
                                 highlightthickness=0)
        self.preview.grid(row=6, column=0, columnspan=2, sticky="ew")
        tk.Scale(self, from_=0.8, to=1.3, resolution=0.05, orient="horizontal",
                 variable=self.scale, showvalue=False, tickinterval=0.1,
                 bg=BG, fg=MUTED, troughcolor=PANEL, activebackground=ACCENT,
                 highlightthickness=1, highlightbackground=BG,
                 highlightcolor=ACCENT, bd=0, sliderrelief="flat",
                 command=lambda _: self.set_scale(self.scale.get())
                 ).grid(row=7, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        label(self, "The preview shows size only, not your font. 0.90 to 1.10 "
                    "is a safe range; 1.15 and up may cut off text.",
              colour=MUTED).grid(row=8, column=0, columnspan=2, sticky="w")

        buttons = tk.Frame(self, bg=BG)
        buttons.grid(row=9, column=0, columnspan=2, sticky="e", pady=(18, 8))
        button(buttons, "Restore default font", self.restore).pack(
            side="left", padx=8)
        button(buttons, "Install font", self.install, primary=True).pack(side="left")

        self.status = label(self, colour=ACCENT)
        self.status.grid(row=10, column=0, columnspan=2, sticky="w")

        self.set_scale(1.0)
        try:
            self.folder.set(str(cs2_font.find_cs2(None)))
        except (cs2_font.Fail, OSError) as exc:
            self.status["text"] = str(exc).replace("Pass --cs2-path", "Browse to")

    def picker(self, row, title, variable, command):
        label(self, title, colour=MUTED).grid(
            row=row, column=0, sticky="w", pady=(14, 4))
        tk.Entry(self, textvariable=variable, width=44, bg=PANEL, fg=TEXT,
                 insertbackground=TEXT, relief="flat", highlightthickness=1,
                 highlightbackground=PANEL, highlightcolor=ACCENT
                 ).grid(row=row + 1, column=0, sticky="ew", ipady=7)
        button(self, "Browse", command).grid(
            row=row + 1, column=1, sticky="ew", padx=(8, 0))

    def pick_font(self):
        path = filedialog.askopenfilename(
            filetypes=[("Fonts", "*.ttf *.otf *.TTF *.OTF")])
        if path:
            self.font.set(path)

    def pick_folder(self):
        path = filedialog.askdirectory(
            title="Select Counter-Strike Global Offensive", initialdir=Path.home())
        if path:
            self.folder.set(path)

    def set_scale(self, value):
        value = round(value, 2)
        self.scale.set(value)
        note = " (default)" if value == 1 else f" ({value - 1:+.0%})"
        self.size_label["text"] = f"Font size: {value:.2f}{note}"
        self.preview.delete("all")
        for x, text, colour in ((24, "+ 100", TEXT), (436, "30 / 90", ACCENT)):
            self.preview.create_text(
                x, 45, text=text, fill=colour, anchor="w" if x < 230 else "e",
                font=("TkDefaultFont", -round(34 * value), "bold"))

    def run(self, action):
        output = io.StringIO()
        try:
            cs2 = cs2_font.find_cs2(self.folder.get().strip() or None)
            if cs2_font.cs2_running():
                raise cs2_font.Fail("Close CS2 first.")
            with contextlib.redirect_stdout(output):
                action(cs2)
        except (cs2_font.Fail, OSError) as exc:
            self.status["text"] = ""
            messagebox.showerror("Font Changer", str(exc))
        else:
            self.status["text"] = output.getvalue() + "Start CS2 to see the change."

    def install(self):
        font = self.font.get().strip()
        if not font:
            messagebox.showerror("Font Changer", "Choose a font file first.")
            return
        self.run(lambda cs2: cs2_font.install(cs2, font, round(self.scale.get(), 2)))

    def restore(self):
        if messagebox.askyesno("Font Changer", "Restore the default CS2 font?"):
            self.run(cs2_font.restore)


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
