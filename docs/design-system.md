# Tadimetre tasarım sistemi

Mekan fotoğrafları ve adları ilk bakışta seçilebilmeli. Her ekranda ana işlemi belirginleştir, ilgili bilgileri birlikte göster ve durumları kısa metinlerle belirt. Dar ekranda alanları alt alta al ve metin büyüdüğünde öğelerin satır kırmasına izin ver. Bu yaklaşım Apple HIG'deki sadelik, hiyerarşi, okunabilirlik ve uyarlanabilir yerleşim ilkelerini web'e uygular. [Design principles](https://developer.apple.com/design/human-interface-guidelines/design-principles/) · [Typography](https://developer.apple.com/design/human-interface-guidelines/typography) · [Layout](https://developer.apple.com/design/human-interface-guidelines/layout) · [Accessibility](https://developer.apple.com/design/human-interface-guidelines/accessibility)

Ortak CSS değerleri ve kontrol stilleri [design-system.css](../frontend/src/design-system.css) dosyasındadır ve uygulama giriş noktasından yüklenir. [admin.css](../frontend/src/admin.css) bu değerleri admin ekranlarına ve admin önizlemesindeki paylaşılan bileşenlere uygular. Tadimetre public paleti ve yerleşimi [styles.css](../frontend/src/styles.css) içinde `.public-site` kapsamındadır.

## Tipografi

Arayüz yazı tipi `system-ui, "Segoe UI", sans-serif`. Public başlıklar ve marka yazısı da bu aileyi kullanır. Admin editoryal tipografi ailesi `Georgia, "Times New Roman", serif` olarak tanımlıdır. Ölçüler `rem` cinsindendir. Tablodaki piksel karşılıkları 16 px kök boyuta göredir.

| Rol | Boyut | Ağırlık | Satır yüksekliği |
| --- | --- | --- | --- |
| Admin sayfa başlığı, H1 | `clamp(2rem, 4vw, 2.75rem)` · 32–44 px | 700 | 1.15 |
| Admin bölüm başlığı, H2 | 1.5rem · 24 px | 700 | 1.15 |
| Mekan kartı başlığı | 1.25rem · 20 px | 700 | 1.15 |
| Gövde ve alan değeri | 1rem · 16 px | 400 | Gövde 1.55, alan değeri 1.4 |
| Alan etiketi ve buton | .875rem · 14 px | 650 | 1.4 |
| Kategori, tarih ve puan gibi ikincil bilgi | .8125rem · 13 px | 400–700 | 1.4–1.55 |

## Spacing ve yerleşim

- Boşluk ölçeği 4 px tabanlıdır. `--space-1/2/3/4/5/6/8/10/12/16` sırasıyla 4, 8, 12, 16, 20, 24, 32, 40, 48 ve 64 px'tir.
- Maksimum genişlikler admin liste ve üst çubukta 74rem, admin form ve önizlemede 58rem, girişte 22rem'dir. Public kapsayıcı 72rem, geniş masaüstünde ana sayfa kapsayıcısı 96rem'dir.
- Admin kapsayıcısında her iki yanda 24 px boşluk kullanılır. Mobilde bu boşluk 16 px'e düşer. Public kapsayıcıda normalde en az 32 px, geniş masaüstündeki ana sayfada 24 px ve mobilde 16 px kullanılır.
- Admin kart grid'i masaüstünde 24 px, tablet ve mobilde 16 px boşluk kullanır. Form sütunları arasında 24 px, form satırları arasında 16 px bulunur. Düzenleme galerisinde boşluk geniş ekranda 24 px, mobilde 16 px'tir.

| Ekran | Genişlik | Admin mekan kartları | Düzenleme galerisi |
| --- | --- | --- | --- |
| Mobil | ≤40rem · ≤640 px | 1 sütun | 1 sütun |
| Tablet | >40rem ve ≤64rem · 641–1024 px | 2 sütun | 2 sütun |
| Masaüstü | >64rem · >1024 px | 3 sütun | 2 sütun |

Form alanları 34rem ve altında tek sütuna geçer.

## Renk, kenarlık ve derinlik

Admin ekranlarında canlı mercan etkileşimleri ve kategori vurgularını öne çıkarır. Krem yüzeyler ile koyu nötr metin, fotoğraflara alan açar. Yeşil, yayın gibi olumlu durumlar için ayrılmıştır. Public Tadimetre paletinde taksi sarısı `#FFC107`, koyu metin `#171717` ve beyaz yüzeyler kullanılır. Ana sayfa zemininde düşük kontrastlı dama, detay sayfasında düz `#F5F5F5` zemin bulunur.

| Rol | Değer | Kullanım |
| --- | --- | --- |
| Sayfa / yüzey | `#FAF4EB` / `#FFFDF8` | Krem zemin, fildişi form ve kart yüzeyleri |
| Gövde / muted | `#282326` / `#62575A` | Koyu nötr başlık ve gövde, ikincil bilgiler |
| Primary | `#D63249` · hover ve basılı `#BD233C` | Beyaz metinli mercan rengi ana işlem |
| Vurgu metni | `#B8293F` | Açık zeminde kategori, bağlantı ve ikonlar |
| Secondary | `#FFEBE8` · hover ve basılı `#FFDDD9` | Mercan metinli açık ikincil işlem |
| Destructive | `#9E233A` · açık zemin `#FBE9ED` | Silme işlemi ve hata metni |
| Ayırıcı / alan kenarlığı | `#E7D8C8` / `#927F7E` | 1 px panel ve bölüm çizgileri, belirgin giriş alanı sınırı |
| Focus | `#D63D55` · alan zemini `#FFF6F3` | Mercan odak halkası, alan kenarlığı ve hafif zemin vurgusu |
| Fotoğraf yer tutucusu / yıldız | `#F0E5D7` / `#B74A27` | Galeri boş durumu, sıcak yıldız vurgusu |

Etkileşimli kontroller 10 px, galeri görselleri 12 px, kartlar ve paneller 16 px köşe yarıçapı kullanır. Düşük opaklıklı `--shadow-panel` admin kartlarında, form panellerinde ve önizleme özetinde kullanılır. Giriş kartının gölgesi fotoğraftan ayrılması için daha belirgindir. Üst çubuk ve kart içi ayırıcılar için 1 px çizgi yeterlidir.

## Bileşenler

- **Buton.** `.ui-button` en az 44 × 44 px tıklama alanı, 8 px dikey ve 16 px yatay iç boşluk kullanır. `--compact` yatay iç boşluğu 8 px'e indirir ve tıklama alanını korur. Giriş, yeni mekan ve kaydet primary, düzenle ve çıkış secondary, geri ve önizle sade, sil destructive roldedir. Hover, işaretçi destekli cihazlarda arka planı değiştirir. Disabled durumda gerçek `disabled` niteliği ve %55 opaklık kullanılır.
- **Input, select ve textarea.** `.ui-fields` içinde 16 px alan değeri, en az 44 px yükseklik, 10 px köşe ve 1 px kenarlık kullanılır. Etiket alanın üzerinde kalır ve 8 px boşlukla ayrılır. Select, tarih ve dosya alanları tarayıcının yerleşik kontrollerini, textarea dikey yeniden boyutlandırmayı kullanır. Hover kenarlığı koyulaştırır. Disabled alanların zemini ve kenarlığı soluklaşır. Hatalar metinle ve mevcut uyarı rolleriyle duyurulur.
- **Mekan kartı.** Büyük kapak doğrudan üstte durur. Kategori ve yayın durumu ilk bilgi satırında, ad ve konum onların altında, puan ve ziyaret tarihi sonraki satırlarda yer alır. İçerik 16–24 px iç boşluk kullanır. İşlemler 1 px çizgiyle ayrılan alt satırda, aynı yatay dolgu ve 8 px dikey dolgu ile yer alır.
- **Durum rozeti.** 13 px kalın yazı, 4 × 8 px iç boşluk ve tam yuvarlak köşeler kullanılır. **Yayında** zeytin yeşili `#3B5131` ve açık yeşil `#E9EDDB`, **Taslak** koyu kahve `#714309` ve açık amber `#F9EBCE` kullanır. **Kapak fotoğrafı** mercan kenarlık ve secondary zeminli rozetle belirtilir.
- **Fotoğraflar.** Admin liste kapağı, düzenleme galerisi, public kart kapağı ve public galeri küçük resimleri 4:3 kullanır. Public kartta fotoğraf `contain` ile gösterilir ve kalan alan aynı fotoğrafın bulanık arka planıyla dolar. Public galeri küçük resimleri alanı doldurur, lightbox ise fotoğrafın tamamını gösterir. Fotoğraf yoksa ortak yer tutucu kullanılır.
- **Public puan.** Mekan kartı ve detay sayfası aynı `TadimetreScore` bileşenini kullanır. Puanın tam kısmı görsel seviyeyi belirler ve yarım puan dijital göstergede korunur. Siyah-sarı damalı vurgu 5.0 seviyesine özeldir. Admin puanları yıldızla gösterilir.
- **Giriş arka planı.** Tüm ekranlarda kullanıcının fotoğrafından hazırlanan 1920 × 1080 `admin-login-bg-wide.webp` kullanılır. Yatay kadrajda pizza tabakları kartın solunda, yeşil içecek sağında yer alır. 17:10'dan geniş kadrajlar ekranı dolduracak boyutun %16, daha dar yatay kadrajlar %6 üzerindedir. Kare ve dikey ekranlarda görsel ortalanır ve `cover` kullanılır. Hafif karartma tüm ekranlarda uygulanır. Ortadaki kart 16–24 px iç boşluk, form alanları 44 px alt sınır kullanır.
- **Focus.** Klavye ile odaklanan kontroller 2 px mercan halka ve 3 px dış boşluk kullanır. Durum, puan ve hata bilgisi yazıyla da gösterilir. Birincil işlemler, tıklanabilir bağlantılar ve form etiketleri görsel sıralarıyla aynı klavye akışını izler.
