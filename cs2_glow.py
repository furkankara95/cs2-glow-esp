"""cs2_glow.py — Oyunun kendi glow (siluet parlaması) efektini yazar.

Ekran üstü çizim yerine oyuncunun kendi CGlowProperty alanı doldurulur:
oyun motoru karakteri duvar arkasında da parlatarak gösterir (adsız.png'deki görünüm).

CGlowProperty (C_BaseModelEntity::m_Glow, +0xDE8) alanları — 24 Aralık 2026
build 14202 şemasıyla doğrulandı:
  0x08 m_fGlowColor              float3 (R,G,B 0..1)
  0x30 m_iGlowType               int   (0=kapalı, 2=dünya, 3=ekran vurgusu+glow)
  0x34 m_iGlowTeam               int
  0x38 m_nGlowRange              int   (0 = sınırsız)
  0x3c m_nGlowRangeMin           int
  0x40 m_glowColorOverride       u32   (R | G<<8 | B<<16 | A<<24)
  0x44 m_bFlashing               bool
  0x48 m_flGlowTime              float
  0x4c m_flGlowStartTime         float
  0x50 m_bEligibleForScreenHighlight bool
  0x51 m_bGlowing                bool

Önemli: Oyun bu alanları yaklaşık 80 ms'de bir sıfırlar. Bu yüzden glow
ön planda bir yazıcı iş parçacığıyla ~20 ms'de bir tazelenir.
"""

from __future__ import annotations

import struct
import threading
import time
from typing import Dict, List, Tuple

from cs2_memory import Process
from cs2_offsets import Offsets

GLOW_STRUCT = "<iiIIIB3xffBB"  # 34 bayt: 0x30..0x51
GLOW_BLOCK_SIZE = 34
GLOW_TYPE_OFF = 0x30
GLOW_COLOR_OFF = 0x08
GLOW_OVERRIDE_OFF = 0x40

# CGlowProperty::m_iGlowType değerleri
GLOW_NONE = 0
GLOW_WORLD = 2       # dünya glow'u (duvar arkası)
GLOW_BOTH = 3        # dünya glow'u + ekran vurgusu


def hex_to_rgb(hex_color: str, default=(0.75, 0.90, 1.0)) -> Tuple[float, float, float]:
    try:
        h = hex_color.lstrip("#")
        if len(h) == 6:
            return int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    except Exception:
        pass
    return default


def rgb_to_pack(rgb: Tuple[float, float, float], alpha: int = 255) -> int:
    r = max(0, min(255, int(rgb[0] * 255)))
    g = max(0, min(255, int(rgb[1] * 255)))
    b = max(0, min(255, int(rgb[2] * 255)))
    a = max(0, min(255, int(alpha)))
    return r | (g << 8) | (b << 16) | (a << 24)


