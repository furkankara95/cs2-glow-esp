# CS2 kapanma incelemesi — 25 Aralık 2026

## Ek bulgu: 14:22:47 kapanışı

Kullanıcı bu denemede CS2 ile birlikte ESP'yi de yeniden başlattığını doğruladı. Günlük, ESP'nin 14:21:24'te başladığını ve 14:21:28'de HOME ayarıyla hazır olduğunu gösteriyor. 14:22:47'de yeni `cs2_2026_1225_142247_0_accessviolation.mdmp` dökümü oluştu. Steam 14:23:00'te oyun süreci 28776'nın `-1073741819` koduyla kapandığını kaydetti.

Yeni dökümde `0xC0000005` hatasının işlem türü **execute**. Önceki altı dökümde işlem türü **read** idi. Yeni dökümde hata adresi kayıtlı modül aralıklarından biriyle eşleşmedi. Bu üstveriler sorumlu bileşeni veya ilk hata kaynağını belirlemez; kötü amaçlı kod çalıştırıldığı anlamına da gelmez. Daha ileri adres veya makine kodu analizi yapılmadı.

Bu deneme, tuşu HOME yapmanın sorunu çözmediğini gösteriyor. ESP kapalı bir karşılaştırma olmadığı için oyunun ESP olmadan aynı hatayı verip vermediği hâlâ bilinmiyor. Kimliği ve başlangıç saati doğrulanan ESP süreci 28004 bu incelemenin sonunda durduruldu.

Saatler Türkiye saatiyle (UTC+03:00) verilmiştir. Bu incelemede oyun çalıştırılarak hata yeniden üretilmedi; mevcut kayıtlar ve dökümlerin hata üstverileri okundu. Program kodunda bu inceleme sırasında değişiklik yapılmadı.

## Sonuç

CS2 için altı bellek erişim ihlali ve ayrı bir yanıtsız kalma olayı bulundu. CT/T geçişinin bunların nedeni olduğu doğrulanmadı. ESP'nin birden fazla kopyasının farklı aç/kapa durumlarıyla çalışması ise güçlü biçimde doğrulandı. Bu durum tuşun tutarsız görünmesini açıklayabilir; tüm oyun çökmelerinin tek nedeni olduğunu göstermez.

## 1. Gerçek çökme kayıtları

Kaynak klasör: `C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive\game\bin\win64`.

| Dökümdeki olay saati | Dosya | İstisnanın kaydedildiği modül | Hata |
|---|---|---|---|
| 00:41:36 | cs2_2026_1225_004136_0_accessviolation.mdmp | scenesystem.dll | 0xC0000005, okuma |
| 01:24:40 | cs2_2026_1225_012440_0_accessviolation.mdmp | client.dll | 0xC0000005, okuma |
| 01:27:07 | cs2_2026_1225_012707_0_accessviolation.mdmp | scenesystem.dll | 0xC0000005, okuma |
| 02:02:28 | cs2_2026_1225_020228_0_accessviolation.mdmp | scenesystem.dll | 0xC0000005, okuma |
| 02:39:47 | cs2_2026_1225_023947_0_accessviolation.mdmp | scenesystem.dll | 0xC0000005, okuma |
| 02:49:07 | cs2_2026_1225_024907_0_accessviolation.mdmp | scenesystem.dll | 0xC0000005, okuma |

Dökümlerin standart ExceptionStream ve ModuleListStream üstverileri okundu. Ham bellek, oyun kodu veya makine talimatları analiz edilmedi. Modül adı, istisnanın gerçekleştiği yeri gösterir; hatalı verinin ilk nerede üretildiğini veya hangi uygulamanın sorumlu olduğunu kanıtlamaz.

Steam'in `C:\Program Files (x86)\Steam\logs\gameprocess_log.txt` kaydı, bu altı kapanış için `-1073741819` çıkış kodunu bildiriyor. Bu değer 32 bit gösterimde `0xC0000005` ile eşleşir. Microsoft'un açıklamasına göre bu hata geçersiz bir bellek adresine erişildiğini belirtir: https://learn.microsoft.com/en-us/shows/inside/c0000005

## 2. Ayrı bir donma olayı

- 02:06:35: Windows Application günlüğü, olay 1001, `AppHangB1`.
- 02:06:36: olay 1002, `cs2.exe` Windows ile etkileşimi durdurdu ve kapatıldı.
- Olaydaki süreç kimliği `0x4850` = 18512; ESP günlüğünde aynı dakikada görülen oyun süreciyle eşleşiyor.
- Steam aynı sürecin 02:06:38'de kapandığını kaydediyor.

