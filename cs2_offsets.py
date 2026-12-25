"""cs2_offsets.py — Oyun sürümüne göre offsetleri çalışma anında bulur.

Neden imza taraması? CS2 her güncellemede client.dll içindeki global değişkenlerin
yerini kaydırır (ör. 16 Aralık 2026 güncellemesinde dwEntityList 0x27145b0 ->
0x2714590 oldu). İnternetten sabit değer kopyalamak her güncellemede bozulur.
Bu modül, oyunun çalışan belleğindeki client.dll imajını cs2-dumper'ın
imzalarıyla tarar; imzalar kodun kendisini tanımladığı için adres kaymasından
etkilenmez.

Sınıf alanı ofsetleri (m_iHealth, m_hPlayerPawn ...) şema sisteminden gelir.
Bu alanlar güncellemelerde çok daha seyrek kayar; yine de her açılışta
çalışan oyundaki şema sisteminden okunup doğrulanır, okunamazsa cs2-dumper'ın
yayımladığı son şema (fallback) kullanılır.
"""

from __future__ import annotations

import struct
from typing import Dict, Optional

import cs2_pattern
from cs2_memory import Process

# ---------------------------------------------------------------------------
# Global offset imzaları — kaynak: a2x/cs2-dumper src/analysis/offsets.rs
# (2026-12-08 tarihli). Değerler, "'" işaretinin kaydettiği hedeftir.
# ---------------------------------------------------------------------------
CLIENT_PATTERNS: Dict[str, str] = {
    "dwCSGOInput": "488905${'} 0f57c0 0f1105",
    "dwEntityList": "48890d${'} e9${} cc",
    "dwGameEntitySystem": "488b1d${'} 48891d[4] 4c63b3",
    "dwGameRules": "f6c1010f85${} 4c8b05${'} 4d85",
    "dwGlobalVars": "488915${'} 488942",
    "dwGlowManager": "488b05${'} c3 cccccccccccccccc 8b41",
    "dwLocalPlayerController": "488b05${'} 4189be",
    "dwPlantedC4": "488b05${'} 4532c0 4885c0 74? 443880",
    "dwPrediction": "488d05${'} c3 cccccccccccccccc 405356 4154",
    "dwSensitivity": "488d0d${[8]'} 0f57c9 0f28f0 f30f2ad7 f30f2acd f30f5ed1",
    "dwServerConfirmedReservation": "488905${'} e8${} 4885db",
    "dwViewMatrix": "488d0d${'} 48c1e006",
    "dwViewRender": "488905${'} 488bc8 4885c0",
    "dwWeaponC4": "488b15${'} 488b5c24? ffc0 8905${} 488bc6 488934ea 80be",
}

# Bu iki offset doğrudan değil, başka bir offsete eklenen farkla bulunur:
#   dwViewAngles     = dwCSGOInput + u4  (f2420f108428u4 kalıbından)
#   dwLocalPlayerPawn = dwPrediction + u4 (4c39b6u4 74? 4488be kalıbından)
DVIEWANGLES_PATTERN = "f2420f108428u4"
DLOCALPLAYERPAWN_PATTERN = "4c39b6u4 74? 4488be"

# Kaynak: cs2-dumper offsets.rs sabitleri
DW_SENSITIVITY_SENSITIVITY = 0x58
DW_GAMEENTITYSYSTEM_HIGHEST_ENTITY_INDEX = 0x2120

# ---------------------------------------------------------------------------
# Entity listesi yapısı (cs2-dumper / 2026 projeleriyle doğrulandı)
# ---------------------------------------------------------------------------
ENTITY_LIST_CHUNK_ARRAY = 0x10   # entity_list + 0x10 + 8*(index>>9) -> chunk ptr
ENTITY_LIST_CHUNK_SHIFT = 9      # 512 giriş / parça
ENTITY_LIST_CHUNK_MASK = 0x1FF
ENTITY_SLOT_STRIDE = 0x70        # 2026 kişisel doğrulama: 0x70 (112) bayt
ENTITY_HANDLE_INDEX_MASK = 0x7FFF

