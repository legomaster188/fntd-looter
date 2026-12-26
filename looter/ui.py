"""The window's controls: flat and dark, in the system's own font. Drawn here, so they are smooth at any screen scaling."""
import re
import sys
import tkinter as tk
import tkinter.font as tkfont

import cv2
import numpy as np

MAC = sys.platform == "darwin"
BG, HOVER, RAISED, LINE = "#1B1D20", "#282B30", "#3A3F45", "#2E3237"
TEXT, DIM = "#ECEDEE", "#9BA1A6"
BLUE, RED, AMBER = "#1677E6", "#DC3D43", "#FFB224"
TINT, TINT_TEXT = "#1C3A5E", "#8AC2FF"                   # something picked out of a row
HAND = "pointinghand" if MAC else "hand2"

S = 1.0                                                  # screen scaling, set by start()
FACES = {False: ("Segoe UI", "normal"), True: ("Segoe UI Semibold", "normal")}


def px(n):
    return max(1, round(n * S))


def font(size, bold=False):
    face, weight = FACES[bold]
    return face, -px(size), weight


def start(window):
    """Fits the sizes and the font to this computer."""
    global S
    if MAC:
        S, system = 1.0, tkfont.nametofont("TkDefaultFont").actual("family")
        FACES.update({False: (system, "normal"), True: (system, "bold")})
        return
    S, faces = window.winfo_fpixels("1i") / 96, set(tkfont.families())
    if "Segoe UI Variable Text Semibold" in faces:       # Windows 11
        FACES.update({False: ("Segoe UI Variable Text", "normal"), True: ("Segoe UI Variable Text Semibold", "normal")})


def dress(window):
    """A title bar in the window's colour. The window has none until it is shown, and a Mac has its own."""
    if MAC:
        return
    import ctypes
    hwnd = ctypes.c_void_p(int(window.wm_frame(), 16))
    b, g, r = (int(v) for v in bgr(BG))
    for what, value in ((20, 1), (35, b << 16 | g << 8 | r)):         # light buttons, and a bar in the window's colour
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, what, ctypes.byref(ctypes.c_int(value)), 4)


# ---------------------------------------------------------------- pictures

def bgr(colour):
    return np.array([int(colour[i:i + 2], 16) for i in (5, 3, 1)], np.float32)


def photo(img):
    """A BGR picture for Tk."""
    h, w = img.shape[:2]
    return tk.PhotoImage(data=b"P6 %d %d 255\n" % (w, h) + img[:, :, ::-1].tobytes())


