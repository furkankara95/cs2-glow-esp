"""cs2_labels.py — Hafif ekran etiketleri: can sayısı ve C4 taşıyıcı işareti.

Önceki kutu/isim/iskelet overlay'inden farkı: yalnızca oyuncu başına 1-2 küçük
yazı çizer (kutu, çizgi, bar yok). Saydam, tıklama geçirmez, her zaman üstte.
Bu katman oyun belleğine dokunmaz, yalnızca Okur ve Çizer.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import tkinter as tk
from typing import Optional, Tuple

u32 = ctypes.windll.user32

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008
LWA_COLORKEY = 0x1
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010
HWND_TOPMOST = ctypes.c_void_p(-1).value
TRANSPARENT_COLOR = "#010203"

HWND = ctypes.c_void_p
u32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
u32.FindWindowW.restype = HWND
u32.GetClientRect.argtypes = [HWND, ctypes.POINTER(wt.RECT)]
u32.GetClientRect.restype = wt.BOOL
u32.ClientToScreen.argtypes = [HWND, ctypes.POINTER(wt.POINT)]
u32.ClientToScreen.restype = wt.BOOL
u32.GetWindowLongW.argtypes = [HWND, ctypes.c_int]
u32.GetWindowLongW.restype = ctypes.c_long
u32.SetWindowLongW.argtypes = [HWND, ctypes.c_int, ctypes.c_long]
u32.SetWindowLongW.restype = ctypes.c_long
u32.SetLayeredWindowAttributes.argtypes = [HWND, wt.DWORD, wt.BYTE, wt.DWORD]
u32.SetLayeredWindowAttributes.restype = wt.BOOL
u32.SetWindowPos.argtypes = [HWND, HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
u32.SetWindowPos.restype = wt.BOOL
u32.GetParent.argtypes = [HWND]
u32.GetParent.restype = HWND


def set_dpi_aware():
    """%125 gibi ekran ölçeklerinde piksel koordinatlarını doğru tutar."""
    try:
        u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            u32.SetProcessDPIAware()
        except Exception:
            pass


def find_cs2_window() -> int:
    return u32.FindWindowW(None, "Counter-Strike 2") or u32.FindWindowW("SDL_app", None)


def client_rect_screen(hwnd: int) -> Optional[Tuple[int, int, int, int]]:
    r = wt.RECT()
    if not u32.GetClientRect(hwnd, ctypes.byref(r)):
        return None
    pt = wt.POINT(0, 0)
    if not u32.ClientToScreen(hwnd, ctypes.byref(pt)):
        return None
    return pt.x, pt.y, r.right - r.left, r.bottom - r.top


def world_to_screen(vm, pos, sw: int, sh: int):
    """4x4 görüş matrisi ile dünya konumunu ekran pikseline çevirir."""
    x, y, z = pos
    w = vm[12] * x + vm[13] * y + vm[14] * z + vm[15]
    if w < 0.001:
        return None
    inv = 1.0 / w
    sx = (sw * 0.5) * (1.0 + (vm[0] * x + vm[1] * y + vm[2] * z + vm[3]) * inv)
    sy = (sh * 0.5) * (1.0 - (vm[4] * x + vm[5] * y + vm[6] * z + vm[7]) * inv)
    if not (-100000 < sx < 100000 and -100000 < sy < 100000):
        return None
    return sx, sy


class LabelOverlay:
    def __init__(self, font_size: int = 10):
        self.font_size = max(7, min(20, int(font_size)))
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("CS2 Labels")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=TRANSPARENT_COLOR)
        try:
            self.root.wm_attributes("-transparentcolor", TRANSPARENT_COLOR)
        except tk.TclError:
            pass
        self.canvas = tk.Canvas(self.root, bg=TRANSPARENT_COLOR, highlightthickness=0, bd=0, cursor="none")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.hwnd = 0
        self._ready = False
        self.visible = False
        self.width = 0
        self.height = 0
        self._geom = (0, 0, 0, 0)
        self._fonts: dict = {}

    def _rgb(self, hex_color: str) -> int:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return r | (g << 8) | (b << 16)

    def _make_click_through(self):
        self.root.update_idletasks()
        parent = u32.GetParent(self.root.winfo_id())
        hwnd = parent if parent else self.root.winfo_id()
        self.hwnd = hwnd
        style = u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST
        u32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        u32.SetLayeredWindowAttributes(hwnd, self._rgb(TRANSPARENT_COLOR), 0, LWA_COLORKEY)
        self._ready = True

    def show(self):
        if not self.visible:
            self.root.deiconify()
            if not self._ready:
                self._make_click_through()
            self.visible = True

    def hide(self):
        if self.visible:
            self.root.withdraw()
            self.visible = False

    def place(self, x: int, y: int, w: int, h: int):
        if w <= 0 or h <= 0:
            return
        geom = (x, y, w, h)
        if geom != self._geom:
            self._geom = geom
            self.width, self.height = w, h
            self.root.geometry(f"{w}x{h}+{x}+{y}")
            self.canvas.configure(width=w, height=h)
            self.root.update_idletasks()
            if self._ready and self.hwnd:
                u32.SetWindowPos(self.hwnd, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE)
        else:
            # oyun penceresi önde kalırsa katmanı tekrar öne al
            if self._ready and self.hwnd and self.visible:
                u32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    def _font(self, size: int):
        if size not in self._fonts:
            self._fonts[size] = ("Segoe UI", size, "bold")
        return self._fonts[size]

    def begin(self):
        self.canvas.delete("all")

    def label(self, x: float, y: float, text: str, color: str = "#ffffff", size: Optional[int] = None):
        """Küçük, gölgeli yazı (göz yormaması için ince ve saydam arka plansız)."""
        s = size or self.font_size
        f = self._font(s)
        # hafif gölge (okunabilirlik için), sonra asıl yazı
        self.canvas.create_text(x + 1, y + 1, text=text, fill="#000000", font=f, anchor="center")
        self.canvas.create_text(x, y, text=text, fill=color, font=f, anchor="center")

    def dot(self, x: float, y: float, r: float = 3.0, color: str = "#ff3b3b", outline: str = "#000000"):
        """Küçük, gölgeli nokta (bomba taşıyıcı işareti için minimal gösterge)."""
        self.canvas.create_oval(x - r - 1, y - r - 1, x + r + 1, y + r + 1, fill="#000000", outline="")
        self.canvas.create_oval(x - r, y - r, x + r, y + r, fill=color, outline=outline, width=1)

    def end(self):
        self.root.update()

    def destroy(self):
        try:
            self.root.destroy()
        except Exception:
            pass