# ---------------------------------------------------------------------------
# Sınıf alanı offsetleri — cs2-dumper client_dll.json (2026-12-08) ve
# 24 Aralık 2026'da build 14202 çalışan şemadan birebir doğrulandı.
# ---------------------------------------------------------------------------
FIELD_DEFAULTS: Dict[str, int] = {
    # C_BaseEntity
    "m_iHealth": 0x34C,
    "m_iMaxHealth": 0x348,
    "m_iTeamNum": 0x3E7,
    "m_lifeState": 0x354,
    "m_pGameSceneNode": 0x330,
    "m_pCollision": 0x340,
    "m_fFlags": 0x3F4,
    # CGameSceneNode
    "m_vecAbsOrigin": 0xC8,
    "m_bDormant": 0x103,
    # C_BaseModelEntity
    "m_Glow": 0xDE8,
    # C_BasePlayerPawn (C_BaseEntity'den türetilen sınıf)
    "m_vOldOrigin": 0x14A4,
    # C_BaseModelEntity altında C_BaseEntity + model alanları: view offset
    "m_vecViewOffset": 0xF60,
    # C_CSPlayerPawn
    "m_angEyeAngles": 0x3630,
    "m_ArmorValue": 0x1F00,
    "m_iShotsFired": 0x1EE8,
    "m_entitySpottedState": 0x1EB8,
    "m_bIsScoped": 0x1ED0,
    "m_bIsDefusing": 0x1ED2,
    # EntitySpottedState_t (pawn + m_entitySpottedState içindeki alt alanlar)
    "m_bSpotted": 0x8,
    "m_bSpottedByMask": 0xC,
    # CBasePlayerController
    "m_iszPlayerName": 0x6FC,
    "m_hPawn": 0x6BC,
    # CCSPlayerController
    "m_hPlayerPawn": 0x92C,
    "m_sSanitizedPlayerName": 0x878,
    "m_bPawnIsAlive": 0x934,
    "m_iPawnHealth": 0x938,
    # CSkeletonInstance / CModelState
    "m_modelState": 0x140,
    "m_boneArray": 0x1C0,   # CSkeletonInstance + m_modelState(0x140) + 0x80
    "m_vecMins": 0x40,      # CCollisionProperty
    "m_vecMaxs": 0x4C,      # CCollisionProperty
    # C_PlantedC4
    "m_flC4Blow": 0x12B8,
    "m_flTimerLength": 0x12C0,
    "m_bHasExploded": 0x12BD,
    "m_bBeingDefused": 0x12C4,
    "m_flDefuseLength": 0x12D4,
    "m_flDefuseCountDown": 0x12D8,
    "m_bBombDefused": 0x12DC,
    "m_hBombDefuser": 0x12E0,
    "m_bBombTicking": 0x1288,
    "m_nBombSite": 0x128C,
    # Silah servisleri (C_BasePlayerPawn::m_pWeaponServices -> CPlayer_WeaponServices)
    "m_pWeaponServices": 0x12F0,
    "m_hMyWeapons": 0x48,
    "m_hActiveWeapon": 0x60,
    # C_EconEntity -> C_AttributeContainer -> C_EconItemView (silah item türü; C4 = 49)
    "m_AttributeManager": 0x1290,
    "m_Item": 0x50,
    "m_iItemDefinitionIndex": 0x1BA,
    # C_BaseEntity
    "m_hOwnerEntity": 0x520,
}

# CS2 item tanım indeksleri
ITEM_DEF_C4 = 49


BONE_STRIDE = 32
BONE_HEAD = 7
BONE_NECK = 6

# Aynı adlı alan birden fazla sınıfta bulunur (ör. m_entitySpottedState: C_C4 0x1f78,
# C_CSPlayerPawn 0x1eb8). Şema taramasında bu tablodaki sınıf adları tercih edilir;
# listede sınıf adı yoksa ilk görülen değer kullanılır.
FIELD_CLASS_PRIORITY: Dict[str, tuple] = {
    "m_entitySpottedState": ("C_CSPlayerPawn",),
    "m_bIsDefusing": ("C_CSPlayerPawn",),
    "m_bIsScoped": ("C_CSPlayerPawn",),
    "m_ArmorValue": ("C_CSPlayerPawn",),
    "m_angEyeAngles": ("C_CSPlayerPawn",),
    "m_iHealth": ("C_BaseEntity",),
    "m_iMaxHealth": ("C_BaseEntity",),
    "m_iTeamNum": ("C_BaseEntity",),
    "m_lifeState": ("C_BaseEntity",),
    "m_pGameSceneNode": ("C_BaseEntity",),
    "m_pCollision": ("C_BaseEntity",),
    "m_fFlags": ("C_BaseEntity",),
    "m_vecAbsOrigin": ("CGameSceneNode",),
    "m_bDormant": ("CGameSceneNode",),
    "m_vOldOrigin": ("C_BasePlayerPawn",),
    "m_vecViewOffset": ("C_BaseModelEntity",),
    "m_iszPlayerName": ("CBasePlayerController",),
    "m_hPawn": ("CBasePlayerController",),
    "m_hPlayerPawn": ("CCSPlayerController",),
    "m_sSanitizedPlayerName": ("CCSPlayerController",),
    "m_bPawnIsAlive": ("CCSPlayerController",),
    "m_iPawnHealth": ("CCSPlayerController",),
    "m_modelState": ("CSkeletonInstance",),
    "m_vecMins": ("CCollisionProperty",),
    "m_vecMaxs": ("CCollisionProperty",),
    "m_bSpotted": ("EntitySpottedState_t",),
    "m_bSpottedByMask": ("EntitySpottedState_t",),
    "m_flC4Blow": ("C_PlantedC4",),
    "m_flTimerLength": ("C_PlantedC4",),
    "m_bHasExploded": ("C_PlantedC4",),
    "m_bBeingDefused": ("C_PlantedC4",),
    "m_flDefuseLength": ("C_PlantedC4",),
    "m_flDefuseCountDown": ("C_PlantedC4",),
    "m_bBombDefused": ("C_PlantedC4",),
    "m_hBombDefuser": ("C_PlantedC4",),
    "m_bBombTicking": ("C_PlantedC4",),
    "m_nBombSite": ("C_PlantedC4",),
    "m_pWeaponServices": ("C_BasePlayerPawn",),
    "m_hMyWeapons": ("CPlayer_WeaponServices",),
    "m_hActiveWeapon": ("CPlayer_WeaponServices",),
    "m_AttributeManager": ("C_EconEntity",),
    "m_Item": ("C_AttributeContainer",),
    "m_iItemDefinitionIndex": ("C_EconItemView",),
    "m_hOwnerEntity": ("C_BaseEntity",),
}

