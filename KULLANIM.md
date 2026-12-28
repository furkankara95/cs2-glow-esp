# CS2 Glow ESP + Aimbot — Kullanım Kılavuzu

**Sürüm:** 2.3 · **Tarih:** 29 Aralık 2026
**Oyun sürümü:** CS2 1.42.0.2 (build 14202, 16 Aralık 2026) ile test edildi

Bu program CS2'deki oyuncuları **duvar arkasında da görünen parlak siluetler**
olarak gösterir; ayrıca gövdesinin içine **can sayısı** ve bomba taşıyan
oyuncuya **küçük kırmızı nokta** koyar. **X** tuşu basılı tutulunca
**salt-okuma aimbot** çalışır: görüş açısına en yakın **kendi gördüğün** (görünür)
ve **yakın** düşmanın kafasına doğru fare yumuşakça çekilir. Duvar arkasındaki
düşmanlar (takım arkadaşının gördüğü) hedef olmaz.

![Glow örneği](ekran-goruntusu.png)

---

## 1. Ne görüyorsun?

- Düşman oyuncuların gövdesi **beyaz-mavi parlak siluet** olarak görünür —
  duvarın arkasındaysa duvardan da geçer.
- Her düşmanın **gövdesinin ortasında** küçük **can sayısı** yazar (ör. `100`).
- **C4 taşıyan** oyuncunun göğsünde **küçük kırmızı nokta** belirir.
- Takım arkadaşları varsayılan olarak parlamaz (istersen açabilirsin).
- Öldüğünde / izleyici modunda da düşmanlar parlamaya devam eder.
- **X basılıyken** nişan, görüş alanındaki en yakın düşmanın kafasına yumuşakça
  çekilir (bırakınca eski yerinde kalır).

---

## 2. Kurulum

### Gerekenler

- Windows 10/11 (64-bit)
- Python 3.10 veya üzeri — **ek paket gerekmez** (yalnızca standart kütüphane)
- Çalışan Counter-Strike 2

Kontrol: `python --version` (yoksa: https://www.python.org/downloads/ — kurarken
"Add python.exe to PATH" seçili olsun).

### Dosyalar

```
cs2-esp\
├─ main.py            ← programı başlatan dosya
├─ config.json        ← tüm ayarlar burada
├─ basla.bat          ← çift tıkla başlat (Windows)
├─ KULLANIM.md        ← bu kılavuz
├─ cs2_pattern.py     ← imza (pattern) tarayıcı
├─ cs2_memory.py      ← süreç bellek okuma/yazma
├─ cs2_offsets.py     ← offsetleri çalışan oyundan bulur
├─ cs2_game.py        ← oyuncu / takım / can / bomba okuma
├─ cs2_glow.py        ← glow alanına renk yazan arka plan iş parçacığı
├─ cs2_labels.py      ← can sayısı + bomba noktası için hafif saydam katman
└─ cs2_aimbot.py      ← salt-okuma aimbot (SendInput ile fare hareketi)
```

Kurulum adımı yok: klasörü istediğin yere kopyala, çalıştır.

---

## 3. Çalıştırma

1. **CS2'yi aç** ve bir haritaya gir. Program oyunu bekler; harita yüklenince
   parlama kendiliğinden başlar.
2. Programı başlat:
   - **Kolay yol:** `basla.bat` dosyasına çift tıkla (terminal penceresi açmaz).
   - **Terminal:** `cs2-esp` klasöründe `python main.py`
3. `cs2-esp\esp.log` dosyasına şunu yazmalı:

   ```
   CS2 Glow ESP başlatılıyor...
   [bağlantı] cs2.exe pid=12345
   [offset] 14/14 imza bulundu, build 14202
   [offset] şemadan 46 alan doğrulandı (build 14202)
   [aimbot] hazır — X basılı tutunca çalışır (fov 5.0°, yumuşatma 0.2)
   [hazır] offsetler çalışan oyundan doğrulandı
   [durum] glow AÇIK — HOME ile aç/kapa, F10 ile çık
   ```

> Program aynı anda **tek kopya** çalışır; ikinci kez başlatırsan yeni kopya
> kapanır ("zaten çalışan bir kopya var" yazar). Eski kopyayı kapatmak için
> `F10` ya da Görev Yöneticisi.

### Kısayollar (oyun içinde çalışır)

| Tuş | İşlev |
|---|---|
| **`X` (basılı tut)** | Aimbot'u etkinleştir — bırakınca durur |
| **`HOME`** | Glow + etiketleri **aç / kapat** (aynı tuş: bir basış kapatır, bir basış açar) |
| **`F10`** | Programdan çık |

Yani **oyun içinde kapatma tuşu da `HOME`**'dir. `esp.log`'a `[hotkey] glow+etiket KAPALI` / `AÇIK` yazılır.

İstediğin tuşu `config.json` içinden değiştirebilirsin (`aimbot_key`,
`hotkey_toggle`, `hotkey_quit`; F1–F12, INSERT, DELETE, HOME, END, PAGEUP,
PAGEDOWN, TAB, CAPSLOCK, harf/rakam ya da `MOUSE4`/`MOUSE5`).

