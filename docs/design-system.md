# Tadimetre tasarım sistemi

Mekan fotoğrafları ve adları ilk bakışta seçilebilmeli. Her ekranda ana işlemi belirginleştir, ilgili bilgileri birlikte göster ve durumları kısa metinlerle belirt. Dar ekranda alanları alt alta al ve metin büyüdüğünde öğelerin satır kırmasına izin ver. Bu yaklaşım Apple HIG'deki sadelik, hiyerarşi, okunabilirlik ve uyarlanabilir yerleşim ilkelerini web'e uygular. [Design principles](https://developer.apple.com/design/human-interface-guidelines/design-principles/) · [Typography](https://developer.apple.com/design/human-interface-guidelines/typography) · [Layout](https://developer.apple.com/design/human-interface-guidelines/layout) · [Accessibility](https://developer.apple.com/design/human-interface-guidelines/accessibility)

Ortak renkler ve kontrol stilleri uygulama girişinde yüklenen [design-system.css](../frontend/src/design-system.css) dosyasındadır. Public yerleşimi [styles.css](../frontend/src/styles.css), admin yerleşimi [admin.css](../frontend/src/admin.css) dosyasındadır.

## Tipografi

Admin arayüzü, başlıklar ve Tadimetre marka yazısı için `system-ui, "Segoe UI", sans-serif` kullanılır. Giriş ve üst çubuk, public tasarımdaki 32 px, 750 ağırlık ve aynı sarı-siyah marka yazısını kullanır. Ölçüler `rem` cinsindendir. Tablodaki piksel karşılıkları 16 px kök boyuta göredir.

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
- Maksimum genişlikler admin liste ve üst çubukta 74rem, admin form ve önizlemede 58rem, girişte 22rem'dir. Public kapsayıcı 72rem, geniş masaüstündeki ana sayfada 96rem'dir.
- Admin kapsayıcısında her iki yanda 24 px, mobilde 16 px boşluk kullanılır. Public kapsayıcıda normalde 32 px, geniş masaüstündeki ana sayfada 24 px, mobilde 16 px kullanılır.
- Admin kart grid'i masaüstünde 24 px, tablet ve mobilde 16 px boşluk kullanır. Form sütunları arasında 24 px, form satırları arasında 16 px bulunur. Düzenleme galerisinde boşluk geniş ekranda 24 px, mobilde 16 px'tir.

| Ekran | Genişlik | Admin mekan kartları | Düzenleme galerisi |
| --- | --- | --- | --- |
| Mobil | ≤40rem · ≤640 px | 1 sütun | 1 sütun |
| Tablet | >40rem ve ≤64rem · 641–1024 px | 2 sütun | 2 sütun |
| Masaüstü | >64rem · >1024 px | 3 sütun | 2 sütun |

Form alanları 34rem ve altında tek sütuna geçer.

## Renk, kenarlık ve derinlik

Taksi sarısı ana işlemleri ve seçili kapak fotoğrafını vurgular. Beyaz ve açık gri yüzeylerde koyu nötr metin kullanılır. Yeşil yayın, amber taslak, kırmızı silme ve hata durumlarına ayrılmıştır.

| Rol | Değer | Kullanım |
| --- | --- | --- |
| Sayfa / yüzey | `#F5F5F5` / `#FFFFFF` | Açık gri zemin, beyaz form ve kart yüzeyleri |
| Gövde / muted | `#171717` / `#6B6B6B` | Koyu nötr başlık ve gövde, ikincil bilgiler |
| Primary | `#FFC107` · hover ve basılı `#D9A000` | Koyu metinli sarı ana işlem |
| Hafif vurgu | `#FFF9E5` | Kategori ve kapak rozeti |
| Secondary | `#EFEFEF` · hover ve basılı `#E3E3E3` | Koyu metinli gri ikincil işlem |
| Destructive | `#9E233A` · açık zemin `#FBE9ED` | Silme işlemi ve hata metni |
| Ayırıcı / alan kenarlığı | `#DDDDDD` / `#858585` | 1 px panel ve bölüm çizgileri, belirgin giriş alanı sınırı |
| Focus / vurgu metni | `#8F6600` | Odak halkası, odaktaki alan kenarlığı ve bağlantılar |
| Fotoğraf yer tutucusu | `#F0F0F0` | Fotoğrafı bulunmayan kart ve galeri zemini |

Etkileşimli kontroller 10 px, galeri görselleri 12 px, kartlar ve paneller 16 px köşe yarıçapı kullanır. Düşük opaklıklı `--shadow-panel` admin kartlarında, form panellerinde ve önizleme özetinde kullanılır. Giriş kartının gölgesi fotoğraftan ayrılması için daha belirgindir. Üst çubuk ve kart içi ayırıcılar için 1 px çizgi yeterlidir.

## Bileşenler

- **Buton.** `.ui-button` en az 44 × 44 px tıklama alanı, 8 px dikey ve 16 px yatay iç boşluk kullanır. `--compact` yatay iç boşluğu 8 px'e indirir ve tıklama alanını korur. Giriş, yeni mekan ve kaydet primary, düzenle ve çıkış secondary, geri ve önizle sade, sil destructive roldedir. Hover, işaretçi destekli cihazlarda arka planı değiştirir. Disabled durumda gerçek `disabled` niteliği ve %55 opaklık kullanılır.
- **Input, select ve textarea.** `.ui-fields` içinde 16 px alan değeri, en az 44 px yükseklik, 10 px köşe ve 1 px kenarlık kullanılır. Etiket alanın üzerinde kalır ve 8 px boşlukla ayrılır. Select, tarih ve dosya alanları tarayıcının yerleşik kontrollerini, textarea dikey yeniden boyutlandırmayı kullanır. Hover kenarlığı koyulaştırır. Disabled alanların zemini ve kenarlığı soluklaşır. Hatalar metinle ve mevcut uyarı rolleriyle duyurulur.
- **Mekan kartı.** Büyük kapak doğrudan üstte durur. Kategori ve yayın durumu ilk bilgi satırında, ad ve konum onların altında, puan ve ziyaret tarihi sonraki satırlarda yer alır. İçerik 16–24 px iç boşluk kullanır. İşlemler 1 px çizgiyle ayrılan alt satırda, aynı yatay dolgu ve 8 px dikey dolgu ile yer alır.
- **Tadimetre puanı.** Public kart ve detay, admin kartı, önizleme ve form aynı `TadimetreScore` bileşenini kullanır. Ortak kasa, dijital ekran ve seviye paleti [tadimetre.css](../frontend/src/tadimetre.css) dosyasındadır. Puanın tam kısmı seviyeyi belirler, yarım puan dijital göstergede korunur. Seviye 5 sarı-siyah damalı kenarlıkla belirginleşir. Admin formundaki gösterge, açılır liste seçimini anlık yansıtır.
- **Durum rozeti.** 13 px kalın yazı, 4 × 8 px iç boşluk ve tam yuvarlak köşeler kullanılır. **Yayında** zeytin yeşili `#3B5131` ve açık yeşil `#E9EDDB`, **Taslak** koyu kahve `#714309` ve açık amber `#F9EBCE` kullanır. **Kapak fotoğrafı** açık sarı bir rozet ve fotoğrafı çevreleyen sarı çizgiyle belirtilir.
- **Fotoğraflar.** Admin liste kapağı, düzenleme galerisi, public kart kapağı ve public galeri küçük resimleri 4:3 kullanır. Public kartta fotoğraf `contain` ile gösterilir ve kalan alan aynı fotoğrafın bulanık arka planıyla dolar. Public galeri küçük resimleri alanı doldurur. Tam ekran görüntüleyici ve admin düzenleme galerisi fotoğrafın tamamını gösterir. Fotoğraf yoksa ortak yer tutucu kullanılır.
- **Giriş arka planı.** Tüm ekranlarda kullanıcının fotoğrafından hazırlanan 1920 × 1080 `admin-login-bg-wide.webp` kullanılır. Yatay kadrajda pizza tabakları kartın solunda, yeşil içecek sağında yer alır. 17:10'dan geniş kadrajlar ekranı dolduracak boyutun %16, daha dar yatay kadrajlar %6 üzerindedir. Kare ve dikey ekranlarda görsel ortalanır ve `cover` kullanılır. Hafif karartma tüm ekranlarda uygulanır. Ortadaki kart 16–24 px iç boşluk, form alanları 44 px alt sınır kullanır.
- **Focus.** Form alanlarının iç yüzeyi odakta da beyaz kalır ve kenarlık koyu altın olur. Klavye ile odaklanan kontroller ayrıca 2 px koyu altın halka ve 3 px dış boşluk kullanır. Durum, puan ve hata bilgisi yazıyla da gösterilir. Birincil işlemler, tıklanabilir bağlantılar ve form etiketleri görsel sıralarıyla aynı klavye akışını izler.