# Yer çekimi / ölçek: CS2 birimleri kaynak motoru inç birimleridir (0.01905 m).
UNIT_TO_METRE = 0.01905


class Offsets:
    """Çalışma anında bulunmuş offsetler ve alan ofsetleri."""

    def __init__(self):
        self.globals: Dict[str, int] = {}
        self.fields: Dict[str, int] = dict(FIELD_DEFAULTS)
        self.build_number: int = 0
        self.warnings: list[str] = []
        self.image: Optional[cs2_pattern.Image] = None

    def g(self, name: str) -> int:
        return self.globals.get(name, 0)

    def f(self, name: str) -> int:
        return self.fields.get(name, FIELD_DEFAULTS.get(name, 0))


def _read_mapped_image(proc: Process, mod) -> Optional[cs2_pattern.Image]:
    """Çalışan süreçteki DLL imajını RVA düzeninde okur ve Image nesnesine sarar.

    PE başlığından SizeOfImage alınıp süreç belleğinden okunur. Bu sayede
    imzalar gerçek çalışan koda göre taranır.
    """
    hdr = proc.read_exact(mod.base, 0x1000)
    if not hdr or hdr[:2] != b"MZ":
        return None
    pe = struct.unpack_from("<I", hdr, 0x3C)[0]
    if pe + 0x100 > len(hdr):
        return None
    size_of_image = struct.unpack_from("<I", hdr, pe + 24 + 56)[0]
    if not (0x10000 <= size_of_image <= 0x8000000):
        return None
    raw = proc.read(mod.base, size_of_image)
    if raw is None:
        return None
    return cs2_pattern.Image(raw, mapped=True)


def _scan_image(img: cs2_pattern.Image, pattern: str) -> Optional[int]:
    """Pelite finds_code gibi: benzersiz eşleşmenin save[1] değerini döndürür."""
    res = cs2_pattern.find_unique(img, pattern)
    if res is None:
        return None
    _, save = res
    return save[1] if len(save) > 1 else None


def _scan_callback_diff(img: cs2_pattern.Image, pattern: str) -> Optional[int]:
    """Callback'li imzalar için: ilk eşleşmedeki u4 değerini (save[1]) döndürür."""
    res = cs2_pattern.find_first(img, pattern)
    if res is None:
        return None
    _, save = res
    return save[1] if len(save) > 1 else None