def rounded(img, r, ground):
    """That picture with round corners on `ground`. It is the same one: its corners are changed."""
    r = min(r, img.shape[0] // 2, img.shape[1] // 2)
    if r > 0:
        keep, ground = cover(2 * r, 2 * r, r), bgr(ground)
        for rows, columns in ((slice(None, r), slice(None, r)), (slice(None, r), slice(-r, None)),
                              (slice(-r, None), slice(None, r)), (slice(-r, None), slice(-r, None))):
            img[rows, columns] = img[rows, columns] * keep[rows, columns] + ground * (1 - keep[rows, columns])
    return img


def cover(w, h, r, inset=0.0):
    """How much of each pixel a rectangle with round corners covers, 0 to 1."""
    x, y = np.abs(np.arange(w) + 0.5 - w / 2), np.abs(np.arange(h) + 0.5 - h / 2)[:, None]
    r = max(0.0, r - inset)
    qx, qy = x - (w / 2 - inset - r), y - (h / 2 - inset - r)
    far = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
    return np.clip(0.5 - far, 0, 1).astype(np.float32)[:, :, None]


def shape(w, h, r, fill, ground, ring=None):
    """A filled rectangle with round corners on `ground`. ring: the colour of a line round it."""
    out = np.empty((h, w, 3), np.float32)
    out[:] = bgr(ground)
    layers = [(0, fill)] if ring is None else [(0, ring), (px(2), ground), (px(3), fill)]
    for inset, colour in layers:
        m = cover(w, h, r, inset)
        out = out * (1 - m) + bgr(colour) * m
    return out.astype(np.uint8)


def switch(w, h, on, ground, bright=False):
    """A switch, on from 0 to 1 (between the two while it slides)."""
    fill = bgr(RAISED) * (1 - on) + bgr(BLUE) * on
    out = np.empty((h, w, 3), np.float32)
    out[:] = bgr(ground)
    m = cover(w, h, h / 2)
    out = out * (1 - m) + fill * (1.12 if bright else 1) * m
    knob = h - 2 * px(3)
    x = px(3) + (w - 2 * px(3) - knob) * on
    whole, part = int(x), x - int(x)
    m = np.zeros((h, w + 1, 1), np.float32)
    m[px(3):px(3) + knob, whole:whole + knob] += cover(knob, knob, knob / 2) * (1 - part)
    m[px(3):px(3) + knob, whole + 1:whole + 1 + knob] += cover(knob, knob, knob / 2) * part
    return np.clip(out * (1 - m[:, :w]) + 255 * m[:, :w], 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- controls

def fit(canvas, item, text, room):
    """Puts the text into the item, cut with an ellipsis if it is wider than `room`."""
    canvas.itemconfigure(item, text=text)
    while text and canvas.bbox(item)[2] - canvas.bbox(item)[0] > room:
        text = text[:-1].rstrip(" ,")
        canvas.itemconfigure(item, text=text + "…")


class Control(tk.Canvas):
    """Something to press. The cursor on it, or Tab, shows its note."""

    def __init__(self, parent, w, h, command, note="", tell=None):
        super().__init__(parent, width=px(w), height=px(h), bg=parent["bg"], highlightthickness=0, takefocus=1, cursor=HAND)
        self.command, self.note, self._tell = command, note, tell
        self.over = self.down = self.focused = False
        self.art = self._root().__dict__.setdefault("control_art", {})
        for event, change in (("<Enter>", {"over": True}), ("<Leave>", {"over": False, "down": False}),
                              ("<ButtonPress-1>", {"down": True}), ("<FocusIn>", {"focused": True}),
                              ("<FocusOut>", {"focused": False})):
            self.bind(event, lambda e, change=change: self._felt(**change))
        self.bind("<ButtonRelease-1>", self._released)
        self.bind("<space>", lambda e: self.press())
        self.bind("<Return>", lambda e: self.press())

    def press(self):
        self.command()

    def set(self, **changes):
        """Draws again only if something changed."""
        if any(getattr(self, k) != v for k, v in changes.items()):
            self.__dict__.update(changes)
            self.draw()

    def tell(self, on):
        if self._tell:
            self._tell(self.note if on else None)

    def _felt(self, **change):
        self.__dict__.update(change)
        self.tell(self.over or self.focused)
        self.draw()

    def _released(self, event):
        was, self.down = self.down, False
        if was:
            self.clicked(event.x)
        if self.winfo_exists():
            self.draw()

    def clicked(self, x):
        self.press()

    def picture(self, *key, make):
        if key not in self.art:
            self.art[key] = photo(make())
        return self.art[key]


class Button(Control):
    """A button with text, as wide as its text if no width is given. look: "blue", "red", "plain", "picked" when it is
    switched on, "quiet" for a line of a menu. left: the text starts there, `left` from the edge."""

    LOOKS = {"blue": (BLUE, "#FFFFFF"), "red": (RED, "#FFFFFF"), "plain": (RAISED, TEXT), "picked": (TINT, TINT_TEXT),
             "quiet": (None, TEXT)}

    def __init__(self, parent, text, command, w=None, h=32, look="plain", size=13, after="", left=None, **more):
        w = w or tkfont.Font(font=font(size, True)).measure(text) / S + 22
        super().__init__(parent, w, h, command, **more)
        self.text, self.look, self.after_text, self.left = text, look, after, left
        self.back = self.create_image(0, 0, anchor="nw")
        self.label = self.create_text(0, px(h) // 2, anchor="w", font=font(size, look != "quiet"))
        self.extra = self.create_text(0, px(h) // 2, anchor="w", text=after, font=font(size - 1))
        self.draw()

    @property
    def on(self):
        return self.look == "picked"

    def draw(self):
        w, h, ground = int(self["width"]), int(self["height"]), self["bg"]
        fill, ink = self.LOOKS[self.look]
        fill = fill or (HOVER if self.over else ground)
        light = 0.9 if self.down else 1.12 if self.over else 1.0
        key = "button", w, h, fill, light, self.focused, ground
        self.itemconfigure(self.back, image=self.picture(*key, make=lambda: shape(
            w, h, px(6), "#%02X%02X%02X" % tuple(int(min(255, v * light)) for v in bgr(fill)[::-1]), ground,
            TEXT if self.focused else None)))
        self.itemconfigure(self.label, text=self.text, fill=ink)
        self.itemconfigure(self.extra, fill="#CFE4FF" if self.look == "blue" else "#FFD5D6" if self.look == "red" else DIM)
        gap = px(8) if self.after_text else 0
        wide = [self.bbox(i)[2] - self.bbox(i)[0] if self.itemcget(i, "text") else 0 for i in (self.label, self.extra)]
        left = (w - wide[0] - gap - wide[1]) // 2 if self.left is None else px(self.left)
        self.coords(self.label, left, h // 2)
        self.coords(self.extra, left + wide[0] + gap, h // 2)


class Switch(Control):
    """A line of text with a switch at its right end. A press anywhere on it flips the switch. With `open` only a press
    on the switch does, and one on the text opens something. h of 40 or more has room for a second, dimmer line: `below`.
    inset: how far the content is from the left and right end."""

    def __init__(self, parent, text, command, w, on=False, h=32, inset=0, open=None, **more):
        super().__init__(parent, w, h, command, **more)
        self.text, self.below, self.on, self.at, self.open = text, "", on, float(on), open
        self.alarm = self.busy = self.dim = False
        self.two, line = h >= 40, px(h) // 2 - (px(9) if h >= 40 else 0)
        self.behind, left = self.create_image(0, 0, anchor="nw"), px(inset) if inset else 0
        self.label = self.create_text(left, line, anchor="w", font=font(13))
        self.second = self.create_text(left, line + px(18), anchor="w", font=font(12))
        self.back = self.create_image(px(w) - left, px(h) // 2, anchor="e")
        self.room = px(w) - 2 * left - px(38) - px(8)
        if open:
            self.bind("<Return>", lambda e: open())
        self.draw()

    def clicked(self, x):
        self.open() if self.open and x < self.room + px(8) else self.press()

    def fits(self, text):
        """Whether the second line has room for that. A 1 can be narrower than the other digits, but that doesn't count."""
        item = self.create_text(0, -px(100), font=font(12), text=re.sub(r"\d", "0", text))          # out of sight
        left, _, right, _ = self.bbox(item)
        self.delete(item)
        return right - left <= self.room

    def draw(self):
        if self.at != float(self.on) and not self.winfo_viewable():
            self.at = float(self.on)
        elif self.at != float(self.on):                  # slides over in about a tenth of a second
            self.at = round(self.at + (0.2 if self.on else -0.2), 1)
            self.after(16, self.draw)
        ground = HOVER if self.open and (self.over or self.focused) else self["bg"]
        w, h, wide, high = px(38), px(20), int(self["width"]), int(self["height"])
        if self.open:
            self.itemconfigure(self.behind, image=self.picture("row", wide, high, ground, make=lambda: shape(
                wide, high, px(6), ground, self["bg"])))
        key = "switch", w, h, self.at, self.over, ground
        self.itemconfigure(self.back, image=self.picture(*key, make=lambda: switch(w, h, self.at, ground, self.over)))
        fit(self, self.label, self.text, self.room)
        fit(self, self.second, self.below if self.two else "", self.room)
        amber = AMBER if self.alarm else None
        self.itemconfigure(self.label, fill=not self.two and amber or (DIM if self.dim else TINT_TEXT if self.busy or
                                                                       self.focused and not self.open else TEXT))
        self.itemconfigure(self.second, fill=amber or DIM)


class Link(Control):
    """A line that opens a page: what it is about, and dimmer below it what is chosen there."""

    def __init__(self, parent, text, command, w, h=44, **more):
        super().__init__(parent, w, h, command, **more)
        self.text, self.below, self.room, self.middle = text, "", px(w) - px(20), px(h) // 2
        self.label = self.create_text(0, self.middle, anchor="w", font=font(13))
        self.second = self.create_text(0, px(h) // 2 + px(9), anchor="w", font=font(12), fill=DIM)
        self.arrow = self.create_text(px(w), px(h) // 2, anchor="e", font=font(15), text="›")
        self.draw()

    def draw(self):
        light = self.over or self.focused
        fit(self, self.label, self.text, self.room)
        fit(self, self.second, self.below, self.room)
        self.coords(self.label, 0, self.middle - (px(9) if self.below else 0))
        self.itemconfigure(self.label, fill=TINT_TEXT if light else TEXT)
        self.itemconfigure(self.arrow, fill=TINT_TEXT if light else DIM)


class Column(tk.Canvas):
    """Controls under each other, in `inside`. If they don't all fit, the wheel scrolls them."""

    def __init__(self, parent, w=0):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, width=px(w), height=1, yscrollincrement=1)
        self.inside = tk.Frame(self, bg=parent["bg"])
        self.create_window(0, 0, anchor="nw", window=self.inside)
        for changed in (self, self.inside):
            changed.bind("<Configure>", lambda e: self.measure())
        mark(self)

    def measure(self):
        """How far it can be scrolled: a bit further than there is something, because the note about the last control can be so
        long that it takes that much of the room."""
        high = self.inside.winfo_reqheight()
        self.configure(scrollregion=(0, 0, 1, high if high <= self.winfo_height() else high + px(48)))

    def wheel(self, notches):
        if self.yview() != (0.0, 1.0):
            self.yview_scroll(round(-notches * px(60)), "units")


def mark(widget):
    """A thin line next to something too long for the window: which part of it you see."""
    line = tk.Frame(widget.master, bg=RAISED)

    def show(first, last):
        first, last = float(first), float(last)
        if last - first >= 1:
            line.place_forget()
        else:
            line.place(in_=widget, relx=1, x=px(8), rely=first, relheight=last - first, width=px(3))
    widget.configure(yscrollcommand=show)


def label(parent, text="", size=13, colour=TEXT, bold=False, **more):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=colour, font=font(size, bold), bd=0, padx=0, pady=0, **more)


class Field(tk.Canvas):
    """Somewhere to type."""

    def __init__(self, parent, var, w, h=30, note="", tell=None, **entry):
        super().__init__(parent, width=px(w), height=px(h), bg=parent["bg"], highlightthickness=0)
        self.looks = [photo(shape(px(w), px(h), px(6), RAISED, parent["bg"], ring)) for ring in (None, BLUE)]
        back = self.create_image(0, 0, anchor="nw", image=self.looks[0])
        entry = {"justify": "center", **entry}
        self.entry = tk.Entry(self, textvariable=var, bd=0, highlightthickness=0, font=font(13), fg=TEXT, bg=RAISED,
                              insertbackground=TEXT, **entry)
        self.create_window(px(w) // 2, px(h) // 2, window=self.entry, width=px(w) - px(16), height=px(h) - px(10))
        for event, look in (("<FocusIn>", 1), ("<FocusOut>", 0)):
            self.entry.bind(event, lambda e, look=look: (self.itemconfigure(back, image=self.looks[look]),
                                                         tell and tell(note if look else None)))
        for widget in (self, self.entry):
            widget.bind("<Enter>", lambda e: tell and tell(note))
            widget.bind("<Leave>", lambda e: tell and tell(None))