class GlowWriter:
    """Hedef pawn'lara CGlowProperty yazan arka plan iş parçacığı."""

    def __init__(self, proc: Process, offs: Offsets, interval_ms: float = 40.0,
                 glow_type: int = GLOW_BOTH, alpha: int = 255,
                 team_enabled: bool = False):
        self.proc = proc
        self.offs = offs
        self.interval = max(0.005, interval_ms / 1000.0)
        self.glow_type = int(glow_type)
        self.alpha = int(alpha)
        self.team_enabled = bool(team_enabled)

        self._lock = threading.Lock()
        self._targets: List[Tuple[int, int, Tuple[float, float, float]]] = []  # (pawn, team, rgb)
        self._known: set = set()
        self._pad_cache: Dict[int, bytes] = {}   # pawn -> 0x14..0x2f arası dolgu baytları
        self._block_cache: Dict[Tuple[int, int, Tuple[float, float, float]], bytes] = {}
        self._enabled = False
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="GlowWriter", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ dış arayüz

    def set_targets(self, targets: List[Tuple[int, int, Tuple[float, float, float]]]):
        """Çizilecek pawn listesini günceller: [(pawn_adresi, takim, (r,g,b)), ...]"""
        with self._lock:
            self._targets = list(targets)

    def enable(self, on: bool):
        self._enabled = bool(on)

    @property
    def enabled(self) -> bool:
        return self._enabled

    def stop(self):
        self._running = False
        self._thread.join(timeout=1.0)
        try:
            self._clear_all()
        except Exception:
            pass

    # ------------------------------------------------------------------ iç işleyiş

    def _glow_base(self, pawn: int) -> int:
        return pawn + self.offs.f("m_Glow")

    def _color_and_block(self, team: int, rgb: Tuple[float, float, float]) -> Tuple[bytes, bytes]:
        """Yazılacak iki parça: renk (0x08..0x14, 12 bayt) ve glow bloğu (0x30..0x52, 34 bayt).

        DİKKAT: 0x14..0x2f arası dokunulmaz! Orada oyunun kendi kullandığı işaretçiler
        var (0x18, 0x28) ve zamanla değişiyor; önbellekten geri yazmak render
        işaretçisini bozup oyunu çökertir (scenesystem.dll access violation).
        """
        key = (team, rgb)
        cached = self._block_cache.get(key)
        if cached is not None:
            return cached
        color = struct.pack("<3f", *rgb)
        color32 = rgb_to_pack(rgb, self.alpha)
        block = struct.pack(
            GLOW_STRUCT,
            self.glow_type,          # 0x30 m_iGlowType
            team,                    # 0x34 m_iGlowTeam
            0,                       # 0x38 m_nGlowRange (0 = sınırsız)
            0,                       # 0x3c m_nGlowRangeMin
            color32,                 # 0x40 m_glowColorOverride
            0,                       # 0x44 m_bFlashing
            0.0,                     # 0x48 m_flGlowTime
            0.0,                     # 0x4c m_flGlowStartTime
            1,                       # 0x50 m_bEligibleForScreenHighlight
            1,                       # 0x51 m_bGlowing
        )
        if len(self._block_cache) > 256:
            self._block_cache.clear()
        self._block_cache[key] = (color, block)
        return color, block

    def _write_pawn(self, pawn: int, team: int, rgb: Tuple[float, float, float]):
        base = self._glow_base(pawn)
        color, block = self._color_and_block(team, rgb)
        self.proc.write(base + GLOW_COLOR_OFF, color)   # 0x08..0x14 (12 bayt)
        self.proc.write(base + GLOW_TYPE_OFF, block)    # 0x30..0x52 (34 bayt)

    def _is_glowing(self, pawn: int) -> bool:
        """Alan hâlâ bizim yazdığımız glow'u taşıyor mu? (ucuz okuma)"""
        base = self._glow_base(pawn)
        b = self.proc.read(base + GLOW_TYPE_OFF, 0x22)
        if not b or len(b) < 0x22:
            return False
        return (struct.unpack_from("<i", b, 0)[0] == self.glow_type
                and b[0x21] == 1)  # 0x51 m_bGlowing

    def _clear_pawn(self, pawn: int):
        base = self._glow_base(pawn)
        # type=0 (0x30..0x33) ve override+eligible+glowing (0x40..0x51) iki ayrı yazma;
        # temizlik nadir olduğundan (sadece hedef listeden çıkınca) maliyeti önemsiz.
        self.proc.write(base + GLOW_TYPE_OFF, struct.pack("<i", GLOW_NONE))
        self.proc.write(base + GLOW_OVERRIDE_OFF, struct.pack("<I", 0) + b"\x00" * 0x0C + b"\x00\x00")

    def _is_live_pawn(self, pawn: int) -> bool:
        """Adres hâlâ geçerli bir oyuncu pawn'ı mı? (harita geçişinde eski adreslere yazmamak için)"""
        try:
            node = self.proc.u64(pawn + self.offs.f("m_pGameSceneNode"))
            if not node or node < 0x10000:
                return False
            hp = self.proc.i32(pawn + self.offs.f("m_iHealth"))
            return 0 <= hp <= 200
        except Exception:
            return False

    def _clear_safe(self, pawn: int):
        # Pawn silinmiş/yeniden kullanılmış olabilir: yazmadan önce doğrula.
        if self._is_live_pawn(pawn):
            self._clear_pawn(pawn)

    def _clear_all(self):
        with self._lock:
            known = list(self._known)
            self._known.clear()
            self._targets = []
        for pawn in known:
            try:
                self._clear_safe(pawn)
            except Exception:
                pass

    def _loop(self):
        while self._running:
            started = time.perf_counter()
            try:
                with self._lock:
                    targets = self._targets
                if self._enabled and targets:
                    cur = set()
                    for pawn, team, rgb in targets:
                        try:
                            # Oyun alanı sıfırladıysa yeniden yaz; hâlâ duruyorsa yazma (CPU tasarrufu).
                            if not self._is_glowing(pawn):
                                self._write_pawn(pawn, team, rgb)
                            cur.add(pawn)
                        except Exception:
                            pass
                    stale = self._known - cur
                    self._known = cur
                    for pawn in stale:
                        try:
                            self._clear_safe(pawn)
                        except Exception:
                            pass
                elif self._known:
                    # kapatıldı (F2): motorun bıraktığı parlamayı temizle
                    known = list(self._known)
                    self._known.clear()
                    for pawn in known:
                        try:
                            self._clear_safe(pawn)
                        except Exception:
                            pass
            except Exception:
                pass
            elapsed = time.perf_counter() - started
            tail = self.interval - elapsed
            if tail > 0:
                time.sleep(tail)
