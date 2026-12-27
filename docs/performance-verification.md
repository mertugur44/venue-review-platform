# Tadimetre performans ve SEO doğrulaması

## Kapsam

27 Aralık 2026 tarihli ölçümler Chrome Lighthouse 13.9.0 ve Google PageSpeed Insights laboratuvar sonuçlarıdır. Üretim için bildirilen Render sürümü `d5f5752`, geliştirme tabanı `d582d48`, çalışma dalı `feat/seo-public-pages`. Render Static Site, ücretli servis eklenmeden korunuyor. Canlı kullanıcı verileri yetersiz olduğu için saha Core Web Vitals sonucu bulunmuyor.

## Kullanıcının paylaştığı üretim ölçümü

| Metrik | Ana sayfa mobil | Ana sayfa masaüstü | Mekân mobil | Mekân masaüstü |
| --- | ---: | ---: | ---: | ---: |
| Performans | 88 | 100 | 75 | 94 |
| Erişilebilirlik | 100 | 100 | 100 | 100 |
| En iyi uygulamalar | 100 | 100 | 100 | 100 |
| SEO | 100 | 100 | 100 | 100 |
| FCP | 0,9 sn | 0,2 sn | 0,9 sn | 0,2 sn |
| LCP | 4,0 sn | 0,2 sn | 4,7 sn | 0,6 sn |
| CLS | 0,004 | 0,004 | 0,181 | 0,153 |
| TBT | 0 ms | 0 ms | 0 ms | 0 ms |
| Speed Index | 1,7 sn | 0,7 sn | 1,3 sn | 0,4 sn |
| Agent-Based Crawling | 2/3 | 2/3 | 1/3 | 1/3 |

Test adresleri `https://tadimetre.com/` ve `https://tadimetre.com/mekanlar/2`.

## Paylaşılan bağlantılardan doğrulanan üretim ölçümü

