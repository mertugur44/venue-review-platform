# Tadimetre performans ve SEO doğrulaması

## Kapsam

27 Aralık 2026 tarihli ölçümler Chrome Lighthouse 13.9.0 ve Google PageSpeed Insights laboratuvar sonuçlarıdır. İlk üretim sürümü `d5f5752`, geliştirme tabanı `d582d48`, çalışma dalı `feat/seo-public-pages`. Yayın sonrası ölçümler `a218469` sürümüne ait. Render Static Site, ücretli servis eklenmeden korunuyor. Canlı kullanıcı verileri yetersiz olduğu için saha Core Web Vitals sonucu bulunmuyor.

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
- **Agent-Based Crawling.** Erişilebilirlik ağacı başarılı. WebMCP ve `llms.txt` denetimleri uygulanamaz durumdaydı. ARD kontrolünde JSON yerine genel yönlendirmeden HTML dönüyordu. Render'da kapsayıcı yönlendirme kaldırıldı. Yerel HTTP denemesinde `/.well-known/ard.json` ve `/.well-known/ai-catalog.json` için 404 doğrulandı. Hizmet bir ARD manifesti ilan etmiyor. Lighthouse 13.9.0 bu durumda denetimi uygulanamaz olarak işaretler. Üretimde iki adres de 404 döndü. Yayın sonrası 12 ölçümde ARD uygulanamaz olarak işaretlendi. [Lighthouse 13.9.0 ARD denetimi](https://cdn.jsdelivr.net/npm/lighthouse@13.9.0/core/audits/agentic/ard-schema.js)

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

## Üretim doğrulaması – 27 Aralık 2026

Render Static Site üzerinde bildirilen `a218469` yayını, herkese açık HTTP yanıtları ve aynı sürümün istemci koduyla kontrol edildi. Önceki üretim ölçümleri `d5f5752` dönemine ait. Aşağıdaki bayt ölçümleri tekil kaynak yanıtlarını gösteriyor. Toplam sayfa aktarımı, tarayıcının seçtiği görsel ve yükleme süresi için yeni ölçüm gerekiyor.

| Kaynak | Önce | Üretim `a218469` | Değişim |
| --- | ---: | ---: | ---: |
| Başlangıç JS, Brotli | 88.540 B | 83.831 B | −%5,3 |
| Başlangıç CSS, Brotli | 11.661 B | 8.324 B | −%28,6 |
| Başlangıç JS ve CSS, Brotli | 100.201 B | 92.155 B | −%8,0 |
| İki yazı tipi, TTF → WOFF2 | 209.544 B | 74.316 B | −%64,5 |
| Ana sayfa HTML, sıkıştırılmamış | 739 B | 7.021 B | +6.282 B |

Ana sayfa artık başlık, izin paneli ve ilk veri isteğini içeriyor. Brotli ile ana sayfa 2.433 B, mekân kabuğu 1.392 B. Ayrı asistan paketi Brotli ile 7.714 B JS ve 4.103 B CSS. Bu paket de yüklenirse JS ve CSS toplamı 103.972 B olur. Bu toplam önceki ortak paketten 3.771 B fazla. Yerel derlemedeki %11,3 azalma sıkıştırılmamış başlangıç dosyalarına ait.

| Üretimde aynı görseller | Orijinal | WebP varyantı | Azalma |
| --- | ---: | ---: | ---: |
| Yedi kapak, 320 px | 1.488.430 B | 219.980 B | %85,2 |
| Yedi kapak, 480 px | 1.488.430 B | 431.948 B | %71,0 |
| Altı kapak, 720 px | 1.374.272 B | 740.202 B | %46,1 |
| Mekân 2, üç galeri fotoğrafı, 480 px | 915.552 B | 202.632 B | %77,9 |
| İlk kapak, 480 px | 519.388 B | 80.192 B | %84,6 |

Dokuz orijinal ve 27 varyantta WebP biçimi ve boyutları doğrulandı. İlk kapakta 640, 800 ve 1200 px de çalıştı. Geçersiz genişlik 422 döndü. Varyantlar `public, no-cache, must-revalidate` kullanıyor. 480 px ETag ile aynı istek 304 ve sıfır gövde baytı, 720 px isteği 200 döndü. Orijinaller, katalog, detay JSON ve sitemap `no-store` kullanıyor. Statik HTML ve kaynaklarda `max-age=0, s-maxage=300` görüldü.

### Yönlendirme, indeksleme ve istemci kontrolleri

