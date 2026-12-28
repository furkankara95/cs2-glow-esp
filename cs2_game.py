"""cs2_game.py — CS2 bellek okuma katmanı: oyuncular, görüş matrisi, harita.

Tüm erişim SALT OKUMADIR. Oyunun belleğine yazılan hiçbir şey yoktur.
"""

from __future__ import annotations

import math
import struct
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from cs2_memory import Process
from cs2_offsets import (
    BONE_NECK,
    BONE_HEAD,
    BONE_STRIDE,
    ENTITY_HANDLE_INDEX_MASK,
    ENTITY_LIST_CHUNK_ARRAY,
    ENTITY_LIST_CHUNK_MASK,
    ENTITY_LIST_CHUNK_SHIFT,
    ENTITY_SLOT_STRIDE,
    ITEM_DEF_C4,
    Offsets,
)

# Kontrolcü yuvaları 0..64 arasındadır (CS2'de 64 oyuncu + sunucu yuvası)
MAX_PLAYER_SLOTS = 65


@dataclass
class Player:
    slot: int = 0
    controller: int = 0
    pawn: int = 0
    name: str = ""
    team: int = 0
    health: int = 0
    armor: int = 0
    alive: bool = False
    origin: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    head: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    has_head: bool = False
    bbox_min: Tuple[float, float, float] = (-16.0, -16.0, 0.0)
    bbox_max: Tuple[float, float, float] = (16.0, 16.0, 72.0)
    eye_angles: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    spotted: bool = False
    spotted_by_mask: int = 0
    seen_by_local: bool = False
    carries_bomb: bool = False
    scoped: bool = False
    defusing: bool = False
    distance: float = 0.0
    is_local: bool = False
    bones: Dict[int, Tuple[float, float, float]] = field(default_factory=dict)


@dataclass
class Bomb:
    planted: bool = False
    origin: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    time_remaining: float = 0.0
    defusing: bool = False
    defused: bool = False
    exploded: bool = False
    site: int = 0
    timer_length: float = 40.0


@dataclass
class GameState:
    in_game: bool = False
    view_matrix: List[float] = field(default_factory=lambda: [0.0] * 16)
    local_team: int = 0
    local_origin: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    view_angles: Tuple[float, float] = (0.0, 0.0)
    players: List[Player] = field(default_factory=list)
    bomb: Bomb = field(default_factory=Bomb)
    map_name: str = ""