Her iki raporun herkese açık HTML yanıtındaki Lighthouse verileri, tarayıcı otomasyonu olmadan HTTP üzerinden okundu. Aynı günün bu raporları bazı değerlerde yukarıdaki tablodan farklı. Karşılaştırmada iki kayıt ayrı tutuluyor. [Ana sayfa raporu](https://pagespeed.web.dev/analysis/https-tadimetre-com/9951ba0dbb6opog0ivdctm?form_factor=mobile) · [Mekân raporu](https://pagespeed.web.dev/analysis/https-tadimetre-com-mekanlar-2/mwhvvucwp3lr95ygrkkram?form_factor=mobile)

| Metrik | Ana sayfa mobil | Ana sayfa masaüstü | Mekân mobil | Mekân masaüstü |
| --- | ---: | ---: | ---: | ---: |
| Performans | 88 | 100 | 77 | 94 |
| Erişilebilirlik / En iyi uygulamalar / SEO | 100 / 100 / 100 | 100 / 100 / 100 | 100 / 100 / 100 | 100 / 100 / 100 |
| FCP | 903 ms | 242 ms | 903 ms | 245 ms |
| LCP | 3.978 ms | 242 ms | 4.278 ms | 785 ms |
| CLS | 0,00438 | 0,00411 | 0,18091 | 0,15055 |
| TBT | 0 ms | 0 ms | 0 ms | 0 ms |
| Speed Index | 1.488 ms | 518 ms | 1.218 ms | 444 ms |
| Agentic Browsing | %67 | %67 | %56 | %59 |
| Görsel tasarruf tahmini | 889 KiB | 1.355 KiB | 719 KiB | 790 KiB |
| Kullanılmayan JS tahmini | 44 KiB | 44 KiB | 46 KiB | 46 KiB |
| CSS için tahmini süre kazancı | 150 ms | — | 150 ms | — |

Mobil profil 412 × 823 ve 1,75 piksel yoğunluğu, masaüstü 1350 × 940 ve 1 piksel yoğunluğu kullandı. Lighthouse ağ simülasyonundaki LCP ile izde gözlenen aşamaların toplamı farklı olabilir. Örneğin mobil mekân için gözlenen LCP 1.045 ms, simüle edilen LCP 4.278 ms. Aşama süreleri puan tahmini olarak kullanılmadı. [PageSpeed metodolojisi](https://developers.google.com/speed/docs/insights/v5/about)

## Bulgular ve uygulama

- **Mobil ana sayfa LCP.** İlk karttaki `/api/v1/places/2/photos/2` görseli 373 CSS pikseli genişliğinde ve 519.388 bayttı. Lighthouse izinde kaynak keşfi 2.037 ms, indirme 1.484 ms sürdü. Üretimde ilk kart da gecikmeli yükleniyordu. Önceki SEO çalışması ilk görseli yüksek öncelikli ve erken yüklenir hale getirmiş, kataloğu tek isteğe indirmişti. Yeni statik belge, ana paket indirilirken varsayılan kataloğun isteğini başlatıyor. İlk görselin adresi erken gelirse aynı `srcset` ve `sizes` ile ön yükleme yapıyor. React ilk yanıtı tek kez tüketiyor. Filtreli liste normal yönlendirme akışını kullanıyor. [LCP kaynak keşfi](https://web.dev/articles/optimize-lcp)
- **Mekân LCP ve istek zinciri.** Mobilde ilk galeri görseli 268 CSS pikseli genişliğindeydi. İlk fotoğrafın isteği yüksek ağ önceliğine sahip değildi. Önceki SEO sürümü önceliği eklemişti. Yeni `/api/v1/places/{id}/page` uç noktası seçilen değerlendirmeyi ve yayınlanmış kardeş değerlendirmeleri birlikte döndürüyor. Yayından kaldırılmış bir kimlikle kardeş kayıtlar açığa çıkmıyor. Eski uç noktalar ve asistanın değerlendirme çağrıları korunuyor.
- **CLS.** Mobilde 0,17758 ve masaüstünde 0,1503 kayma altbilgide gözlendi. Kısa yükleme paneli, mekân içeriği gelince altbilgiyi aşağı itiyordu. Yükleme sırasında `100svh` kadar yer ayrıldı. Gerçek içerikten sonra doğal yerleşim kullanılıyor. Kart ve galeri için açık genişlik ve yükseklik eklendi. Bu boyutlar mevcut 4:3 ve 1,65 oranlı çerçeveleri ifade ediyor. Fotoğrafın orijinal kırpımı, odak noktası, yakınlaştırma ve tam ekran görüntü korunuyor. [CLS rehberi](https://web.dev/articles/optimize-cls)
- **Görseller.** `srcset` adayları 320, 480, 640, 720, 800 ve 1200 piksel. `sizes` değerleri mevcut kolon sayısı, kapsayıcı genişliği ve boşluklara uyarlanıyor. Pillow, WebP kalite 82 ve Lanczos ile küçültüyor. Orijinalden büyük çıktı üretilmiyor. 800 piksele kadar son 12 varyant süreç belleğinde tutuluyor. Her istekte yayın ve fotoğraf ilişkisi kontrol ediliyor. ETag, değişmez depolama anahtarının özeti, genişlik ve varyant sürümüne bağlı. Orijinal fotoğrafın erişim kuralları geçerli.
- **JavaScript ve CSS.** Üretimde ortak pakette kullanılmayan 45.216 ve 46.939 bayt raporlandı. Bu miktarın ne kadarının asistana ait olduğu bilinmiyor. Asistan modülü ve CSS dosyası dinamik içe aktarmayla ayrıldı. Bileşen istemcide açılıyor, karşılama ve sohbet akışı kendi kodunu kullanıyor. Ana CSS görsel kararlılık için normal stil dosyası olarak bırakıldı. İki yerel yazı tipi, glif ve metin genişliği korunarak WOFF2 biçimine dönüştürüldü ve ön yükleme bağlantıları eklendi.
- **Yerleşim ölçümleri.** Paylaşılan iki Lighthouse raporunda zorunlu yeniden yerleşim denetimi geçti ve çağrı listesi boştu. Kodda mekân puan grafiği, stil yazımının hemen ardından genişlik okuyordu. Artık `ResizeObserver` tarafından iletilen genişlik kullanılıyor. Ana sayfada belirli bir çağrı yığını doğrulanmadığından genel bir DOM müdahalesi yapılmadı. [Yerleşim maliyeti](https://web.dev/articles/avoid-large-complex-layouts-and-layout-thrashing)
- **Agent-Based Crawling.** Erişilebilirlik ağacı başarılı. WebMCP ve `llms.txt` denetimleri uygulanamaz durumdaydı. ARD kontrolünde JSON yerine genel yönlendirmeden HTML dönüyordu. Statik kurallarda kapsayıcı yönlendirme kaldırılıyor. Yerel HTTP denemesinde `/.well-known/ard.json` ve `/.well-known/ai-catalog.json` için 404 doğrulandı. Hizmet bir ARD manifesti ilan etmiyor. Lighthouse 13.9.0 bu durumda denetimi uygulanamaz olarak işaretler. Canlı sonuç Render kuralları değiştirildikten sonra kontrol edilmeli. [Lighthouse 13.9.0 ARD denetimi](https://cdn.jsdelivr.net/npm/lighthouse@13.9.0/core/audits/agentic/ard-schema.js)

## Yerel ölçümler

Ölçümde yedi yayınlanmış mekân ve dokuz orijinal WebP kullanıldı. Statik `dist` çıktısı yerel HTTP sunucusunda, Render kurallarının benzetimiyle gerçek FastAPI ve geçici PostgreSQL üzerinde denendi. Asistan çalışması veya kullanıcı hesabı için gerçek kimlik bilgileri kullanılmadı. Görsellerin çözünürlüğü sabitlenerek baytlar ölçüldü. Aşağıdaki değerler tarayıcının hangi görüntüyü seçeceğini veya toplam sayfa indirme süresini göstermez.

| Örnek | Orijinal bayt | Varyant bayt | Azalma |
| --- | ---: | ---: | ---: |
| Yedi kapak, 320 px | 1.488.430 | 219.980 | %85,2 |
| Yedi kapak, 480 px | 1.488.430 | 431.948 | %71,0 |
| Mobil rapordaki altı kapak, 720 px | 1.374.272 | 740.202 | %46,1 |
| Mekân 2, üç galeri görseli, 480 px | 915.552 | 202.632 | %77,9 |
| Mekân 2, üç galeri görseli, 320 px | 915.552 | 105.880 | %88,4 |
| İlk kapak, 720 px | 519.388 | 172.136 | %66,9 |

720 piksel örneğinde ilk yerel istek 192,4 ms, sonraki dört istek 5,3–7,2 ms sürdü. Bu tek bir yerel örnektir. Üretim ağı, Supabase ve Render soğuk başlangıcı için gecikme tahmini yapılmadı.

| Sıkıştırılmamış dosya | Önceki yerel SEO derlemesi | Yeni yerel derleme | Değişim |
| --- | ---: | ---: | ---: |
| Başlangıç JavaScript | 281.359 B | 261.545 B | −%7,0 |
| Başlangıç CSS | 54.457 B | 36.209 B | −%33,5 |
| İki yazı tipi | 209.544 B | 74.316 B | −%64,5 |
| Statik ana sayfa HTML | 4.228 B | 6.399 B | +2.171 B |
| Mekân HTML kabuğu | 760 B | 2.931 B | +2.171 B |

İlk JS ve CSS toplamı 335.816 bayttan 297.754 bayta düştü. Asistanın ayrı paketi 20.747 bayt JS ve 18.285 bayt CSS içeriyor. İki paket birlikte yüklendiğinde JS ve CSS toplamı 336.786 bayt. Başlangıç paketindeki azalma, tüm oturum boyunca daha az JS aktarılacağı anlamına gelmiyor. HTML büyümesi ilk veri isteği, görsel ön yükleme bilgisi ve yazı tipi bağlantılarından kaynaklanıyor.

Üretim mobil ana sayfa raporunda iki liste ve bir değerlendirme isteği görüldü. Yeni varsayılan katalog bir veri isteği kullanıyor. Mekân detayında iki istek tek isteğe indi. Yerel örnekte eski iki JSON yanıtı toplam 1.770 bayt, birleşik yanıt 1.629 bayt. Sekiz URL içeren XML ve yayın değişiklikleri tekrar doğrulandı. Statik ilk HTML'de mekân listesi bulunmuyor. İçerik ve mekân meta verileri, güncel veriler geldikten sonra oluşuyor.

## Doğrulama ve yayın sonrası kontrol

`npm ci && npm run build`, statik dosya ve istemci kontrolleri, GA4 testleri, ayrı Node.js SSR testleri ve tam backend paketi çalıştırıldı. Temiz PostgreSQL ve Redis örneğinde 642 backend testi, 22 frontend testi geçti. Önceki tam testte beş hata oluştu. Ölçüm verileriyle paylaşılan geçici veritabanı, geri alma ve sıralama varsayımlarını bozdu. Boş bir örnekte şema baştan kuruldu ve tüm testler geçti. Starlette TestClient için mevcut bir kullanımdan kaldırma uyarısı vardı. Mevcut testler silinmedi veya birleştirilmedi.

**Hedefler** mobil performans en az 95, LCP en fazla 2,5 saniye, CLS en fazla 0,1. SEO, erişilebilirlik ve en iyi uygulamalar için mevcut 100 puanlık düzeyin korunması hedefleniyor. Bunlar yayın sonrası doğrulanacak hedeflerdir.

Yayından önce [statik sürüm kontrol listesindeki](static-release-verification.md) görsel ve etkileşim kontrollerini yap. Yayından sonra aynı iki adres için mobil ve masaüstü PageSpeed Insights ölçümlerini tekrarla. Her profilde üç çalıştırmanın ortancasını, ilk soğuk yanıtı ve seçilen görsel genişliğini ayrı kaydet. Özellikle altbilgi kayması, ilk içerik yükleme, asistanın otomatik karşılama ekranı, galeri ve izin akışını kontrol et. Search Console üzerinden sitemap, canonical, indeksleme ve soft-404 durumunu izle.

## Teknoloji ve yöntem envanteri

- React 19, TypeScript, Vite, Node.js, statik ön oluşturma, hydration, eşzamansız bileşen yükleme ve ortak görsel yerleşim kuralları.
- Python, FastAPI, SQLAlchemy, PostgreSQL, pgvector, Redis, Docker, Pillow, WebP, FontTools ve WOFF2.
- Google PageSpeed Insights, Lighthouse 13.9.0, Google Search Console, GA4, HTTP yeniden oynatma, kaynak boyutu karşılaştırması ve regresyon testleri.
- Superpowers ile hata kökü analizi ve test odaklı geliştirme. Graphify ile 32 kaynak dosyasında AST tabanlı bağımlılık incelemesi. Impeccable ile yerel CSS, TSX ve statik HTML taraması. Statik taramada iki boşluk uyarısı ve bir dekoratif desen notu kaldı. Mevcut düzen korundu. Görsel doğrulama için manuel kontrol gerekiyor.

## CV ve ATS özeti

React 19, Vite ve FastAPI ile ücretsiz statik barındırmada çalışan bir mekân değerlendirme platformunun yükleme yolunu optimize ettim. Birleşik API, responsive WebP, ön yükleme, WOFF2 ve dinamik paket ayrımı uyguladım. Yerel denemede 320 pikselde yedi kapak görselinin toplam boyutunu %85,2, ilk JS ve CSS paketlerinin toplam boyutunu %11,3 azalttım. Yayın görünürlüğünü, SEO davranışını ve GA4 izin akışını otomatik testlerle doğruladım.