- [robots.txt](https://tadimetre.com/robots.txt) taramaya izin veriyor ve [sitemap.xml](https://tadimetre.com/sitemap.xml) adresini bildiriyor. XML 200 ve `application/xml` döndü. İçerik API çıktısıyla birebir aynı. Ana sayfa ve yedi mekânın URL'leri tekil. Yedi `lastmod` değeri katalogdaki güncelleme zamanlarıyla eşleşti. API ve XML yanıtlarındaki `X-Robots-Tag: noindex` ilgili yanıtlar için geçerli.
- Ana sayfa ve gizlilik sayfası 200 döndü. İlk HTML'de her birinde tek başlık, açıklama, H1 ve mutlak canonical var. Ana sayfada WebSite JSON-LD var. Gizlilik sayfasının iki eğik çizgi biçimi de `/gizlilik` adresini işaret ediyor. HTTP ve www istekleri 301 ile HTTPS ana alanına yönlendi. Üç yönetim rotasında `noindex,nofollow` doğrulandı.
- Yedi mekân rotası 200 döndü. İlk HTML genel bir kabuk sunuyor. Canlı API verileriyle çalıştırılan istemci kodu yedi farklı başlık, açıklama, kendine işaret eden canonical ve değerlendirme JSON-LD üretti. Yazar, metin, puan ve görseller eşleşti. Filtreli listede `noindex,follow`, takip parametreli ana sayfada temiz canonical doğrulandı. Geçersiz mekânda istemci canonical ve JSON-LD verisini kaldırıp `noindex` uyguluyor.
- Bilinmeyen yol, eksik JS, ARD, AI katalog ve `llms.txt` istekleri 404 döndü. `/mekanlar/*` kuralı geçersiz kimlikler için de 200 döndürüyor. Eksik kaydın API yanıtı 404. Bu nedenle mekân rotalarında soft-404 riski sürüyor. Googlebot kullanıcı aracısıyla tekrarlanan sekiz isteğin durumları ve gövdeleri eşleşti.
- Yedi birleşik detay yanıtı eski detay ve değerlendirme uç noktalarıyla eşleşti. Mekân 2 için iki istekte 1.827 B yerine tek istekte 1.686 B alındı. Katalogda şehir, arama, kategori, puan ve sayfalama kontrolleri geçti. Yayındaki ilk veri betiği, katalog ve detay için ayrı ayrı tek istek başlattı. İstemci yanıtı bir kez tüketti. Altı genişlik adaylı yüksek öncelikli ön yükleme doğrulandı.
- Dört otomatik GA4 testi geçti. İzin, geri çekme, yinelenen sayfa görüntülemeleri ve yönetim rotaları kontrol edildi. Asistanın ayrı JS ve CSS dosyaları 200 döndü. Üretimde GA4 izin akışına ait ağ kayıtları paylaşılmadı. Barındırılan yapay zekâ hizmetinin yanıt doğrulaması ayrı bir çalışma.

## Yayın sonrası PageSpeed Insights – a218469

27 Aralık 2026'da 13.56–13.59 UTC arasında alınan altı raporun her birinde mobil ve masaüstü Lighthouse 13.9.0 sonuçları var. Her adres ve cihaz için üç çalıştırmanın her metriğinde ayrı ayrı ortanca alındı. Başlangıç değeri, yukarıdaki doğrulanmış bağlantılarda 13.19 UTC'de ölçülen tek çalıştırmadır. Kullanıcının ilk özetindeki değerler ayrıca korundu. Ekran boyutları ve piksel yoğunlukları eşleşti. Soğuk başlangıç durumu bilinmiyor.

- [Ana sayfa](https://tadimetre.com/) için raporlar [1](https://pagespeed.web.dev/analysis/https-tadimetre-com/un55cuyvwqmabkardbd95w?form_factor=mobile), [2](https://pagespeed.web.dev/analysis/https-tadimetre-com/vorcffjn9wh6qd49bkn8a6?form_factor=mobile) ve [3](https://pagespeed.web.dev/analysis/https-tadimetre-com/dw82t1vb66n07r7okm8q5g?form_factor=mobile).
- [Mekân 2](https://tadimetre.com/mekanlar/2) için raporlar [1](https://pagespeed.web.dev/analysis/https-tadimetre-com-mekanlar-2/yrzuryq6ozzbz39xpgqi46?form_factor=mobile), [2](https://pagespeed.web.dev/analysis/https-tadimetre-com-mekanlar-2/noxxd467dizs9ritt8gb8t?form_factor=mobile) ve [3](https://pagespeed.web.dev/analysis/https-tadimetre-com-mekanlar-2/po9rjpo5ncimwqd3ynx6v4?form_factor=mobile).

**Laboratuvar sonuçları.** 12 ölçümün tamamında performans en az 95, LCP en fazla 2.500 ms ve CLS en fazla 0,1 hedefi karşılandı. Altı raporda da Chrome UX Report (CrUX) için yeterli kullanıcı verisi yok. Gerçek kullanıcıların 28 günlük LCP, CLS ve INP dağılımları ile Core Web Vitals durumu henüz belirlenemiyor. [PageSpeed ölçüm yöntemi](https://developers.google.com/speed/docs/insights/v5/about)

### Başlangıç ve yayın sonrası ortanca

Her hücre başlangıç → ortanca değerini gösteriyor. Yüzdeler yuvarlama öncesi değerlerden hesaplandı. Süre ve CLS için eksi işaret azalmayı, artı işaret artışı gösteriyor. Kategori değişimleri puan cinsinden.

| Ölçüm | Ana sayfa mobil | Ana sayfa masaüstü | Mekân mobil | Mekân masaüstü |
| --- | ---: | ---: | ---: | ---: |
| Performans | 88 → 97 (+9) | 100 → 100 | 77 → 99 (+22) | 94 → 100 (+6) |
| LCP, ms | 3.977,5 → 2.403 (−%39,6) | 242 → 335 (+%38,4) | 4.278 → 2.026 (−%52,6) | 784,5 → 444 (−%43,4) |
| CLS | 0,00438 → 0 (−%100) | 0,00411 → 0 (−%100) | 0,18091 → 0,00262 (−%98,5) | 0,15055 → 0,00987 (−%93,4) |
| FCP, ms | 902,5 → 1.365 (+%51,2) | 242 → 335 (+%38,4) | 903 → 903 | 244,5 → 332 (+%35,8) |
| TBT, ms | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| Speed Index, ms | 1.488 → 1.423 (−%4,3) | 518 → 624 (+%20,4) | 1.218 → 1.127 (−%7,5) | 444 → 345 (−%22,2) |
| SEO | 100 → 100 | 100 → 100 | 100 → 100 | 100 → 100 |
| Erişilebilirlik | 100 → 100 | 100 → 100 | 100 → 100 | 100 → 100 |
| En iyi uygulamalar | 100 → 100 | 100 → 100 | 100 → 100 | 100 → 100 |
| Agent-Based Crawling | 67 → 100 (+33) | 67 → 100 (+33) | 56 → 100 (+44) | 59 → 100 (+41) |

Agent-Based Crawling için Lighthouse'un `agentic-browsing` kategori puanı kullanıldı. Önceden ARD denetimi başarısızdı. Artık ARD, WebMCP ve `llms.txt` uygulanamaz olarak işaretleniyor. Puanlanan iki denetim, erişilebilirlik ağacı ve CLS, tüm çalıştırmalarda tam puan aldı. Önceki 2/3 ve 1/3 denetim sayıları ayrı kayıtlardır.

### Çalıştırma bazında ölçümler

Her satırdaki değerler yukarıdaki bağlantı sırasına göre 1, 2 ve 3 numaralı çalıştırmalara ait. Süreler ms cinsinden. TBT her çalıştırmada 0 ms. SEO, erişilebilirlik, en iyi uygulamalar ve Agent-Based Crawling her çalıştırmada 100.

| Adres ve profil | Performans | LCP | CLS | FCP | Speed Index |
| --- | --- | --- | --- | --- | --- |
| Ana sayfa mobil | 98 / 97 / 97 | 2.330,5 / 2.479 / 2.403 | 0 / 0 / 0 | 1.364,5 / 1.365 / 1.369 | 1.607 / 1.365 / 1.423 |
| Ana sayfa masaüstü | 100 / 100 / 100 | 335 / 330 / 338 | 0 / 0 / 0 | 335 / 330 / 338 | 653 / 447 / 624 |
| Mekân mobil | 99 / 98 / 100 | 2.026 / 2.177 / 1.653 | 0,00262 / 0,00262 / 0,00262 | 901 / 1.364 / 903 | 994 / 1.364 / 1.127 |
| Mekân masaüstü | 100 / 100 / 100 | 444 / 465 / 405 | 0,00987 / 0,00987 / 0,00987 | 332 / 339 / 245 | 492 / 339 / 345 |

### Görsel aktarımı ve kalan öneriler

Lighthouse ağ kayıtlarında `/photos/` isteklerinin `transferSize` toplamı üç tekrarda da aynı çıktı. Bu değerler HTTP ek yükünü içeriyor. Yukarıdaki sabit genişlik testleri yalnızca yanıt gövdesini ölçüyor.

| Profil | Seçilen WebP | Önce | Sonra | Azalma |
| --- | --- | ---: | ---: | ---: |
| Ana sayfa mobil | 6 × 720 px | 1.378.262 B | 744.832 B | %46,0 |
| Ana sayfa masaüstü | 7 × 320 px | 1.492.931 B | 225.377 B | %84,9 |
| Mekân mobil ve masaüstü | 3 × 480 px | 917.525 B | 204.945 B | %77,7 |

- **Öncelik mobil ana sayfa.** LCP ortancası 2.403 ms. En yavaş ölçümde hedefe 21 ms kaldı. İlk kartın 720 px görseli 172.136 B. Lighthouse daha yüksek sıkıştırmayla bu dosyada 107.466 B, altı kapakta toplam 344 KiB potansiyel tasarruf tahmin ediyor. Masaüstü ana sayfada tahmin 128 KiB, mekânda iki profilde de 130 KiB. Sahada yavaşlık tekrarlanırsa ilk kapakta farklı WebP kalite düzeylerini görsel karşılaştırma ve aynı profilde ölçümle denemek anlamlı olur.
- **İstek keşfi.** Mobilde ilk görsel tüm çalıştırmalarda erken ve yüksek öncelikle istendi. İlk belgeden keşif ana sayfada 1/3, mekânda 2/3 mobil çalıştırmada başarısızdı. Mekân masaüstünde üç çalıştırmada da ikinci fotoğraf LCP öğesiydi. Statik HTML, güncel görsel adresini API yanıtından öğreniyor. Ana sayfa masaüstünde LCP öğesi metin başlığıydı. [LCP kaynak keşfi](https://web.dev/articles/optimize-lcp)
- **CSS ve JS.** Ortak CSS için mobilde tahmini kazanç 130–150 ms. Kullanılmayan başlangıç JS tahmini ana sayfada 35 KiB, mekânda ortanca 37 KiB. Asistan dosyaları tüm çalıştırmalarda ana paketten sonra istendi. TBT 0 ms. Önbellek, görsel boyutları ve zorunlu yeniden yerleşim denetimleri geçti. CSS yükleme sırasını veya paket sınırlarını değiştirmek için ölçülmüş bir etkileşim sorunu yok.
- **Karar.** Mevcut statik sürümü koru. Mobil ana sayfada FCP 462,5 ms uzadı. Masaüstünde aynı sayfanın FCP ve LCP değerleri 93 ms, Speed Index 106 ms arttı. Tek başlangıç ölçümü ve bilinmeyen soğuk başlangıç koşulları nedeniyle bu farkların nedeni kesinleşmedi. Yeni optimizasyonu, tekrar eden yavaşlık veya saha verileriyle doğrulanan bir sorun olduğunda değerlendir.

### Statik barındırmada soft-404 riski

Üretimde `/mekanlar/abc` ve `/mekanlar/2147483647` yeniden kontrol edildi. İkisi de geçerli mekânla aynı 2.931 B kabuğu ve HTTP 200 döndürüyor. İlgili detay API'si ve `/not-found` HTTP 404 döndürdü. Render'ın `/mekanlar/*` kuralı kayıt durumunu sorgulayamadığı için risk bu yol ailesinde sürüyor. İstemcinin doğrulanmış eksik kayıtta `noindex` uygulaması ve sitemap'in yalnızca yayınlanmış URL'leri içermesi riski azaltıyor. Search Console'da örnek URL'leri ve soft-404 raporunu izle. Sorun tekrarlanırsa doğrulanmış eksik kayıtlar için mevcut 404 adresine istemci yönlendirmesi değerlendirilebilir. Bu yöntem ilk isteğin HTTP 200 durumunu korur. [Google JavaScript SEO](https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics) · [Render yönlendirme kuralları](https://render.com/docs/redirects-rewrites)

## Doğrulama ve yayın sonrası kontrol

`npm ci && npm run build`, statik dosya ve istemci kontrolleri, GA4 testleri, ayrı Node.js SSR testleri ve tam backend paketi çalıştırıldı. Temiz PostgreSQL ve Redis örneğinde 642 backend testi, 22 frontend testi geçti. Önceki tam testte beş hata oluştu. Ölçüm verileriyle paylaşılan geçici veritabanı, geri alma ve sıralama varsayımlarını bozdu. Boş bir örnekte şema baştan kuruldu ve tüm testler geçti. Starlette TestClient için mevcut bir kullanımdan kaldırma uyarısı vardı. Mevcut testler silinmedi veya birleştirilmedi.

**Hedefler** mobil performans en az 95, LCP en fazla 2,5 saniye, CLS en fazla 0,1. SEO, erişilebilirlik ve en iyi uygulamalar için mevcut 100 puanlık düzeyin korunması hedefleniyor. Yayın sonrası 12 laboratuvar ölçümünün tamamı bu hedefleri karşıladı.

Proje sahibi, `a218469` sürümünün Render Static Site üzerinde yayımlandığını, belirli yollarla sınırlı yedi Rewrite kuralının etkin olduğunu ve genel yönlendirmenin kaldırıldığını doğruladı. Frontend Auto-Deploy yeniden **On Commit** olarak ayarlandı. Manuel görsel ve gezinme kontrolleri geçti. [Sürüm kaydı](static-release-verification.md#production-release) otomatik testleri, HTTP bulgularını ve manuel doğrulamaları ayrı ayrı belgeliyor.

Proje sahibinin bildirdiği Google Search Console sonuçlarına göre sitemap kabul edildi ve sekiz URL keşfedildi. Ana sayfa ve `/mekanlar/2` zaten dizindeydi. Her ikisi için yeniden tarama istendi. `/mekanlar/3` ile `/mekanlar/8` arasındaki altı URL'nin indekslenmesi, yeniden tarama sonuçları ve Google'ın seçtiği canonical adresler henüz doğrulanmadı. Soft-404 raporu ve yeterli saha verisi oluştuğunda Core Web Vitals izlenecek.

## Teknoloji ve yöntem envanteri

- React 19, TypeScript, Vite, Node.js, statik ön oluşturma, hydration, eşzamansız bileşen yükleme ve ortak görsel yerleşim kuralları.
- Python, FastAPI, SQLAlchemy, PostgreSQL, pgvector, Redis, Docker, Pillow, WebP, FontTools ve WOFF2.
- Google PageSpeed Insights, Lighthouse 13.9.0, Google Search Console, GA4, HTTP yeniden oynatma, kaynak boyutu karşılaştırması ve regresyon testleri.
- Superpowers ile hata kökü analizi ve test odaklı geliştirme. Graphify ile 32 kaynak dosyasında AST tabanlı bağımlılık incelemesi. Impeccable ile yerel CSS, TSX ve statik HTML taraması. Statik taramada iki boşluk uyarısı ve bir dekoratif desen notu kaldı. Mevcut düzen korundu. Proje sahibi manuel görsel kontrollerin geçtiğini bildirdi.

## CV ve ATS özeti

React 19, Vite ve FastAPI ile ücretsiz statik barındırmada çalışan bir mekân değerlendirme platformunun yükleme yolunu optimize ettim. Birleşik API, responsive WebP, ön yükleme, WOFF2 ve dinamik paket ayrımı uyguladım. Yerel denemede 320 pikselde yedi kapak görselinin toplam boyutunu %85,2, ilk JS ve CSS paketlerinin toplam boyutunu %11,3 azalttım. Yayın görünürlüğünü, SEO davranışını ve GA4 izin akışını otomatik testlerle doğruladım.

Üretimde Brotli ile sıkıştırılmış başlangıç JS ve CSS boyutunu %8,0 azalttım. Responsive WebP ile yedi kapağın 320 px varyantlarında %85,2 daha az veri aktarımı ölçtüm. FastAPI ile mekân detayının iki veri isteğini tek istekte birleştirdim. Render Static Site üzerinde teknik SEO, dinamik XML sitemap, canonical URL, JSON-LD, HTTP ETag doğrulaması, API geriye dönük uyumluluğu ve GA4 izin akışı için otomatik regresyon kontrolleri yürüttüm.

React 19, Vite ve FastAPI ile responsive WebP, ön yükleme, kod bölme ve yerleşim kararlılığı iyileştirmeleri uyguladım. PageSpeed Insights ve Lighthouse ile üretim URL'lerinde 12 laboratuvar ölçümünü analiz ettim. Ortanca mobil performans puanını ana sayfada 88'den 97'ye, mekân detayında 77'den 99'a yükselttim. Mobil LCP'yi sırasıyla %39,6 ve %52,6, mekân detayında CLS'yi %98,5 azalttım. SEO, erişilebilirlik ve en iyi uygulamalar puanlarını 100'de korudum.
