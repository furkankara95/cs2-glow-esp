"""main.py — CS2 Glow ESP + sade etiketler (can sayısı, C4 taşıyıcı).

Kullanım:
    python main.py
    python main.py --config baska.json

Çalışma şekli:
  1. cs2.exe sürecine bağlanır (süreç başlamamışsa bekler).
  2. Offsetleri çalışan oyundan imza taramasıyla bulur (her başlangıçta tazelenir).
  3. Oyuncuları okur ve oyunun kendi glow alanına (CGlowProperty) renk yazar.
     Oyun motoru karakteri duvar arkasından da parlak siluet olarak gösterir.
  4. İstenirse kafanın üstüne küçük can sayısı ve C4 taşıyan oyuncuya "C4" yazar
     (ayrı, tıklama geçirmez, saydam katman — yalnızca birkaç küçük yazı).

Kısayollar (oyun içinde çalışır):
    HOME: glow + etiketler aç / kapat
    F10 : programdan çık
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from cs2_memory import Process, find_pid  # noqa: E402
from cs2_offsets import load as load_offsets  # noqa: E402
from cs2_game import GameReader  # noqa: E402
from cs2_glow import GlowWriter, hex_to_rgb  # noqa: E402
from cs2_labels import LabelOverlay, set_dpi_aware, find_cs2_window, client_rect_screen, world_to_screen  # noqa: E402
from cs2_aimbot import AimBot  # noqa: E402

u32 = ctypes.windll.user32

LOG_PATH = os.path.join(HERE, "esp.log")


def log(msg: str):
    """Konsola ve esp.log dosyasına yazar (pythonw'da konsol olmadığı için dosya önemli)."""
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    try:
        print(msg)
    except Exception:
        pass
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


DEFAULT_CONFIG = {
    "enabled": True,
    "glow_type": 3,               # 2 = dünya glow'u, 3 = dünya + ekran vurgusu
    "enemy_color": "#e8f0ff",     # parlama rengi (hex)
    "show_teammates": False,      # takım arkadaşları da parlasın mı
    "show_only_visible": False,   # yalnızca ekranda görünenler
    "max_distance_m": 0,          # 0 = sınırsız
    "write_interval_ms": 20,      # oyun glow'u bazen ~16 ms'de sıfırlar; 20 ms'de tazelenir
    "read_interval_ms": 50,       # oyuncu listesini okuma aralığı
    "hotkey_toggle": "HOME",      # glow + etiketler aç/kapa
    "hotkey_quit": "F10",         # çıkış
    "show_health_text": True,     # kafanın üstünde can sayısı
    "show_bomb_carrier": True,    # C4 taşıyan oyuncuya "C4" yazısı
    "label_font_size": 10,
    "health_color": "#f2f2f2",
    "bomb_color": "#ffc857",
    # --- aimbot (salt okuma; fareyi SendInput ile oynatır) ---
    "aimbot_enabled": True,
    "aimbot_key": "X",              # basılı tutunca çalışır
    "aimbot_fov": 5.0,              # derece
    "aimbot_smooth": 0.2,           # 0..1 (küçük = daha yumuşak)
    "aimbot_max_distance_m": 60,    # metre; 0 = sınırsız
    "aimbot_visible_only": True,    # yalnızca ekranda görünen (spotted) düşman
    "aimbot_max_speed": 20,         # sayaç/adım
    "aimbot_deadzone_deg": 0.12,
    "aimbot_interval_ms": 8,
}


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


def load_config(path: str) -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update(data)
    except FileNotFoundError:
        pass
    except Exception as e:
        log(f"[config] okunamadı ({e}), varsayılanlar kullanılıyor")
    return cfg


class GlowEspApp:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.proc: Process | None = None
        self.offs = None
        self.reader: GameReader | None = None
        self.glow: GlowWriter | None = None
        self.aimbot: AimBot | None = None
        self.labels: LabelOverlay | None = None
        self._window = 0
        self._geom = (0, 0, 0, 0)
        self.running = True
        self._last_reconnect = 0.0
        self._last_alive_check = 0.0
        self._enabled = bool(cfg.get("enabled", True))
        self._prev_toggle = False
        self._prev_quit = False
        self._color = hex_to_rgb(str(cfg.get("enemy_color", "#e8f0ff")))
        self._team_color = hex_to_rgb("#4fc3f7")
        self._show_teammates = bool(cfg.get("show_teammates", False))
        self._only_visible = bool(cfg.get("show_only_visible", False))
        self._max_dist = float(cfg.get("max_distance_m", 0) or 0)
        self._vk_toggle = vk_of(cfg.get("hotkey_toggle", "HOME"))
        self._vk_quit = vk_of(cfg.get("hotkey_quit", "F10"))
        self._show_health = bool(cfg.get("show_health_text", True))
        self._show_bomb = bool(cfg.get("show_bomb_carrier", True))
        self._want_labels = self._show_health or self._show_bomb
        self._health_color = str(cfg.get("health_color", "#f2f2f2"))
        self._bomb_color = str(cfg.get("bomb_color", "#ffc857"))

    # ------------------------------------------------------------------ etiket katmanı

    def _init_labels(self):
        if not self._want_labels:
            return
        try:
            set_dpi_aware()
            self.labels = LabelOverlay(int(self.cfg.get("label_font_size", 10) or 10))
        except Exception as e:
            log(f"[etiket] katman açılamadı ({e}); yalnızca glow kullanılacak")
            self.labels = None
            self._want_labels = False

    def _update_label_window(self) -> bool:
        """Etiket penceresini oyun penceresinin üstüne oturtur. Görünürse True."""
        if self.labels is None:
            return False
        if not self._enabled:
            self.labels.hide()
            return False
        hwnd = find_cs2_window()
        if not hwnd:
            self.labels.hide()
            return False
        geom = client_rect_screen(hwnd)
        if geom is None:
            self.labels.hide()
            return False
        self._window = hwnd
        self._geom = geom
        if not self.labels.visible:
            self.labels.show()
        self.labels.place(*geom)
        return True

    def _draw_labels(self, st, scale_fit: bool):
        """Can sayısını gövdenin içine, bomba taşıyıcıya küçük kırmızı nokta koyar."""
        ov = self.labels
        if ov is None:
            return
        ov.begin()
        w, h = self._geom[2], self._geom[3]
        vm = st.view_matrix
        if vm and w > 0 and h > 0:
            fs = max(7, int(self.cfg.get("label_font_size", 10) or 10))
            for p in st.players:
                if p.is_local or not p.alive or p.team not in (2, 3):
                    continue
                is_team = (st.local_team in (2, 3)) and (p.team == st.local_team)
                if is_team and not self._show_teammates:
                    continue
                if self._only_visible and not (p.seen_by_local or p.spotted):
                    continue
                if self._max_dist > 0 and p.distance > self._max_dist:
                    continue
                # Kafa ve ayak (origin) ekran koordinatları → gövdenin ortası
                head_pt = world_to_screen(vm, p.head, w, h)
                feet_pt = world_to_screen(vm, p.origin, w, h)
                if head_pt is None or feet_pt is None:
                    continue
                hx, hy = head_pt
                fx, fy = feet_pt
                if not (-200 <= hx <= w + 200 and -200 <= hy <= h + 200):
                    continue
                cx = (hx + fx) / 2.0
                cy = (hy + fy) / 2.0  # gövde merkezi (kafa ile ayak arası)
                body_h = abs(fy - hy)
                if body_h < 4:
                    continue
                if self._show_health and 0 < p.health <= 200:
                    col = self._health_color
                    if p.health <= 25:
                        col = "#ffd0d0"
                    ov.label(cx, cy, str(p.health), col, size=fs)
                if self._show_bomb and p.carries_bomb:
                    # minimal kırmızı nokta: göğüs hizasında, gövdenin ortasında
                    r = max(2.0, min(4.0, body_h * 0.04))
                    ov.dot(cx, cy - body_h * 0.22, r, color="#ff3b3b")
        ov.end()

    # ------------------------------------------------------------------ bağlantı

    def try_connect(self) -> bool:
        if self.proc is not None:
            return True
        pid = find_pid("cs2.exe")
        if pid is None:
            return False
        try:
            self.proc = Process(pid)
        except OSError:
            return False
        log(f"[bağlantı] cs2.exe pid={pid}")
        try:
            self.offs = load_offsets(self.proc)
            self.reader = GameReader(self.proc, self.offs)
        except Exception as e:
            log(f"[bağlantı] offset okunamadı: {e}")
            self.disconnect()
            return False
        if not self.proc.writable:
            log("[uyarı] yazma izni alınamadı (oyun yönetici olarak mı açık?) — glow görünmeyebilir")
        self.glow = GlowWriter(
            self.proc, self.offs,
            interval_ms=float(self.cfg.get("write_interval_ms", 20) or 20),
            glow_type=int(self.cfg.get("glow_type", 3) or 3),
            alpha=255,
        )
        self.glow.enable(False)
        try:
            self.aimbot = AimBot(self.proc, self.offs, self.cfg)
        except Exception as e:
            log(f"[aimbot] başlatılamadı: {e}")
            self.aimbot = None
        if self.aimbot is not None and self.cfg.get("aimbot_enabled", True):
            log(f"[aimbot] hazır — {self.cfg.get('aimbot_key', 'X')} basılı tutunca çalışır "
                f"(fov {self.cfg.get('aimbot_fov', 5)}°, yumuşatma {self.cfg.get('aimbot_smooth', 0.2)})")
        log("[hazır] offsetler çalışan oyundan doğrulandı")
        log(f"[durum] glow {'AÇIK' if self._enabled else 'KAPALI'} — "
            f"{self.cfg.get('hotkey_toggle', 'HOME')} ile aç/kapa, {self.cfg.get('hotkey_quit', 'F10')} ile çık")
        return True

    def disconnect(self):
        try:
            if self.glow is not None:
                self.glow.stop()
        except Exception:
            pass
        self.glow = None
        try:
            if self.aimbot is not None:
                self.aimbot.stop()
        except Exception:
            pass
        self.aimbot = None
        try:
            if self.proc is not None:
                self.proc.close()
        except Exception:
            pass
        self.proc = None
        self.reader = None
        self.offs = None

    # ------------------------------------------------------------------ tuşlar

    def _hotkeys(self):
        """Kısayolları yoklar. Döner: (açık_mı, çıkılsın_mı)."""
        toggle_now = key_down(self._vk_toggle)
        if toggle_now and not self._prev_toggle:
            self._enabled = not self._enabled
            log(f"[hotkey] glow+etiket {'AÇIK' if self._enabled else 'KAPALI'}")
        self._prev_toggle = toggle_now

        quit_now = key_down(self._vk_quit)
        if quit_now and not self._prev_quit:
            log("[hotkey] çıkış")
            self.running = False
            self._prev_quit = True
        else:
            self._prev_quit = quit_now

        return self._enabled, not self.running

    # ------------------------------------------------------------------ döngü

    def step(self):
        want, quit_now = self._hotkeys()
        if quit_now:
            return

        if self.proc is None:
            now = time.time()
            if now - self._last_reconnect > 1.0:
                self._last_reconnect = now
                self.try_connect()
            if self.proc is None:
                return
        else:
            # Süreç hâlâ yaşıyor mu? Ya da oyun kapanıp YENİ bir süreçle mi açıldı?
            now = time.time()
            if now - self._last_alive_check > 1.0:
                self._last_alive_check = now
                cur_pid = find_pid("cs2.exe")
                if cur_pid is None:
                    log("[bağlantı] cs2.exe kapandı")
                    self.disconnect()
                    return
                if cur_pid != self.proc.pid or not self.proc.alive():
                    # Oyun yeniden başlamış: eski sürece yazmak boşa gider → yeniden bağlan.
                    log(f"[bağlantı] cs2.exe yeniden başladı (pid {self.proc.pid} → {cur_pid}), yeniden bağlanılıyor")
                    self.disconnect()
                    self.try_connect()
                    return

        aim_on = self.aimbot is not None and self.aimbot.enabled
        aim_look = bool(self.cfg.get("aimbot_visible_only", True))
        try:
            st = self.reader.read_state(
                full=False,
                want_spotted=self._only_visible or aim_on,
                want_head=self._want_labels or aim_on,
                want_bomb=self._show_bomb,
            )
        except Exception as e:
            log(f"[okuma] {e}")
            return

        # hedef listesi (glow)
        targets = []
        aim_targets = []
        local_alive = False
        if st.in_game:
            for p in st.players:
                if p.is_local:
                    local_alive = local_alive or p.alive
                    continue
                if not p.alive or p.team not in (2, 3):
                    continue
                is_team = (st.local_team in (2, 3)) and (p.team == st.local_team)
                # "Görünür" = YEREL oyuncunun gördüğü (m_bSpottedByMask'te kendi biti).
                # p.spotted takım genelidir; takım arkadaşının gördüğü duvar arkası
                # düşmanı da kapsadığı için aimbot'ta kullanılmaz.
                visible = p.seen_by_local
                if not is_team:
                    aim_targets.append((p.head, visible, p.distance))
                if is_team and not self._show_teammates:
                    continue
                if self._only_visible and not visible:
                    continue
                if self._max_dist > 0 and p.distance > self._max_dist:
                    continue
                targets.append((p.pawn, p.team, self._team_color if is_team else self._color))

        self.glow.set_targets(targets)
        self.glow.enable(want)

        # aimbot: hedefleri ve göz konumunu tazele (aimbot kendi thread'inde X basılıyken çalışır)
        if self.aimbot is not None:
            self.aimbot.update(aim_targets, st.local_origin, local_alive and st.in_game)

        # etiketler (can sayısı, C4)
        if self.labels is not None and self._update_label_window():
            if st.in_game:
                st.view_matrix = self.reader.read_view_matrix()
                self._draw_labels(st, True)
            else:
                self.labels.begin()
                self.labels.end()

    def run(self):
        read_interval = max(0.005, float(self.cfg.get("read_interval_ms", 50) or 50) / 1000.0)
        log("CS2 Glow ESP başlatılıyor...")
        log(f"Yapılandırma: {os.path.basename(self.cfg.get('_path', 'config.json'))}")
        self._init_labels()
        try:
            while self.running:
                t0 = time.perf_counter()
                try:
                    self.step()
                except Exception:
                    # Tek bir okuma/yazma hatası programı çökertmesin; logla devam et.
                    import traceback
                    log("[hata] " + traceback.format_exc().strip().splitlines()[-1])
                    if self.proc is not None and not self.proc.alive():
                        self.disconnect()
                dt = time.perf_counter() - t0
                if dt < read_interval:
                    time.sleep(read_interval - dt)
                elif dt > read_interval * 4:
                    time.sleep(0.001)
        except KeyboardInterrupt:
            pass
        finally:
            self.disconnect()
            if self.labels is not None:
                self.labels.destroy()
            log("kapatıldı")


def single_instance() -> bool:
    """Aynı anda tek kopya çalışsın: isimli mutex aç. Başka kopya varsa False."""
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        k32.GetLastError.restype = ctypes.c_uint32
        handle = k32.CreateMutexW(None, True, "Local\\cs2_glow_esp_single")
        if not handle:
            return True
        err = k32.GetLastError()
        if err == 183:  # ERROR_ALREADY_EXISTS
            return False
        # tutamacı süreç ömür boyu canlı tut (GC kapatmasın)
        _HANDLES.append(handle)
        return True
    except Exception:
        return True


_HANDLES: list = []


def main():
    ap = argparse.ArgumentParser(description="CS2 Glow ESP + sade etiketler")
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    args = ap.parse_args()

    if not single_instance():
        log("zaten çalışan bir kopya var — bu kopya kapanıyor")
        return

    cfg = load_config(args.config)
    cfg["_path"] = args.config
    GlowEspApp(cfg).run()


if __name__ == "__main__":
    main()