Bu donma kaydı, yukarıdaki altı erişim ihlalinin yerine geçmez. Önceki yalnızca Windows olay günlüğüne dayalı değerlendirme eksikti.

## 3. Aynı anda çalışan üç örnek

İnceleme anında aşağıdaki üç `pythonw.exe` süreci hâlâ çalışıyordu. Salt okunur süreç sorgusu üçünün de `main.py` çalıştırdığını gösterdi. Komut satırlarında tam proje yolu yoktu; ancak başlangıç saatleri ESP günlüğündeki üç açılışla saniyesine kadar eşleşiyor.

| PID | Başlama saati | ESP günlük satırı |
|---|---|---|
| 25748 | 01:14:25 | 1 |
| 14448 | 01:25:50 | 49 |
| 10856 | 01:28:16 | 136 |

`basla.bat`, her çalıştırıldığında yeni bir arka plan süreci başlatıyor; mevcut örneği kontrol eden bir adım içermiyor. Günlükte 01:27:48'de hem AÇIK hem KAPALI durum bildiriliyor. 02:06:07'de aynı saniyede AÇIK, KAPALI ve KAPALI kayıtları var. Bu, tek bir ortak aç/kapa durumu olmadığını gösteriyor.

Diskteki ayar artık HOME. Çalışan üç süreç ise bu değişiklikten önce başlatılmış. Uygulama ayarı açılışta okuduğundan, dosyanın değiştirilmesi bu eski süreçlerin tuşunu kendiliğinden değiştirmez.

## 4. Aç/kapa ile çökme arasındaki zaman ilişkisi

- 01:27:07: ESP günlüğünde KAPALI ve AÇIK; aynı saniyeye ait CS2 çökme dökümü var.
- 02:49:06: ESP günlüğünde AÇIK, KAPALI ve AÇIK; bir saniye sonra CS2 çökme dökümü var.

Bu yakınlık aç/kapa işlemiyle ilişki olasılığını güçlendirir; saniye hassasiyetindeki kayıtlar nedenselliği ispatlamaz. F2'nin oyundaki ayrı tuş ataması da bu incelemede doğrulanmadı. Sadece tuşun adını değiştirmek çökme nedeninin giderildiğini göstermez.

## 5. CT/T değişimi hakkında ne söylenebilir?

Mevcut günlükler raunt numarası, devre arası veya takım değişimi olaylarını kaydetmiyor. Bu nedenle belirli bir çökme saatini 12. raunda bağlayan doğrudan kanıt yok. Geçişin tetikleyici olması hâlâ mümkün, fakat tek açıklama olarak kabul edilemez.

00:41:36'daki çökme mevcut ESP günlüğünün ilk başlangıcından önce. 01:24:40'taki çökme ise ikinci ve üçüncü örnekler başlamadan önce. Dolayısıyla çoklu örnek sorunu bütün çökmeleri tek başına açıklamaz. İlk kayıttan önce başka bir sürümün veya başka bir uygulamanın çalışıp çalışmadığı bu kayıtlardan anlaşılmıyor.

## 6. Sınırlar ve güvenli doğrulama

- İnceleme sırasında hiçbir süreç sonlandırılmadı; oyun veya sürücü ayarı değiştirilmedi.
- Son beş gün için kontrol edilen System olayları 4101, 2004 ve 41 arasında eşleşme bulunmadı. Bu, bütün sürücü veya donanım sorunlarını dışlamaz.
- Oyun oturumu veya takım geçişi yeniden üretilmedi. Çökme kök nedeni kesinleştirilmedi ve çözüldüğü iddia edilmiyor.
- Ayırıcı kontrol, tüm ESP örnekleri kapalıyken yeniden başlatılan oyunun aynı koşulda denenmesidir. Bu kontrol henüz yapılmadı. Yalnızca görüntüyü aç/kapa tuşuyla kapatmak tüm süreçlerin kapatılmasına eşdeğer değildir.
- ESP tamamen kapalıyken de hata sürerse yeni döküm ve bu olay saatleri Valve desteğine iletilebilir. Dökümler süreç belleğinden özel veri içerebileceğinden herkese açık paylaşım yerine ilgili destek kanalı kullanılmalıdır.
