"""cs2_pattern.py — CS2 DLL'lerindeki imzaları (pattern) tarayıp global offsetleri bulur.

cs2-dumper (a2x) projesinin pelite tabanlı pattern motorunun sade Python uyarlaması.
Pattern sözdizimi (pelite 0.10):

  "48 89 05"      sabit baytlar
  "?"             bir bayt atla
  "[4]"           4 bayt atla
  "[3-40]"        3..40 bayt arası esnek atlama (önce en kısası denenir)
  "'"             o anki adresi kaydet (save dizisi)
  "%" / "$" / "*" 1 baytlık / 4 baytlık göreli atlama / mutlak işaretçi takip et
  "{ ... }"       atlamayı takip ettikten sonra parantez içindeki imzayı ara, sonra geri dön
  "u4"            işaretsiz 4 bayt oku (save'e yaz)
  "@n"            hizalamayı kontrol et (2^n)

Kritik ayrıntı: "48 89 0d <disp32>" gibi bir talimatta "$" atlaması, "displacement"
alanının BAŞINDAN başlayıp hedefe gider. Yani "'" ile kaydedilen adres global
değişkenin kendisidir (displacement'ın kendisi değil). cs2-dumper da bu değeri
doğrudan kullanır.
"""

from __future__ import annotations

import struct
from typing import List, Optional, Tuple

Atom = Tuple[str, int]
# Atom türleri: B=bayt, ?=atla, S=save, P=push, O=pop, J1/J4=atlama, PTR=işaretçi,
#                MANY=esnek arama, R=menzil uzatma, U4=oku, ALIGN=hizalama


def parse(pattern: str) -> List[Atom]:
    """Pattern metnini atom listesine çevirir."""
    out: List[Atom] = [('S', 0)]
    save = 1
    i = 0
    n = len(pattern)
    subs: List[dict] = []
    depth = 0
    while i < n:
        c = pattern[i]
        if c in ' \n\r\t':
            i += 1
            continue
        if c == '%':
            out.append(('J1', 0)); i += 1; continue
        if c == '$':
            out.append(('J4', 0)); i += 1; continue
        if c == '*':
            out.append(('PTR', 0)); i += 1; continue
        if c == '{':
            depth += 1
            last_t = out[-1][0]
            if last_t == 'J1':
                out[-1] = ('P', 1); out.append(('J1', 0))
            elif last_t == 'J4':
                out[-1] = ('P', 4); out.append(('J4', 0))
            elif last_t == 'PTR':
                out[-1] = ('P', 0); out.append(('PTR', 0))
            else:
                raise ValueError("'{' bir atlama işaretinden sonra gelmeli")
            i += 1; continue
        if c == '}':
            if depth <= 0:
                raise ValueError("eşleşmeyen '}'")
            depth -= 1
            out.append(('O', 0)); i += 1; continue
        if c == '(':
            subs.append({'case': len(out), 'brks': [], 'save': save, 'save_next': 0, 'depth': depth})
            out.append(('CASE', 0)); i += 1; continue
        if c == '|':
            if not subs:
                raise ValueError("'|' için '(' yok")
            sub = subs[-1]
            sub['save_next'] = max(sub['save_next'], save)
            save = sub['save']; depth = sub['depth']
            sub['brks'].append(len(out))
            out.append(('BREAK', 0))
            out[sub['case']] = ('CASE', len(out) - sub['case'] - 1)
            sub['case'] = len(out)
            out.append(('CASE', 0)); i += 1; continue
        if c == ')':
            if not subs:
                raise ValueError("eşleşmeyen ')'")
            sub = subs.pop()
            save = max(sub['save_next'], save)
            depth = sub['depth']
            out[sub['case']] = ('NOP', 0)
            for brk in sub['brks']:
                out[brk] = ('BREAK', len(out) - brk - 1)
            i += 1; continue
        if c == '[':
            i += 1
            lo = 0
            while i < n and pattern[i].isdigit():
                lo = lo * 10 + int(pattern[i]); i += 1
            if i < n and pattern[i] == '-':
                i += 1
                hi = 0
                while i < n and pattern[i].isdigit():
                    hi = hi * 10 + int(pattern[i]); i += 1
                if i >= n or pattern[i] != ']':
                    raise ValueError("[..] kapanmadı")
                i += 1
                if hi <= lo:
                    raise ValueError("[a-b]: b > a olmalı")
                if lo:
                    if lo >= 256:
                        out.append(('R', lo >> 8))
                    out.append(('?', lo & 0xFF))
                if hi - lo >= 256:
                    out.append(('R', (hi - lo) >> 8))
                out.append(('MANY', (hi - lo) & 0xFF))
            else:
                if i >= n or pattern[i] != ']':
                    raise ValueError("[..] kapanmadı")
                i += 1
                if lo:
                    if lo >= 256:
                        out.append(('R', lo >> 8))
                    out.append(('?', lo & 0xFF))
            continue
        if c in '0123456789abcdefABCDEF':
            if i + 1 >= n or pattern[i + 1] not in '0123456789abcdefABCDEF':
                raise ValueError(f"eksik onaltılık bayt: {pattern[i:i+2]!r}")
            out.append(('B', int(pattern[i:i + 2], 16)))
            i += 2; continue
        if c == "'":
            out.append(('S', save)); save += 1; i += 1; continue
        if c == '?':
            if out and out[-1][0] == '?' and out[-1][1] < 255:
                out[-1] = ('?', out[-1][1] + 1)
            else:
                out.append(('?', 1))
            i += 1; continue
        if c == '@':
            i += 1
            if i >= n:
                raise ValueError("@ sonrası hizalama değeri yok")
            op = pattern[i]; i += 1
            if op.isdigit():
                v = int(op)
            elif op.isupper():
                v = 10 + ord(op) - ord('A')
            else:
                v = 10 + ord(op) - ord('a')
            out.append(('ALIGN', v)); continue
        if c in 'ui':
            if i + 1 >= n:
                raise ValueError("u/i sonrası boyut yok")
            size = pattern[i + 1]; i += 2
            if size not in '124':
                raise ValueError("okuma boyutu 1, 2 ya da 4 olmalı")
            out.append(('U' + size, save)); save += 1; continue
        raise ValueError(f"bilinmeyen karakter {c!r} @ {i}")
    if depth != 0 or subs:
        raise ValueError("parantez/süslü parantez dengesiz")
    return out