> Program açıkken CS2'yi kapatıp yeniden açarsan 1 saniyede kendini yeniden
> bağlar; bir şey yapmana gerek yok.

---

## 4. Ayar dosyası (`config.json`)

Düzenle, programı yeniden başlat:

| Ayar | Varsayılan | Anlamı |
|---|---|---|
| `enabled` | `true` | Açılışta glow + etiketler açık mı |
| `glow_type` | `3` | `3` = duvar arkası + ekran vurgusu, `2` = yalnız dünya glow'u |
| `enemy_color` | `#e8f0ff` | Parlama rengi (hex). Örn. kırmızı `#ff3030`, yeşil `#40ff60` |
| `show_teammates` | `false` | Takım arkadaşları da parlasın mı (onlar hep mavi) |
| `show_only_visible` | `false` | `true` = yalnızca ekranda görünen (spotted) düşmanlar parlar |
| `max_distance_m` | `0` | Bu mesafeden uzaklar parlamaz (`0` = sınırsız) |
| `write_interval_ms` | `12` | Glow tazeleme aralığı (ms). Oyun alanı bazen ~16 ms'de sıfırlar; 12 ms güvenli |
| `read_interval_ms` | `50` | Oyuncu listesini okuma aralığı (ms) |
| `show_health_text` | `true` | Gövdenin içinde can sayısı |
| `show_bomb_carrier` | `true` | C4 taşıyana kırmızı nokta |
| `label_font_size` | `9` | Can sayısı yazı boyutu |
| `health_color` | `#f2f2f2` | Can sayısı rengi |
| `bomb_color` | `#ff3b3b` | Bomba noktası rengi |
| `hotkey_toggle` | `HOME` | Aç/kapa tuşu |
| `hotkey_quit` | `F10` | Çıkış tuşu |
| `aimbot_enabled` | `true` | Aimbot açık mı |
| `aimbot_key` | `X` | Basılı tutunca aimbot'u çalıştıran tuş |
| `aimbot_fov` | `5.0` | Hedef arama açısı (derece) |
| `aimbot_smooth` | `0.2` | Yumuşatma (0..1; küçük = yavaş/insansı, büyük = hızlı) |
| `aimbot_max_distance_m` | `60` | Mesafe sınırı (m), `0` = sınırsız |
| `aimbot_visible_only` | `true` | Yalnızca kendi gördüğün (görünür) düşmanlara kilitlen |
| `aimbot_prefer_close` | `true` | Yakın düşmanı tercih et (açı + mesafe birlikte) |
| `aimbot_max_speed` | `20` | Adım başına en fazla fare sayacı |
| `aimbot_deadzone_deg` | `0.12` | Bu açıdan yakınsa fare oynatılmaz (titremeyi önler) |
| `aimbot_interval_ms` | `8` | Aimbot güncelleme aralığı (ms) |

**Örnekler:**

```json
"enemy_color": "#ff3030"
```

```json
"show_teammates": true, "show_health_text": false
```

```json
"aimbot_fov": 3.0, "aimbot_smooth": 0.15
```

> JSON bozuksa program varsayılanlarla açılır ve `esp.log`'a uyarı yazar.

---

## 5. Nasıl çalışıyor? (kısa teknik özet)

1. `cs2.exe` sürecine bağlanır (yönetici hakkı gerekmez).
2. **Offset bulma:** CS2 her güncellemede `client.dll` içindeki global
   değişkenlerin yerini kaydırır. Program sabit sayı kullanmaz; cs2-dumper
   imzalarıyla **çalışan `client.dll`'i tarar** (bu makinede build 14202'de
   `dwEntityList` = 0x2714590 olarak doğrulandı).
3. **Alan offsetleri:** `schemasystem.dll` şemasından `m_Glow`, `m_iHealth`,
   `m_hPlayerPawn`, `m_pWeaponServices` gibi alanlar okunur; şema okunamazsa
   gömülü değerler kullanılır.
4. **Oyuncu listesi:** `dwEntityList` → parça tablosu (`+0x10`, `8*(index>>9)`) →
   `0x70` baytlık giriş → kontrolcü → `m_hPlayerPawn` → pawn.
5. **Glow:** her canlı düşman pawn'ının `CGlowProperty` alanına renk ve
   `m_iGlowType = 3` yazılır. Oyun bu alanı zaman zaman kendisi sıfırlar,
   bu yüzden yazıcı ~12 ms'de bir kontrol edip tazeler. Kapatınca (HOME)
   alanlar temizlenir, parlama kalkar.
   **Not:** `CGlowProperty` içindeki 0x14..0x2f arası oyunun kendi
   işaretçileridir; program oraya hiç dokunmaz (önceki sürüm buraya yazdığı
   için oyun çöküyordu).
6. **Etiketler:** can sayısı kafa ve ayak koordinatlarının ekran
   projeksiyonunun orta noktasına (gövde merkezi) çizilir. Bomba taşıyıcı,
   oyuncunun `m_hMyWeapons` listesinde `weapon_c4` (item tanım 49) aranarak
   bulunur.
