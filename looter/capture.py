"""Find Roblox windows and grab their client area with PrintWindow, so a window can be
watched while it sits behind other windows. Nothing here focuses or clicks."""
import ctypes
from ctypes import wintypes as wt
from dataclasses import dataclass

import numpy as np

u32 = ctypes.windll.user32
g32 = ctypes.windll.gdi32
try:
    u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # per-monitor v2: real pixels
except Exception:
    pass

PW_RENDERFULLCONTENT = 2

# handles are pointer sized: declare them, or ctypes cuts them to 32 bits
_vp = ctypes.c_void_p
for fn, res, args in (
    (u32.GetDC, _vp, [wt.HWND]),
    (u32.ReleaseDC, ctypes.c_int, [wt.HWND, _vp]),
    (u32.PrintWindow, wt.BOOL, [wt.HWND, _vp, wt.UINT]),
    (g32.CreateCompatibleDC, _vp, [_vp]),
    (g32.CreateCompatibleBitmap, _vp, [_vp, ctypes.c_int, ctypes.c_int]),
    (g32.SelectObject, _vp, [_vp, _vp]),
    (g32.DeleteObject, wt.BOOL, [_vp]),
    (g32.DeleteDC, wt.BOOL, [_vp]),
    (g32.GetDIBits, ctypes.c_int, [_vp, _vp, wt.UINT, wt.UINT, _vp, _vp, wt.UINT]),
):
    fn.restype, fn.argtypes = res, args


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


@dataclass
class Window:
    hwnd: int
    pid: int
    title: str

    def alive(self) -> bool:
        return bool(u32.IsWindow(self.hwnd))

    def client_rect(self):
        """(x, y, w, h) of the client area in screen pixels."""
        r = wt.RECT()
        u32.GetClientRect(self.hwnd, ctypes.byref(r))
        p = wt.POINT(0, 0)
        u32.ClientToScreen(self.hwnd, ctypes.byref(p))
        return p.x, p.y, r.right, r.bottom

    def minimized(self) -> bool:
        return bool(u32.IsIconic(self.hwnd))


def roblox_windows():
    """Every visible Roblox player window, in z-order."""
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        n = u32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(hwnd, buf, n + 1)
        cls = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(hwnd, cls, 64)
        if buf.value == "Roblox" and cls.value != "ApplicationFrameWindow":
            pid = wt.DWORD()
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if _exe(pid.value).lower().endswith("robloxplayerbeta.exe"):
                found.append(Window(hwnd, pid.value, buf.value))
        return True

    u32.EnumWindows(cb, 0)
    return found


def _exe(pid):
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wt.DWORD(520)
        return buf.value if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    finally:
        k32.CloseHandle(h)


def grab(win: Window):
    """The window's client area as a BGR array, or None (minimized, gone, or a black frame)."""
    if not win.alive() or win.minimized():
        return None
    r = wt.RECT()
    u32.GetClientRect(win.hwnd, ctypes.byref(r))
    w, h = r.right, r.bottom
    if w < 100 or h < 100:
        return None
    wdc = u32.GetDC(win.hwnd)
    mdc = g32.CreateCompatibleDC(wdc)
    bmp = g32.CreateCompatibleBitmap(wdc, w, h)
    old = g32.SelectObject(mdc, bmp)
    try:
        # flag 1 = client area only, 2 = render DirectX content too
        if not u32.PrintWindow(win.hwnd, mdc, 1 | PW_RENDERFULLCONTENT):
            return None
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = (ctypes.c_ubyte * (w * h * 4))()
        g32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        img = np.frombuffer(buf, np.uint8).reshape(h, w, 4)[:, :, :3].copy()
    finally:
        g32.SelectObject(mdc, old)
        g32.DeleteObject(bmp)
        g32.DeleteDC(mdc)
        u32.ReleaseDC(win.hwnd, wdc)
    if img.max() < 8:          # a black frame: the window isn't drawing
        return None
    return img