def save_len(atoms: List[Atom]) -> int:
    m = 0
    for t, v in atoms:
        if t in ('S', 'U1', 'U2', 'U4'):
            m = max(m, v + 1)
    return m


class Image:
    """PE dosyasını (ya da belleğe yüklenmiş görüntüsünü) RVA düzeninde erişilebilir yapar."""

    def __init__(self, data: bytes, mapped: bool = False):
        """mapped=True: veri zaten sanal (RVA) düzeninde (ör. canlı süreç belleği)."""
        original = data
        pe = struct.unpack_from('<I', data, 0x3C)[0]
        nsec = struct.unpack_from('<H', data, pe + 6)[0]
        opt_size = struct.unpack_from('<H', data, pe + 20)[0]
        oh = pe + 24
        if struct.unpack_from('<H', data, oh)[0] != 0x20B:
            raise ValueError("64-bit PE bekleniyordu")
        self.image_base = struct.unpack_from('<Q', data, oh + 24)[0]
        self.size_of_image = struct.unpack_from('<I', data, oh + 56)[0]
        self.size_of_headers = struct.unpack_from('<I', data, oh + 60)[0]
        self.base_of_code = struct.unpack_from('<I', data, oh + 20)[0]
        self.size_of_code = struct.unpack_from('<I', data, oh + 4)[0]

        if mapped:
            self.img = bytearray(data[:self.size_of_image])
        else:
            self.img = bytearray(self.size_of_image)
            hdr = min(self.size_of_headers, len(data))
            self.img[:hdr] = data[:hdr]
            sec = oh + opt_size
            for idx in range(nsec):
                o = sec + idx * 40
                vsize, vaddr, rsize, raddr = struct.unpack_from('<IIII', data, o + 8)
                n = min(rsize, self.size_of_image - vaddr)
                if n > 0 and raddr + n <= len(original):
                    self.img[vaddr:vaddr + n] = original[raddr:raddr + n]

    def read(self, rva: int, n: int) -> Optional[bytes]:
        if rva < 0 or rva + n > len(self.img):
            return None
        return bytes(self.img[rva:rva + n])

    def u8(self, rva: int) -> Optional[int]:
        b = self.read(rva, 1)
        return b[0] if b else None

    def u32(self, rva: int) -> Optional[int]:
        b = self.read(rva, 4)
        return struct.unpack('<I', b)[0] if b else None

    def i32(self, rva: int) -> Optional[int]:
        b = self.read(rva, 4)
        return struct.unpack('<i', b)[0] if b else None

    def u64(self, rva: int) -> Optional[int]:
        b = self.read(rva, 8)
        return struct.unpack('<Q', b)[0] if b else None

    def ptr(self, rva: int) -> Optional[int]:
        """Mutlak işaretçiyi (VA) RVA'ya çevirir."""
        va = self.u64(rva)
        if va is None or va < self.image_base:
            return None
        r = va - self.image_base
        return r if r < self.size_of_image else None

    def code_range(self) -> Tuple[int, int]:
        return self.base_of_code, self.base_of_code + self.size_of_code