class GameReader:
    """Çalışan CS2 sürecinden oyun durumunu okur."""

    def __init__(self, proc: Process, offs: Offsets):
        self.proc = proc
        self.offs = offs
        self.client = proc.module("client.dll")
        if self.client is None:
            raise RuntimeError("client.dll bulunamadı")
        self.client_base = self.client.base
        self._name_cache: Dict[int, Tuple[float, str]] = {}
        self._last_error = ""
        self._local_slot_cache: Tuple[int, int] = (0, 0)  # (controller adresi, slot)

    # ------------------------------------------------------------------ temel okuma

    def _g(self, name: str) -> int:
        return self.client_base + self.offs.g(name)

    def read_view_matrix(self) -> List[float]:
        vm = self.proc.floats(self._g("dwViewMatrix"), 16)
        return vm if vm else [0.0] * 16

    def read_view_angles(self) -> Tuple[float, float]:
        base = self._g("dwViewAngles")
        if not self.offs.g("dwViewAngles"):
            return 0.0, 0.0
        p = self.proc.f32(base)
        y = self.proc.f32(base + 4)
        return p, y

    def local_controller(self) -> int:
        off = self.offs.g("dwLocalPlayerController")
        return self.proc.u64(self.client_base + off) if off else 0

    def local_pawn_direct(self) -> int:
        off = self.offs.g("dwLocalPlayerPawn")
        return self.proc.u64(self.client_base + off) if off else 0

    # ------------------------------------------------------------------ entity listesi

    def entity_from_handle(self, entity_list: int, handle: int) -> int:
        """Ham 32 bitlik entity tutamacını (index | serial) entity adresine çevirir."""
        if not handle or handle in (0xFFFFFFFF, 0x7FFFFFFF):
            return 0
        idx = handle & ENTITY_HANDLE_INDEX_MASK
        if idx <= 0 or idx >= 65536:
            return 0
        chunk = self.proc.u64(
            entity_list + ENTITY_LIST_CHUNK_ARRAY + 8 * (idx >> ENTITY_LIST_CHUNK_SHIFT)
        )
        if not chunk:
            return 0
        return self.proc.u64(chunk + ENTITY_SLOT_STRIDE * (idx & ENTITY_LIST_CHUNK_MASK))

    def entity_from_index(self, entity_list: int, idx: int) -> int:
        if idx <= 0 or idx >= 65536:
            return 0
        chunk = self.proc.u64(
            entity_list + ENTITY_LIST_CHUNK_ARRAY + 8 * (idx >> ENTITY_LIST_CHUNK_SHIFT)
        )
        if not chunk:
            return 0
        return self.proc.u64(chunk + ENTITY_SLOT_STRIDE * (idx & ENTITY_LIST_CHUNK_MASK))

    # ------------------------------------------------------------------ okuma yardımcıları

    def _f(self, name: str) -> int:
        return self.offs.f(name)

    def read_player_name(self, controller: int) -> str:
        now = time.time()
        cached = self._name_cache.get(controller)
        if cached and now - cached[0] < 5.0:
            return cached[1]
        name = ""
        for field_name in ("m_iszPlayerName", "m_sSanitizedPlayerName"):
            name = self.proc.cstr(controller + self._f(field_name), 64)
            if name and name.isprintable() and "\ufffd" not in name:
                break
        self._name_cache[controller] = (now, name)
        if len(self._name_cache) > 128:
            self._name_cache.clear()
        return name

    def read_bones(self, pawn: int, origin: Tuple[float, float, float]):
        """Kafa ve boyun kemiğini okur (geriye dönük uyumluluk için)."""
        bones = self.read_bone_slab(pawn, origin)
        return bones.get(BONE_HEAD), bones.get(BONE_NECK)

    def read_bone_slab(self, pawn: int, origin: Tuple[float, float, float]) -> Dict[int, Tuple[float, float, float]]:
        """İskelet çizimi için ilk 23 kemiği tek okumada alır.

        Şema m_boneArray alanını vermez (ağ üzerinden taşınmaz); CSkeletonInstance
        içinde m_modelState(0x140) + 0x80 = 0x1C0 konumundadır ve layout sabittir.
        Her kemik 32 bayttır, ilk üç float dünya konumudur.
        """
        out: Dict[int, Tuple[float, float, float]] = {}
        node = self.proc.u64(pawn + self._f("m_pGameSceneNode"))
        if not node:
            return out
        bone_base = self.proc.u64(node + self._f("m_boneArray"))
        if not bone_base or bone_base < 0x10000:
            return out
        raw = self.proc.read(bone_base, 32 * 23)
        if not raw or len(raw) < 32 * 23:
            return out
        for i in range(23):
            pos = struct.unpack_from("<3f", raw, i * BONE_STRIDE)
            if _bone_sane(pos, origin):
                out[i] = pos
        return out

    def read_head_bone(self, pawn: int, origin: Tuple[float, float, float]):
        """Yalnızca kafa kemiğini okur (can yazısını kafanın üstüne koymak için hafif)."""
        node = self.proc.u64(pawn + self._f("m_pGameSceneNode"))
        if not node:
            return None
        bone_base = self.proc.u64(node + self._f("m_boneArray"))
        if not bone_base or bone_base < 0x10000:
            return None
        raw = self.proc.read(bone_base + BONE_HEAD * BONE_STRIDE, 12)
        if not raw or len(raw) < 12:
            return None
        pos = struct.unpack("<3f", raw)
        return pos if _bone_sane(pos, origin) else None

    def has_bomb(self, pawn: int, entity_list: int) -> bool:
        """Oyuncu C4 taşıyor mu? (m_hMyWeapons içinde weapon_c4 var mı)"""
        try:
            services = self.proc.u64(pawn + self._f("m_pWeaponServices"))
            if not services or services < 0x10000:
                return False
            # CNetworkUtlVectorBase<CHandle>: count(4) + pad(4) + data ptr(8)
            count = self.proc.i32(services + self._f("m_hMyWeapons"))
            data = self.proc.u64(services + self._f("m_hMyWeapons") + 8)
            if count <= 0 or count > 64 or not data or data < 0x10000:
                return False
            raw = self.proc.read(data, 4 * count)
            if not raw or len(raw) < 4 * count:
                return False
            attr = self._f("m_AttributeManager") + self._f("m_Item")
            idef = self._f("m_iItemDefinitionIndex")
            for i in range(count):
                handle = struct.unpack_from("<I", raw, i * 4)[0]
                weapon = self.entity_from_handle(entity_list, handle)
                if not weapon or weapon < 0x10000:
                    continue
                idx = self.proc.u16(weapon + attr + idef)
                if idx == ITEM_DEF_C4:
                    return True
        except Exception:
            pass
        return False

    def read_collision_bbox(self, pawn: int):
        coll = self.proc.u64(pawn + self._f("m_pCollision"))
        if not coll:
            return None
        raw = self.proc.read(coll + self._f("m_vecMins"), 24)
        if not raw:
            return None
        mins = struct.unpack_from("<3f", raw, 0)
        maxs = struct.unpack_from("<3f", raw, 12)
        if any(abs(v) > 512.0 for v in (*mins, *maxs)):
            return None
        if maxs == mins:
            return None
        return mins, maxs

    # ------------------------------------------------------------------ ana okuma

    def read_state(self, full: bool = True, want_spotted: bool = False,
                   want_head: bool = False, want_bomb: bool = False) -> GameState:
        """Oyun durumunu okur.

        full=True : çizim için her şey (kemikler, açılar, kutu, görüş matrisi).
        full=False: yalnızca glow için gereken asgari veri (pawn, takım, can,
                    mesafe) — çok daha az bellek okuması.
        want_spotted: full=False iken de görülme (spotted) bilgisini okutur
                    (show_only_visible ayarı için).
        want_head  : full=False iken kafa kemiğini de okur (can yazısı için).
        want_bomb  : C4 taşıyan oyuncuyu da işaretler.
        """
        st = GameState()
        proc = self.proc
        offs = self.offs

        # Controller / pawn
        lc = self.local_controller()
        lp = self.local_pawn_direct()
        if not lc:
            st.in_game = False
            return st
        if not lp:
            handle = proc.u32(lc + self._f("m_hPlayerPawn"))
            el = proc.u64(self._g("dwEntityList"))
            lp = self.entity_from_handle(el, handle) if el else 0
        st.in_game = bool(lc or lp)

        # Yerel oyuncu bilgileri
        if lc:
            st.local_team = proc.u8(lc + self._f("m_iTeamNum"))
        if lp:
            node = proc.u64(lp + self._f("m_pGameSceneNode"))
            if node:
                o = proc.vec3(node + self._f("m_vecAbsOrigin"))
                if o:
                    st.local_origin = o
        if full:
            st.view_matrix = self.read_view_matrix()
            st.view_angles = self.read_view_angles()

        # Harita adı (bilgi amaçlı)
        if full:
            try:
                gv = proc.u64(self._g("dwGlobalVars"))
                if gv:
                    name_ptr = proc.u64(gv + 0x180)
                    if name_ptr:
                        st.map_name = proc.cstr(name_ptr, 64)
            except Exception:
                pass

        el = proc.u64(self._g("dwEntityList"))
        if not el:
            return st

        # İlk parça (chunk 0) denetleyicileri tek okumada al
        chunk0 = proc.u64(el + ENTITY_LIST_CHUNK_ARRAY)
        ctrl_block = proc.read(chunk0, ENTITY_SLOT_STRIDE * MAX_PLAYER_SLOTS) if chunk0 else None

        # Yerel oyuncunun kontrolcü yuvası (görülme maskesi biti bu yuvayla eşleşir)
        local_observer_index = self._local_controller_slot(lc, el)

        players: List[Player] = []
        for slot in range(1, MAX_PLAYER_SLOTS):
            if ctrl_block and len(ctrl_block) >= ENTITY_SLOT_STRIDE * (slot + 1):
                controller = struct.unpack_from("<Q", ctrl_block, ENTITY_SLOT_STRIDE * slot)[0]
            else:
                controller = self.entity_from_index(el, slot)
            if not controller or controller < 0x10000:
                continue

            h_pawn = proc.u32(controller + self._f("m_hPlayerPawn"))
            pawn = self.entity_from_handle(el, h_pawn)
            if not pawn or pawn < 0x10000:
                continue

            p = Player(slot=slot, controller=controller, pawn=pawn)
            # Yalnızca kendi kontrolcümüz biziz. DİKKAT: ölünce/izleyici modunda
            # dwLocalPlayerPawn izlenen oyuncunun pawn'ına kayabilir; pawn karşılaştırması
            # yapılırsa izlenen düşman "kendim" sanılıp glow'dan çıkarılır.
            p.is_local = (controller == lc)

            # Temel alanlar: health(0x34c), lifeState(0x354), team(0x3e7) çoğu sürümde
            # 0x340..0x3f0 aralığındadır; tek okumada al (hız için).
            hp_off = self._f("m_iHealth")
            team_off = self._f("m_iTeamNum")
            life_off = self._f("m_lifeState")
            base_lo = min(hp_off, life_off, team_off)
            base_hi = max(hp_off, life_off, team_off) + 4
            if base_hi - base_lo < 0x200:
                blk = proc.read(pawn + base_lo, base_hi - base_lo)
            else:
                blk = None
            if blk:
                p.health = struct.unpack_from("<i", blk, hp_off - base_lo)[0]
                p.team = blk[team_off - base_lo]
                life_state = blk[life_off - base_lo]
            else:
                p.health = proc.i32(pawn + hp_off)
                p.team = proc.u8(pawn + team_off)
                life_state = proc.u8(pawn + life_off)
            if full:
                p.armor = proc.i32(pawn + self._f("m_ArmorValue"))

            p.alive = (life_state == 0) and (0 < p.health <= 200) and (p.team in (2, 3))

            node = proc.u64(pawn + self._f("m_pGameSceneNode"))
            if not node:
                continue
            origin = proc.vec3(node + self._f("m_vecAbsOrigin"))
            if origin is None:
                continue
            p.origin = origin

            # Görülme (spotted) durumu: takım arkadaşlarınca görülen oyuncular işaretlenir.
            # m_bSpotted: herhangi bir takım üyesi görüyor (takım geneli; duvar arkasındaki
            # düşmanı da kapsayabilir). m_bSpottedByMask: hangi takım üyesinin gördüğünü
            # belirten bit maskesi. Bit indeksi = kontrolcü yuvası - 1 (canlı ölçüm:
            # slot 12 iken görünen düşmanda mask 0x800 = bit 11).
            if full or want_spotted:
                spot_state = pawn + self._f("m_entitySpottedState")
                p.spotted = bool(proc.u8(spot_state + self._f("m_bSpotted")))
                masked = proc.read(spot_state + self._f("m_bSpottedByMask"), 8)
                p.spotted_by_mask = struct.unpack("<Q", masked)[0] if masked and len(masked) == 8 else 0
                # Yerel oyuncunun bu düşmanı gördüğü (ekrandaymış gibi) bit:
                if 0 < local_observer_index <= 64:
                    p.seen_by_local = bool(p.spotted_by_mask & (1 << (local_observer_index - 1)))
                else:
                    p.seen_by_local = p.spotted

            if full:
                p.scoped = bool(proc.u8(pawn + self._f("m_bIsScoped")))
                p.defusing = bool(proc.u8(pawn + self._f("m_bIsDefusing")))
                # İskelet kemikleri; yoksa origin + göz hizası tahmini
                p.bones = self.read_bone_slab(pawn, origin)
                head = p.bones.get(BONE_HEAD)
                if head is not None:
                    p.head = head
                    p.has_head = True
                else:
                    p.head = (origin[0], origin[1], origin[2] + 64.0)
                    p.has_head = False
                bbox = self.read_collision_bbox(pawn)
                if bbox:
                    p.bbox_min, p.bbox_max = bbox
                eye = proc.vec3(pawn + self._f("m_angEyeAngles"))
                if eye:
                    p.eye_angles = eye
                p.name = self.read_player_name(controller)
            else:
                head = self.read_head_bone(pawn, origin) if want_head else None
                if head is not None:
                    p.head = head
                    p.has_head = True
                else:
                    p.head = (origin[0], origin[1], origin[2] + 64.0)

            if want_bomb and p.alive:
                p.carries_bomb = self.has_bomb(pawn, el)

            hx, hy, hz = p.head
            dx = hx - st.local_origin[0]
            dy = hy - st.local_origin[1]
            dz = hz - st.local_origin[2]
            p.distance = math.sqrt(dx * dx + dy * dy + dz * dz) * 0.01905

            players.append(p)

        st.players = players
        if full:
            st.bomb = self.read_bomb(lp, st.local_origin)
        return st

    def _local_controller_slot(self, controller: int, entity_list: int) -> int:
        """Yerel kontrolcünün entity listesindeki yuvasını (1..64) döndürür.

        Her okumada 65 kez bellek okumamak için controller adresi değişene kadar
        (ya da 5 saniye) önbellekten döner.
        """
        if not controller:
            return 0
        cached_ctrl, cached_slot = self._local_slot_cache
        if cached_ctrl == controller and cached_slot:
            return cached_slot
        slot = 0
        for s in range(1, MAX_PLAYER_SLOTS):
            if self.entity_from_index(entity_list, s) == controller:
                slot = s
                break
        self._local_slot_cache = (controller, slot)
        return slot

    def read_bomb(self, lp: int, local_origin) -> Bomb:
        bomb = Bomb()
        proc = self.proc
        g = self.offs.g("dwPlantedC4")
        if not g:
            return bomb
        try:
            raw = proc.u64(self.client_base + g)
            if not raw or raw < 0x10000:
                return bomb
            # dwPlantedC4 bazen C_PlantedC4*, bazen C_PlantedC4** olabilir; m_bBombTicking
            # bayrağı ve mantıklı konum ile doğru düzeyi seç.
            cand = []
            for ptr in (raw, proc.u64(raw)):
                if not ptr or ptr < 0x10000:
                    continue
                ticking = proc.u8(ptr + self._f("m_bBombTicking"))
                node = proc.u64(ptr + self._f("m_pGameSceneNode"))
                origin = proc.vec3(node + self._f("m_vecAbsOrigin")) if node else None
                if ticking and origin is not None and all(abs(v) < 20000 for v in origin):
                    cand.append((ptr, origin))
            if not cand:
                return bomb
            ptr, origin = cand[0]
            if proc.u8(ptr + self._f("m_bHasExploded")):
                return bomb
            bomb.planted = True
            bomb.origin = origin
            bomb.site = proc.i32(ptr + self._f("m_nBombSite"))
            bomb.timer_length = proc.f32(ptr + self._f("m_flTimerLength")) or 40.0
            explode_at = proc.f32(ptr + self._f("m_flC4Blow"))
            now = self._game_time()
            if now and explode_at and 0 < explode_at:
                rem = explode_at - now
                # Sunucu saati ile yerel CGlobalVars saati kayabilir; kalan süreyi
                # mantıklı aralığa (0..timer_length) sınırla.
                bomb.time_remaining = min(max(0.0, rem), bomb.timer_length)
            else:
                bomb.time_remaining = max(0.0, bomb.timer_length)
            bomb.being_defused = bool(proc.u8(ptr + self._f("m_bBeingDefused")))
            bomb.defusing = bomb.being_defused
            bomb.defused = bool(proc.u8(ptr + self._f("m_bBombDefused")))
            bomb.exploded = bool(proc.u8(ptr + self._f("m_bHasExploded")))
        except Exception:
            pass
        return bomb

    def _game_time(self) -> float:
        """Sunucu oyun saati (GlobalVars içindeki float zaman alanını sezgisel bulur)."""
        proc = self.proc
        try:
            gv = proc.u64(self._g("dwGlobalVars"))
            if not gv:
                return 0.0
            # m_flRealTime / m_flCurTime GlobalVars'ın başında (0x00 civarında) yer alır;
            # canlı ölçümde +0x00 ve +0x30 binlerce saniyelik saniye sayaçlarıydı.
            a = proc.f32(gv + 0x00)
            b = proc.f32(gv + 0x30)
            for v in (a, b):
                if 0.0 < v < 1.0e6 and math.isfinite(v):
                    return v
        except Exception:
            pass
        return 0.0


def _bone_sane(bone, origin) -> bool:
    """Kemiğin oyuncunun gövdesine yakın ve sonlu olduğunu doğrular."""
    if bone is None:
        return False
    bx, by, bz = bone
    ox, oy, oz = origin
    if not all(math.isfinite(v) for v in (bx, by, bz)):
        return False
    if any(abs(v) > 1e6 for v in (bx, by, bz)):
        return False
    if bx == 0.0 and by == 0.0 and bz == 0.0:
        return False
    return abs(bx - ox) < 100.0 and abs(by - oy) < 100.0 and abs(bz - oz) < 150.0