def resolve_globals(proc: Process, offs: Offsets, log=print) -> bool:
    """client.dll imajını tarayıp tüm global offsetleri doldurur."""
    client = proc.module("client.dll")
    if client is None:
        offs.warnings.append("client.dll bulunamadı")
        return False
    img = _read_mapped_image(proc, client)
    if img is None:
        offs.warnings.append("client.dll imajı okunamadı")
        return False
    offs.image = img

    found = 0
    for name, pat in CLIENT_PATTERNS.items():
        try:
            val = _scan_image(img, pat)
        except Exception as e:  # imza bozulursa diğerleri devam etsin
            offs.warnings.append(f"{name}: tarama hatası ({e})")
            continue
        if val is None:
            offs.warnings.append(f"{name}: imza bulunamadı ya da benzersiz değil")
            continue
        offs.globals[name] = val
        found += 1

    if "dwCSGOInput" in offs.globals:
        diff = _scan_callback_diff(img, DVIEWANGLES_PATTERN)
        if diff is not None:
            offs.globals["dwViewAngles"] = offs.globals["dwCSGOInput"] + diff
        else:
            offs.warnings.append("dwViewAngles: callback imzası bulunamadı")
    if "dwPrediction" in offs.globals:
        diff = _scan_callback_diff(img, DLOCALPLAYERPAWN_PATTERN)
        if diff is not None:
            offs.globals["dwLocalPlayerPawn"] = offs.globals["dwPrediction"] + diff
        else:
            offs.warnings.append("dwLocalPlayerPawn: callback imzası bulunamadı")

    offs.globals["dwSensitivity_sensitivity"] = DW_SENSITIVITY_SENSITIVITY
    offs.globals["dwGameEntitySystem_highestEntityIndex"] = DW_GAMEENTITYSYSTEM_HIGHEST_ENTITY_INDEX

    # engine2.dll: build numarası (bilgi amaçlı)
    eng = proc.module("engine2.dll")
    if eng is not None:
        try:
            engimg = _read_mapped_image(proc, eng)
            if engimg is not None:
                res = cs2_pattern.find_first(engimg, "8905${'} 488d0d${} ff15${} 488b0d")
                if res is not None:
                    offs.globals["dwBuildNumber"] = res[1][1]
                    offs.build_number = proc.u32(eng.base + res[1][1])
        except Exception:
            pass

    log(f"[offset] {found}/{len(CLIENT_PATTERNS)} imza bulundu"
        + (f", build {offs.build_number}" if offs.build_number else ""))
    for w in offs.warnings:
        log(f"[offset] UYARI: {w}")
    return found >= 10


def _try_resolve_fields_from_schema(proc: Process, offs: Offsets) -> int:
    """Çalışan oyundaki şema sisteminden client.dll alan ofsetlerini okur.

    schemasystem.dll içindeki SchemaSystem -> type_scopes -> client.dll kapsamı
    -> class_bindings (UtlTsHash) taranır. Başarıyla okunan alan sayısını döndürür.
    """
    schema_mod = proc.module("schemasystem.dll")
    if schema_mod is None:
        return 0
    simg = _read_mapped_image(proc, schema_mod)
    if simg is None:
        return 0
    res = cs2_pattern.find_unique(simg, "4c8d35${'} 0f2845")
    if res is None:
        return 0
    sx = schema_mod.base + res[1][1]
    count = proc.i32(sx + 0x190)
    vec = proc.u64(sx + 0x198)
    if not (0 < count < 64) or not vec:
        return 0

    client_scope = 0
    for i in range(count):
        sc = proc.u64(vec + i * 8)
        if sc and proc.cstr(sc + 8, 32) == "client.dll":
            client_scope = sc
            break
    if not client_scope:
        return 0

    buckets = client_scope + 0x560 + 0x60
    want = set(FIELD_DEFAULTS.keys())
    found_fields: Dict[str, int] = {}
    found_class: Dict[str, str] = {}

    for b in range(256):
        node = proc.u64(buckets + b * 24 + 0x10)
        guard = 0
        while node and guard < 4000:
            guard += 1
            data = proc.u64(node + 0x10)
            if data:
                cname = proc.cstr(proc.u64(data + 8), 64)
                fcount = proc.u16(data + 0x24)
                fptr = proc.u64(data + 0x30)
                if fptr and 0 < fcount < 2000:
                    # yalnızca ihtiyacımız olan alan adları için oku; her alan 32 bayt
                    for fi in range(fcount):
                        f = fptr + fi * 32
                        fname = proc.cstr(proc.u64(f), 48)
                        if fname not in want:
                            continue
                        val = proc.i32(f + 0x10)
                        if val <= 0:
                            continue
                        prev_cls = found_class.get(fname)
                        pref = FIELD_CLASS_PRIORITY.get(fname)
                        if fname not in found_fields:
                            found_fields[fname] = val
                            found_class[fname] = cname
                        elif pref and prev_cls not in pref and cname in pref:
                            found_fields[fname] = val
                            found_class[fname] = cname
            node = proc.u64(node + 8)

    if not found_fields:
        return 0
    # Şema okundu: alanları tazele (yalnızca bulunanları; kalanlar varsayılan kalır)
    offs.fields.update({k: v for k, v in found_fields.items() if v > 0})
    return len(found_fields)


def load(proc: Process, log=print) -> Offsets:
    """Offsetleri çalışan oyundan bul. Hem global hem alan ofsetlerini doldurur."""
    offs = Offsets()
    resolve_globals(proc, offs, log=log)
    n = _try_resolve_fields_from_schema(proc, offs)
    if n:
        log(f"[offset] şemadan {n} alan doğrulandı (build {offs.build_number or '?'})")
    else:
        log("[offset] şema okunamadı; cs2-dumper alan offsetleri kullanılıyor")
        if "dwLocalPlayerController" not in offs.globals or "dwEntityList" not in offs.globals:
            offs.warnings.append("kritik global offsetler eksik")
    return offs
