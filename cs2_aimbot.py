"""cs2_aimbot.py — Salt-okuma aimbot (belleğe YAZMAZ; fareyi SendInput ile oynatır).

Nasıl çalışır:
  1. Hedefin kafa/chest konumunu ve kendi bakış açını (dwViewAngles) bellekten OKUR.
  2. Hedefe olan açı farkını (pitch/yaw) hesaplar.
  3. Farkın bir kısmını (yumuşatma) SendInput(MOUSEEVENTF_MOVE) ile fareye uygular.
     Yani oyun bunu sanki sen fareyi oynatıyormuşsun gibi görür; oyun belleğine
     hiçbir şey yazılmaz.

Tuş basılı tutulunca çalışır (varsayılan: X). Yalnızca CS2 penceresi öndeyken
ve yerel oyuncu canlıyken fareyi hareket ettirir.

Duyarlılık (sens): dwSensitivity işaretçisi + 0x58'den okunur. Derece↔sayaç
katsayısı sens * 0.03 tahminine dayanır; döngü kapalı olduğu için (her adımda
güncel açı yeniden okunur) katsayıdaki küçük sapma kendiliğinden düzelir.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import math
import threading
import time
from typing import List, Optional, Tuple

u32 = ctypes.windll.user32

VK = {
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75,
    "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
    "INSERT": 0x2D, "DELETE": 0x2E, "HOME": 0x24, "END": 0x23,
    "PAGEUP": 0x21, "PAGEDOWN": 0x22, "TAB": 0x09, "CAPSLOCK": 0x14,
    "MOUSE4": 0x05, "MOUSE5": 0x06, "MOUSEMIDDLE": 0x04,
}


def vk_of(name: str) -> int:
    n = str(name or "").strip().upper()
    if not n:
        return 0
    if n in VK:
        return VK[n]
    if len(n) == 1 and n.isalnum():
        return ord(n)
    return 0


def key_down(vk: int) -> bool:
    return bool(vk and (u32.GetAsyncKeyState(vk) & 0x8000))


# ---- SendInput ----

MOUSEEVENTF_MOVE = 0x0001


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("mi", MOUSEINPUT)]


u32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
u32.SendInput.restype = wt.UINT
u32.GetForegroundWindow.restype = ctypes.c_void_p
u32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
u32.GetWindowThreadProcessId.restype = wt.DWORD


def send_mouse_move(dx: int, dy: int) -> bool:
    """Göreli fare hareketi gönderir (oyun bunu normal fare girdisi sanır)."""
    if dx == 0 and dy == 0:
        return False
    inp = INPUT()
    inp.type = 0  # INPUT_MOUSE
    inp.mi = MOUSEINPUT(int(dx), int(dy), 0, MOUSEEVENTF_MOVE, 0, None)
    return u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) == 1


def _foreground_pid() -> int:
    hwnd = u32.GetForegroundWindow()
    if not hwnd:
        return 0
    pid = wt.DWORD(0)
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _norm180(a: float) -> float:
    while a > 180.0:
        a -= 360.0
    while a < -180.0:
        a += 360.0
    return a


def angles_to(eye, target) -> Tuple[float, float]:
    """Göz konumundan hedefe bakış açısı (CS2 konvansiyonu: yukarı = negatif pitch)."""
    dx = target[0] - eye[0]
    dy = target[1] - eye[1]
    dz = target[2] - eye[2]
    hyp = math.sqrt(dx * dx + dy * dy)
    pitch = -math.degrees(math.atan2(dz, hyp))
    yaw = math.degrees(math.atan2(dy, dx))
    return pitch, yaw


class AimBot:
    """X (ayarlanabilir) basılı tutulunca çalışan, salt-okuma aimbot."""

    def __init__(self, proc, offs, cfg: dict):
        self.proc = proc
        self.offs = offs
        self.enabled = bool(cfg.get("aimbot_enabled", True))
        self.vk = vk_of(cfg.get("aimbot_key", "X"))
        self.fov = float(cfg.get("aimbot_fov", 5.0) or 5.0)          # derece
        self.smooth = float(cfg.get("aimbot_smooth", 0.2) or 0.2)    # 0..1 (küçük = yumuşak)
        self.smooth = max(0.02, min(1.0, self.smooth))
        self.max_dist = float(cfg.get("aimbot_max_distance_m", 0) or 0)  # metre, 0 = sınırsız
        self.visible_only = bool(cfg.get("aimbot_visible_only", True))
        self.prefer_close = bool(cfg.get("aimbot_prefer_close", True))  # açı + mesafe birlikte
        self.max_speed = float(cfg.get("aimbot_max_speed", 20) or 20)    # sayaç/adım
        self.deadzone = float(cfg.get("aimbot_deadzone_deg", 0.12) or 0.12)
        self.interval = max(0.004, float(cfg.get("aimbot_interval_ms", 8) or 8) / 1000.0)

        self.client_base = proc.module("client.dll").base
        self._view_angles_addr = self.client_base + offs.g("dwViewAngles")
        self._sens_ptr_off = offs.g("dwSensitivity")
        self._sens_field = offs.g("dwSensitivity_sensitivity") or 0x58
        self._sens = self._read_sens() or 1.0
        self._view_offset = self._read_view_offset()

        self._lock = threading.Lock()
        self._targets: List[Tuple[Tuple[float, float, float], bool, float]] = []  # [(nokta, görünür, mesafe_m)]
        self._eye: Optional[Tuple[float, float, float]] = None
        self._local_alive = False
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="AimBot", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ okuma

    def _read_sens(self) -> float:
        try:
            if not self._sens_ptr_off:
                return 0.0
            ptr = self.proc.u64(self.client_base + self._sens_ptr_off)
            if ptr and ptr > 0x10000:
                v = self.proc.f32(ptr + self._sens_field)
                if 0.05 <= v <= 20.0:
                    return v
        except Exception:
            pass
        return 0.0

    def _read_view_offset(self) -> Tuple[float, float, float]:
        try:
            off = self.offs.f("m_vecViewOffset")
            lp = self.proc.u64(self.client_base + self.offs.g("dwLocalPlayerPawn"))
            if lp and off:
                v = self.proc.vec3(lp + off)
                if v and all(math.isfinite(x) for x in v) and abs(v[2]) < 200:
                    return v
        except Exception:
            pass
        return (0.0, 0.0, 64.0)

    def _read_view_angles(self) -> Optional[Tuple[float, float]]:
        b = self.proc.read(self._view_angles_addr, 8)
        if not b or len(b) < 8:
            return None
        import struct
        p, y = struct.unpack("<2f", b)
        if not (math.isfinite(p) and math.isfinite(y)):
            return None
        return p, y

    def _count_per_deg(self) -> float:
        """1 derece dönüş için kaç fare sayacı gerekir.

        CS2/Source: derece = sayac * sens * 0.022 (ölçümle doğrulandı: sens 1.25'te
        20 sayaç ≈ 0.55°). Döngü kapalı olduğu için küçük sapma kendiliğinden düzelir.
        """
        sens = self._sens if self._sens > 0 else self._read_sens() or 1.0
        return 1.0 / (sens * 0.022)

    # ------------------------------------------------------------------ dış arayüz

    def update(self, targets: List[Tuple[Tuple[float, float, float], bool, float]],
               local_origin: Tuple[float, float, float], local_alive: bool):
        """main döngüsünden her okumada çağrılır: hedefler ve göz konumu tazelenir.

        targets: [(kafa_noktası, yerel_görünür, mesafe_m), ...]
        """
        eye = None
        if local_alive and local_origin is not None:
            vo = self._view_offset
            eye = (local_origin[0] + vo[0], local_origin[1] + vo[1], local_origin[2] + vo[2])
        with self._lock:
            self._targets = targets
            self._eye = eye
            self._local_alive = bool(local_alive)

    def stop(self):
        self._running = False
        self._thread.join(timeout=1.0)

    # ------------------------------------------------------------------ döngü

    def _loop(self):
        while self._running:
            t0 = time.perf_counter()
            try:
                if self.enabled and self.vk and key_down(self.vk):
                    if _foreground_pid() == self.proc.pid:
                        self._tick()
            except Exception:
                pass
            dt = time.perf_counter() - t0
            if dt < self.interval:
                time.sleep(self.interval - dt)

    def _tick(self):
        with self._lock:
            eye = self._eye
            alive = self._local_alive
            targets = self._targets
        if not alive or eye is None or not targets:
            return
        va = self._read_view_angles()
        if va is None:
            return
        cur_pitch, cur_yaw = va

        # FOV içindeki hedeflerden en iyisini seç: görünür + yakın + açıya yakın
        best = None
        best_score = None
        for point, seen, dist_m in targets:
            if self.visible_only and not seen:
                continue
            if self.max_dist > 0 and dist_m > self.max_dist:
                continue
            tp, ty = angles_to(eye, point)
            dp = tp - cur_pitch
            dy = _norm180(ty - cur_yaw)
            err = math.sqrt(dp * dp + dy * dy)  # derece
            if err > self.fov:
                continue
            # Skor: açı hatası × mesafe cezası. Yakın hedef daha düşük skor alır
            # (ör. 10°'deki 10 m hedef, 5°'deki 50 m hedeften önce gelir).
            if self.prefer_close:
                score = err * (1.0 + dist_m / 40.0)
            else:
                score = err
            if best_score is None or score < best_score:
                best_score = score
                best = (dp, dy)
        if best is None:
            return

        dp, dy = best
        if math.sqrt(dp * dp + dy * dy) < self.deadzone:
            return

        k = self._count_per_deg()  # sayaç / derece
        step_p = dp * self.smooth
        step_y = dy * self.smooth

        # Hız sınırı
        mx = max(abs(step_p), abs(step_y)) * k
        scale = 1.0
        if mx > self.max_speed > 0:
            scale = self.max_speed / mx

        # CS2: fare sağa (dx+) → yaw AZALIR; fare aşağı (dy+) → pitch ARTAR.
        # Yani yaw'ı artırmak için dx negatif, pitch'i artırmak için dy pozitif.
        dx = int(round(-step_y * k * scale))
        dy_m = int(round(step_p * k * scale))
        if dx or dy_m:
            send_mouse_move(dx, dy_m)
