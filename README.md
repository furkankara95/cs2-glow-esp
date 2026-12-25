# CS2 Glow ESP

Counter-Strike 2 için **dışarıdan glow ESP** (duvar arkası siluet parlaması):
düşmanların gövdesi duvar arkasından da parlar; gövdenin ortasında **can
sayısı**, bomba taşıyan oyuncuda **küçük kırmızı nokta** görünür.

![Glow örneği](ekran-goruntusu.png)

- **Ek paket yok** — yalnızca Python standart kütüphanesi (pymem, numpy, requests gerekmez)
- **Hafif** — ayrı pencere/overlay yok; oyun tablosuna 3-4 küçük yazı/nokta dışında çizim yapmaz (~%2-4 CPU)
- **Sürüm güncellemelerine dayanıklı** — offsetler her açılışta çalışan `client.dll` imzalarından ve `schemasystem.dll` şemasından okunur
- **Enjeksiyon yok** — DLL, driver, hook yok; `cs2.exe` belleğine yalnızca glow alanı için yazar
- **Tek kopya** — aynı anda yalnızca bir örnek çalışır
- **Oyun kapanıp açılsa** kendini yeni sürece otomatik yeniden bağlar

## Kurulum

1. Python 3.10+ kurulu olsun ([python.org](https://www.python.org/downloads/) — kurarken **"Add python.exe to PATH"** seçili olsun).
2. Bu depoyu indir (**Code → Download ZIP**) ya da klonla:

   ```bash
   git clone https://github.com/furkankara95/cs2-glow-esp.git
   ```
3. CS2'yi aç, bir haritaya gir.
4. `basla.bat` dosyasına çift tıkla (ya da klasörde `python main.py`).

Hepsi bu. Terminal penceresi açılmaz; durum ve hatalar `esp.log` dosyasına yazılır.

## Tuşlar (oyun içinde)

| Tuş | İşlev |
|---|---|
| **`HOME`** | Glow + etiketleri **aç / kapat** |
| **`F10`** | Programdan çık |

Tuşlar `config.json` içinden değiştirilebilir (`hotkey_toggle`, `hotkey_quit`).

## Ayarlar (`config.json`)

| Ayar | Varsayılan | Anlamı |
|---|---|---|
| `enemy_color` | `#e8f0ff` | Parlama rengi (hex) |
| `show_teammates` | `false` | Takım arkadaşları da parlasın mı |
| `show_only_visible` | `false` | Yalnızca ekranda görünen (spotted) düşmanlar |
| `max_distance_m` | `0` | Mesafe sınırı (metre), `0` = sınırsız |
| `show_health_text` | `true` | Gövde içinde can sayısı |
| `show_bomb_carrier` | `true` | Bomba taşıyana kırmızı nokta |
| `label_font_size` | `9` | Can sayısı boyutu |
| `glow_type` | `3` | `3` = duvar arkası + ekran vurgusu, `2` = yalnız dünya glow'u |
| `write_interval_ms` | `12` | Glow tazeleme aralığı (ms) |

Tüm ayarların açıklaması: [KULLANIM.md](KULLANIM.md)

## Nasıl çalışır?

1. `cs2.exe`'ye `ReadProcessMemory` ile bağlanır.
2. cs2-dumper imzalarıyla **çalışan `client.dll`'i tarar** → `dwEntityList`, `dwLocalPlayerController` gibi adresler her açılışta taze bulunur.
3. Oyuncu listesini gezer; takım, can, ölüm durumu, kafa kemiği ve bomba taşıma (`m_hMyWeapons` içinde `weapon_c4`) okunur.
4. Her düşmanın `CGlowProperty` alanına renk + `m_iGlowType = 3` yazar; oyun motoru silueti parlatır.
5. Can sayısı ve bomba noktası, tıklama geçirmez saydam bir katmanla gövde üzerine çizilir (Tkinter, ek paket gerekmez).

## Sorun giderme

- **Parlama yok:** `esp.log`'a bak; oyun yönetici olarak açıksa programı da yönetici çalıştır; `HOME` ile açık olduğunu doğrula.
- **Tuş çalışmıyor:** `esp.log`'da "zaten çalışan bir kopya var" yazıyorsa eski kopya hâlâ açıktır — `F10` ile kapat.
- **Oyun güncellemesi sonrası:** program offsetleri kendisi bulur; yalnızca imzalar tamamen değişirse (nadir) güncelleme gerekir.

## Notlar

- Yalnızca görseldir; nişan alma/ateş otomasyonu yoktur.
- **VAC riski:** dışarıdan okuyan/yazan ESP'ler genelde VAC ile tespit edilmez; garanti yoktur. Faceit/ESEA gibi üçüncü parti anti-cheat'lerde çalıştırmayın.
- Oyunun dosyalarına dokunmaz, enjeksiyon yapmaz.

## Lisans

MIT
