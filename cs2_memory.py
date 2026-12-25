"""cs2_memory.py — Windows cs2.exe sürecini okumak için ince bir ctypes sarmalayıcı.

Ek paket gerektirmez (pymem vb. yok). Yalnızca okuma yapar; oyunun belleğine
hiçbir şey yazmaz.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import struct
from dataclasses import dataclass
from typing import Dict, List, Optional

k32 = ctypes.WinDLL("kernel32", use_last_error=True)

PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_OPERATION = 0x0008
PROCESS_QUERY_INFORMATION = 0x0400
TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

k32.ReadProcessMemory.argtypes = [
    wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)
]
k32.ReadProcessMemory.restype = wt.BOOL
k32.WriteProcessMemory.argtypes = [
    wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)
]
k32.WriteProcessMemory.restype = wt.BOOL
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.OpenProcess.restype = wt.HANDLE
k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
k32.GetExitCodeProcess.restype = wt.BOOL
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.CloseHandle.restype = wt.BOOL
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("th32ModuleID", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("GlblcntUsage", wt.DWORD),
        ("ProccntUsage", wt.DWORD),
        ("modBaseAddr", ctypes.c_void_p),
        ("modBaseSize", wt.DWORD),
        ("hModule", wt.HMODULE),
        ("szModule", wt.WCHAR * 256),
        ("szExePath", wt.WCHAR * 260),
    ]


k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Module32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(MODULEENTRY32W)]
k32.Module32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(MODULEENTRY32W)]


@dataclass
class Module:
    name: str
    base: int
    size: int
    path: str


def find_pid(exe_name: str = "cs2.exe") -> Optional[int]:
    """Çalışan süreç listesinden adı eşleşen ilk sürecin kimliğini döndürür."""
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE_VALUE:
        return None
    pe = PROCESSENTRY32W()
    pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    pid = None
    if k32.Process32FirstW(snap, ctypes.byref(pe)):
        while True:
            if pe.szExeFile.lower() == exe_name.lower():
                pid = int(pe.th32ProcessID)
                break
            if not k32.Process32NextW(snap, ctypes.byref(pe)):
                break
    k32.CloseHandle(snap)
    return pid


class Process:
    """cs2.exe için okuma arayüzü. Tüm okumalar başarısız olursa None/0 döner."""

    def __init__(self, pid: int, write: bool = True):
        self.pid = pid
        access = PROCESS_VM_READ | PROCESS_QUERY_INFORMATION
        if write:
            access |= PROCESS_VM_WRITE | PROCESS_VM_OPERATION
        self.handle = k32.OpenProcess(access, False, pid)
        self.writable = bool(self.handle) and write
        if not self.handle and write:
            # yazma izni yoksa (ör. yükseltilmiş oyun) salt okumayla dene
            self.handle = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
            self.writable = False
        if not self.handle:
            raise OSError(f"OpenProcess başarısız (pid={pid}, hata={ctypes.get_last_error()})")
        self.modules: Dict[str, Module] = {}
        self.refresh_modules()

    def alive(self) -> bool:
        """Süreç hâlâ çalışıyor mu? (kapatılmış ya da sonlanmış süreçte False)"""
        if not self.handle:
            return False
        code = wt.DWORD(0)
        if not k32.GetExitCodeProcess(self.handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE

    def close(self):
        if self.handle:
            k32.CloseHandle(self.handle)
            self.handle = 0

    @classmethod
    def attach(cls, exe_name: str = "cs2.exe") -> Optional["Process"]:
        pid = find_pid(exe_name)
        if pid is None:
            return None
        try:
            return cls(pid)
        except OSError:
            return None

    def refresh_modules(self) -> bool:
        snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, self.pid)
        if snap == INVALID_HANDLE_VALUE:
            return False
        me = MODULEENTRY32W()
        me.dwSize = ctypes.sizeof(MODULEENTRY32W)
        mods: Dict[str, Module] = {}
        if k32.Module32FirstW(snap, ctypes.byref(me)):
            while True:
                mods[me.szModule.lower()] = Module(
                    me.szModule, int(me.modBaseAddr or 0), int(me.modBaseSize), me.szExePath
                )
                if not k32.Module32NextW(snap, ctypes.byref(me)):
                    break
        k32.CloseHandle(snap)
        self.modules = mods
        return bool(mods)

    def module(self, name: str) -> Optional[Module]:
        return self.modules.get(name.lower())

    # ---- düşük seviye okumalar ----

    def read(self, addr: int, size: int) -> Optional[bytes]:
        if not addr or size <= 0:
            return None
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t(0)
        ok = k32.ReadProcessMemory(self.handle, ctypes.c_void_p(addr), buf, size, ctypes.byref(got))
        if not ok:
            return None
        return buf.raw[:got.value]

    def write(self, addr: int, data: bytes) -> bool:
        """Süreç belleğine bayt yazar (glow alanları için)."""
        if not addr or not data or not self.writable:
            return False
        got = ctypes.c_size_t(0)
        ok = k32.WriteProcessMemory(self.handle, ctypes.c_void_p(addr), data, len(data), ctypes.byref(got))
        return bool(ok) and got.value == len(data)

    def read_exact(self, addr: int, size: int) -> Optional[bytes]:
        """Parça parça okur; kısa okumada None döner."""
        out = bytearray()
        left = size
        cur = addr
        while left > 0:
            n = min(left, 1 << 22)
            b = self.read(cur, n)
            if b is None or len(b) != n:
                return None
            out += b
            cur += n
            left -= n
        return bytes(out)

    def u8(self, addr: int) -> int:
        b = self.read(addr, 1)
        return b[0] if b else 0

    def u16(self, addr: int) -> int:
        b = self.read(addr, 2)
        return struct.unpack("<H", b)[0] if b else 0

    def u32(self, addr: int) -> int:
        b = self.read(addr, 4)
        return struct.unpack("<I", b)[0] if b else 0

    def i32(self, addr: int) -> int:
        b = self.read(addr, 4)
        return struct.unpack("<i", b)[0] if b else 0

    def f32(self, addr: int) -> float:
        b = self.read(addr, 4)
        return struct.unpack("<f", b)[0] if b else 0.0

    def u64(self, addr: int) -> int:
        b = self.read(addr, 8)
        return struct.unpack("<Q", b)[0] if b else 0

    def cstr(self, addr: int, max_len: int = 64) -> str:
        b = self.read(addr, max_len)
        if not b:
            return ""
        raw = b.split(b"\0")[0]
        try:
            return raw.decode("utf-8", "replace").strip()
        except Exception:
            return ""

    def vec3(self, addr: int):
        b = self.read(addr, 12)
        if not b:
            return None
        return struct.unpack("<3f", b)

    def floats(self, addr: int, count: int) -> Optional[List[float]]:
        b = self.read(addr, 4 * count)
        if not b or len(b) != 4 * count:
            return None
        return list(struct.unpack(f"<{count}f", b))