def _exec_at(img: Image, cursor: int, atoms: List[Atom], save: List[int], pc: int = 0) -> bool:
    """Pelite Exec::exec uyarlaması; başarılıysa True, save dizisini doldurur."""
    mask = 0xFF
    ext = 0
    stack: List[int] = []
    n = len(atoms)
    while pc < n:
        t, v = atoms[pc]
        pc += 1
        if t == 'B':
            b = img.u8(cursor)
            if b is None or (b & mask) != (v & mask):
                return False
            mask = 0xFF
            cursor += 1
        elif t == 'S':
            if v < len(save):
                save[v] = cursor
        elif t == 'P':
            skip = ext + v
            if skip == 0:
                skip = 8
            stack.append(cursor + skip)
            ext = 0
        elif t == 'O':
            if not stack:
                return True
            cursor = stack.pop()
        elif t == '?':
            skip = ext + v
            if skip == 0:
                skip = 8
            ext = 0
            cursor += skip
        elif t == 'R':
            ext = v * 256
        elif t == 'MANY':
            limit = ext + v
            ext = 0
            return _exec_many(img, cursor, atoms, save, pc, limit)
        elif t == 'J1':
            s = img.read(cursor, 1)
            if s is None:
                return False
            cursor = (cursor + struct.unpack('<b', s)[0] + 1) & 0xFFFFFFFF
        elif t == 'J4':
            s = img.read(cursor, 4)
            if s is None:
                return False
            cursor = (cursor + struct.unpack('<i', s)[0] + 4) & 0xFFFFFFFF
        elif t == 'PTR':
            r = img.ptr(cursor)
            if r is None:
                return False
            cursor = r
        elif t == 'U1':
            val = img.u8(cursor)
            if val is None:
                return False
            if v < len(save):
                save[v] = val
            cursor += 1
        elif t == 'U2':
            raw = img.read(cursor, 2)
            if raw is None:
                return False
            if v < len(save):
                save[v] = struct.unpack('<H', raw)[0]
            cursor += 2
        elif t == 'U4':
            val = img.u32(cursor)
            if val is None:
                return False
            if v < len(save):
                save[v] = val
            cursor += 4
        elif t == 'ALIGN':
            if cursor & ((1 << v) - 1):
                return False
        elif t in ('CASE', 'BREAK', 'NOP'):
            # Alt tercihli patternler (|) yalnızca bazı özel imzalarda kullanılır; cs2-dumper
            # imzalarının hiçbirisinde yok. Görülürse açık hata ver.
            raise NotImplementedError("alternatif (|) pattern desteklenmiyor")
        else:
            raise ValueError(t)
    return True


def _exec_many(img: Image, cursor: int, atoms: List[Atom], save: List[int], pc: int, limit: int) -> bool:
    """[a-b] esnek atlaması: takip eden atomları en fazla `limit` bayt ileride arar."""
    if limit == 0:
        limit = len(img.img) - cursor
    end = min(cursor + limit, len(img.img))
    peek = None
    for k in range(pc, len(atoms)):
        t, v = atoms[k]
        if t == 'B':
            peek = v
            break
        if t == 'S':
            continue
        break
    if peek is not None:
        pos = cursor
        while pos < end:
            idx = img.img.find(bytes((peek,)), pos, end)
            if idx < 0:
                break
            s = save[:]
            if _exec_at(img, idx, atoms, s, pc):
                save[:] = s
                return True
            pos = idx + 1
    else:
        for idx in range(cursor, end):
            s = save[:]
            if _exec_at(img, idx, atoms, s, pc):
                save[:] = s
                return True
    return False


def _first_match(img: Image, atoms: List[Atom], start: int, end: int):
    """İmzanın ilk eşleşmesini bulur: (rva, save) ya da None."""
    qs = []
    for t, v in atoms:
        if t == 'B':
            if len(qs) >= 16:
                break
            qs.append(v)
        elif t == 'S' or t == 'ALIGN':
            continue
        else:
            break
    prefix = bytes(qs)
    buf = img.img
    pos = start
    while pos < end:
        if prefix:
            idx = buf.find(prefix, pos, end)
            if idx < 0:
                return None
            cand = idx
        else:
            cand = pos
        s = [0] * max(save_len(atoms), 16)
        if _exec_at(img, cand, atoms, s, 0):
            return cand, s
        pos = cand + 1
    return None


def find_unique(img: Image, pattern: str):
    """Pelite `finds_code` gibi: yalnızca tam olarak bir eşleşme varsa (rva, save) döner."""
    atoms = parse(pattern)
    start, end = img.code_range()
    first = _first_match(img, atoms, start, end)
    if first is None:
        return None
    if _first_match(img, atoms, first[0] + 1, end) is not None:
        return None
    return first


def find_first(img: Image, pattern: str):
    """İlk eşleşmeyi döndürür (benzersizlik aranmaz)."""
    atoms = parse(pattern)
    start, end = img.code_range()
    return _first_match(img, atoms, start, end)