7. **Aimbot (salt okuma):** `dwViewAngles` ve hedefin kafa kemiği okunur; görünürlük `m_bSpottedByMask` (bit = kontrolcü yuvası − 1) ile belirlenir, skor = açı hatası × (1 + mesafe/40) — yani yakın + görünür + nişana yakın hedef seçilir.
   açı farkı hesaplanır; farkın bir kısmı `SendInput(MOUSEEVENTF_MOVE)` ile
   fareye uygulanır. Duyarlılık `dwSensitivity` işaretçisinden okunur; döngü
   kapalı olduğu için (her adımda güncel açı yeniden okunur) katsayıdaki küçük
   sapmalar kendiliğinden düzelir. Oyun belleğine **hiçbir şey yazılmaz**.

---

## 6. Sorun giderme

| Belirti | Sebep / Çözüm |
|---|---|
| "cs2.exe bulunamadı" / bağlanmıyor | Önce CS2'yi başlat; program 1 sn'de bir dener. |
| Hiç parlama yok | 1) HOME'ye basıp açık olduğunu doğrula. 2) Oyunu **yönetici** olarak açtıysan programı da yönetici olarak başlat (yazma izni gerekir). 3) Haritada mı olduğuna bak. 4) `esp.log` dosyasına bak. |
| Tuş çalışmıyor | Aynı anda tek kopya olmalı; `esp.log`'da "zaten çalışan bir kopya" yazıyorsa eski kopyayı F10 ile kapat. |
| Aimbot hiç çekmiyor | FOV içinde **kendi gördüğün** düşman yoktur (duvar arkasındakiler sayılmaz). `aimbot_fov`'u büyüt ya da `aimbot_visible_only: false` yap (takım geneli görünürlük). |
| Aimbot duvar arkasına kilitleniyor | `aimbot_visible_only: true` olmalı. Görünürlük artık yerel oyuncunun kendi `m_bSpottedByMask` biti (slot−1) ile belirlenir. |
| Aimbot uzaktakini seçiyor | `aimbot_prefer_close: true` olmalı; `aimbot_max_distance_m` değerini düşür (ör. 40). |
| Aimbot çok hızlı | `aimbot_smooth` değerini küçült (ör. 0.12) ya da `aimbot_fov`'u düşür. |
| Aimbot çok yavaş kalıyor | `aimbot_smooth` → 0.3–0.4, `aimbot_max_speed` → 30. |
| Oyun kapanıp açılınca yok oldu | Program yeni sürece kendisi yeniden bağlanır (pid değişince). |
| Parlama bazen görünüp kayboluyor | `write_interval_ms` değerini `10` yap. |
| Program bir anda kapandı | Sebep `esp.log` dosyasına yazılır. |
| Takım arkadaşları da parlasın | `show_teammates: true` |
| Can yazısı/bomba noktası istemiyorum | `show_health_text: false`, `show_bomb_carrier: false` |
| Çok fazla parlıyor / mesafe fark etmiyor | `max_distance_m` değerini düşür (ör. 150). |
| Program yavaş / CPU yüksek | `write_interval_ms` → 20–30, `read_interval_ms` → 100. Normalde ~%2-4 CPU kullanır. |
| "şema okunamadı" uyarısı | Zararsız; gömülü alan offsetlerine düşer. |
| Rengi değiştirdim, olmadı | `enemy_color` hex olmalı (`#rrggbb`), yeniden başlat. |

---

## 7. Güvenlik ve dürüst notlar

- Glow için oyuncuların kendi `CGlowProperty` alanlarına renk **yazılır**;
  enjeksiyon, DLL, sürücü, hook yoktur. Oyunun kararlılığını etkilememesi için
  yalnızca ilgili alanlara yazılır.
- **Aimbot oyun belleğine yazmaz:** yalnızca okur ve fareyi `SendInput` ile
  oynatır; oyun bunu normal fare girdisi olarak görür.
- **VAC riski:** dışarıdan okuyan/yazan ESP'ler ve fare girdisi genellikle VAC
  ile tespit edilmez; ama **garanti yoktur**. Faceit/ESEA gibi üçüncü parti
  anti-cheat'lerde **çalıştırma**.
- Davranışsal tespitten kaçınmak için: `X`'i sadece gerektiğinde basılı tut,
  `aimbot_fov` 2–4°, `aimbot_smooth` 0.15–0.25, `aimbot_visible_only: true`.
- Hile kullanmak oyun kuralına göre hesabın için risk taşıyabilir; karar senin.
- Program `cs2.exe` ile **aynı kullanıcı oturumunda** çalışmalı; oyun yönetici
  olarak açıksa programı da yönetici çalıştır.

---

## 8. Hızlı başvuru

```
Başlat    : basla.bat   (ya da:  python main.py )
Aimbot    : X (basılı tut)
Aç / kapa : HOME            Çıkış: F10
Ayar      : config.json     Günlük: esp.log
```
